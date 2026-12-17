"""Gemini-backed RAG helpers for CogniSync study material."""
import io
import json
import hashlib
import os
import re
import threading
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, List, Optional

try:
    import fitz
    _FITZ_IMPORT_ERROR = None
except (ImportError, OSError) as exc:
    # PyMuPDF ships native binaries that can be blocked by Windows Application
    # Control. Keep the API importable so non-PDF parts of the app still run.
    fitz = None
    _FITZ_IMPORT_ERROR = str(exc)
from google import genai
from google.genai import types
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

_VECTOR_LOCK = threading.RLock()
_CHROMA_COLLECTION = None
_OCR_LOCK = threading.Lock()
_RAPIDOCR_ENGINE = None
_RAPIDOCR_UNAVAILABLE = False
MAX_PDF_PAGES = 50
_PDF_READ_ERRORS = (OSError, RuntimeError) + ((fitz.FileDataError,) if fitz else ())
MAX_OCR_PAGES = 20


class GeminiConfigurationError(RuntimeError):
    pass


class GeminiGenerationError(RuntimeError):
    pass


def _client():
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise GeminiConfigurationError("Set GEMINI_API_KEY in the backend environment to use Gemini study tools.")
    return genai.Client(api_key=key)


def _extract_json_object(raw_text: str) -> Dict[str, Any]:
    """Parse a JSON object from LLM text, tolerating markdown code fences or prose wrappers."""
    text = (raw_text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text).strip()
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        parsed = json.loads(text[start:end + 1])
        if isinstance(parsed, dict):
            return parsed
    raise ValueError("LLM response did not contain a valid JSON object.")


def _generate_json_nvidia(prompt: str, schema: Dict[str, Any]) -> Dict[str, Any]:
    api_key = (os.environ.get("NVIDIA_API_KEY") or "").strip()
    if not api_key:
        raise GeminiConfigurationError("NVIDIA_API_KEY is not configured.")
    base_url = (os.environ.get("NVIDIA_BASE_URL") or "https://integrate.api.nvidia.com/v1").rstrip("/")
    model = (os.environ.get("NVIDIA_MODEL") or "qwen/qwen4-35b-a3b").strip()
    schema_hint = json.dumps(schema, ensure_ascii=False)
    payload = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are a precise academic assistant. Respond with ONLY a valid JSON object "
                    "(no markdown fences, no extra commentary) that strictly conforms to this JSON schema: "
                    + schema_hint
                ),
            },
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.2,
        "max_tokens": 2048,
    }
    req = urllib.request.Request(
        f"{base_url}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="ignore")[:300]
        except Exception:
            pass
        raise GeminiGenerationError(f"NVIDIA NIM request failed (HTTP {exc.code}): {detail or exc.reason}") from exc
    except Exception as exc:
        raise GeminiGenerationError(f"NVIDIA NIM request failed: {exc}") from exc

    choices = body.get("choices") or []
    message = (choices[0].get("message") or {}) if choices else {}
    content = message.get("content") or ""
    if not content.strip():
        raise GeminiGenerationError("NVIDIA NIM returned an empty response.")
    return _extract_json_object(content)


def _generate_json_gemini(prompt: str, schema: Dict[str, Any]) -> Dict[str, Any]:
    with _client() as client:
        primary = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
        models = [primary]
        fallback = os.environ.get("GEMINI_FALLBACK_MODEL", "gemini-2.5-flash-lite")
        if fallback and fallback != primary:
            models.append(fallback)
        last_error = None
        for model in models:
            try:
                response = client.models.generate_content(
                    model=model,
                    contents=prompt,
                    config=types.GenerateContentConfig(response_mime_type="application/json", response_schema=schema),
                )
                value = response.parsed
                if value is None:
                    value = _extract_json_object(response.text or "{}")
                if hasattr(value, "model_dump"):
                    value = value.model_dump()
                return dict(value)
            except Exception as exc:
                last_error = exc
        raise last_error


def _generate_json(prompt: str, schema: Dict[str, Any]) -> Dict[str, Any]:
    has_nvidia = bool((os.environ.get("NVIDIA_API_KEY") or "").strip())
    has_gemini = bool((os.environ.get("GEMINI_API_KEY") or "").strip())
    if not has_nvidia and not has_gemini:
        raise GeminiConfigurationError(
            "Set NVIDIA_API_KEY or GEMINI_API_KEY in the backend environment to use AI study tools."
        )

    prefer = (os.environ.get("LLM_PROVIDER") or ("nvidia" if has_nvidia else "gemini")).strip().lower()
    providers = []
    if prefer == "nvidia":
        if has_nvidia:
            providers.append(("nvidia", _generate_json_nvidia))
        if has_gemini:
            providers.append(("gemini", _generate_json_gemini))
    else:
        if has_gemini:
            providers.append(("gemini", _generate_json_gemini))
        if has_nvidia:
            providers.append(("nvidia", _generate_json_nvidia))

    last_error = None
    for _, fn in providers:
        try:
            return fn(prompt, schema)
        except GeminiConfigurationError as exc:
            last_error = exc
        except Exception as exc:
            last_error = exc
    if isinstance(last_error, GeminiConfigurationError):
        raise last_error
    raise GeminiGenerationError(f"LLM request failed: {last_error}") from last_error


def _get_rapidocr_engine():
    """Lazily initialize RapidOCR (ONNX) so startup stays fast and optional."""
    global _RAPIDOCR_ENGINE, _RAPIDOCR_UNAVAILABLE
    if _RAPIDOCR_ENGINE is not None:
        return _RAPIDOCR_ENGINE
    if _RAPIDOCR_UNAVAILABLE:
        return None
    with _OCR_LOCK:
        if _RAPIDOCR_ENGINE is not None:
            return _RAPIDOCR_ENGINE
        if _RAPIDOCR_UNAVAILABLE:
            return None
        try:
            from rapidocr_onnxruntime import RapidOCR
            _RAPIDOCR_ENGINE = RapidOCR()
        except Exception:
            _RAPIDOCR_UNAVAILABLE = True
            return None
    return _RAPIDOCR_ENGINE


def ocr_available() -> bool:
    """Return True if a local OCR engine (rapidocr-onnxruntime or pytesseract) can be imported."""
    if _get_rapidocr_engine() is not None:
        return True
    try:
        import pytesseract  # noqa: F401
        from PIL import Image  # noqa: F401
        return True
    except Exception:
        return False


def _run_ocr_on_image_bytes(image_bytes: bytes) -> str:
    """Run local OCR on PNG/image bytes using RapidOCR with pytesseract fallback."""
    if not image_bytes:
        return ""
    engine = _get_rapidocr_engine()
    if engine is not None:
        try:
            result, _ = engine(image_bytes)
            if not result:
                return ""
            lines = [str(item[1]).strip() for item in result if len(item) >= 2 and str(item[1]).strip()]
            return "\n".join(lines)
        except Exception:
            return ""
    try:
        import pytesseract
        from PIL import Image
        with Image.open(io.BytesIO(image_bytes)) as img:
            return (pytesseract.image_to_string(img) or "").strip()
    except Exception:
        return ""


def _ocr_pdf_page(page, dpi: int = 200) -> str:
    """Render an image-only PDF page with PyMuPDF and extract text via OCR."""
    try:
        pix = page.get_pixmap(dpi=dpi, alpha=False)
        return _run_ocr_on_image_bytes(pix.tobytes("png"))
    except Exception:
        return ""


def extract_text_from_pdf(pdf_path: str, max_pages: int = MAX_PDF_PAGES,
                          max_ocr_pages: int = MAX_OCR_PAGES) -> str:
    if not os.path.exists(pdf_path):
        return ""
    if fitz is None:
        raise GeminiGenerationError(
            "PDF reading is unavailable because Windows blocked PyMuPDF's native component. "
            "Ask your administrator to allow the installed PyMuPDF package, then restart CogniSync."
        )
    pages_text: List[str] = []
    ocr_attempted = 0
    try:
        with fitz.open(pdf_path) as doc:
            for page in doc[:max_pages]:
                text = (page.get_text("text") or "").strip()
                if not text and ocr_attempted < max_ocr_pages:
                    ocr_attempted += 1
                    text = (_ocr_pdf_page(page) or "").strip()
                if text:
                    pages_text.append(text)
    except _PDF_READ_ERRORS:
        return ""
    return "\n".join(pages_text)


def extract_pdf_chunks(pdf_path: str, max_pages: int = MAX_PDF_PAGES,
                       max_ocr_pages: int = MAX_OCR_PAGES) -> List[Dict[str, Any]]:
    """Extract and chunk a PDF while retaining page references and OCR provenance."""
    if not os.path.exists(pdf_path):
        return []
    if fitz is None:
        raise GeminiGenerationError(
            "PDF reading is unavailable because Windows blocked PyMuPDF's native component. "
            "Ask your administrator to allow the installed PyMuPDF package, then restart CogniSync."
        )
    chunks: List[Dict[str, Any]] = []
    ocr_attempted = 0
    try:
        with fitz.open(pdf_path) as doc:
            for page_number, page in enumerate(doc[:max_pages], start=1):
                raw_text = (page.get_text("text") or "").strip()
                ocr_used = False
                if not raw_text and ocr_attempted < max_ocr_pages:
                    ocr_attempted += 1
                    raw_text = (_ocr_pdf_page(page) or "").strip()
                    if raw_text:
                        ocr_used = True
                for piece in chunk_text(raw_text):
                    chunks.append({
                        "text": piece,
                        "page_number": page_number,
                        "chunk_index": len(chunks),
                        "ocr_used": ocr_used,
                    })
    except _PDF_READ_ERRORS:
        return []
    return chunks


def _collection():
    global _CHROMA_COLLECTION
    if _CHROMA_COLLECTION is not None:
        return _CHROMA_COLLECTION
    try:
        import chromadb
    except ImportError as exc:
        raise GeminiGenerationError("ChromaDB is missing. Install the project requirements and restart Flask.") from exc
    store_path = os.environ.get("COGNISYNC_VECTOR_DIR", os.path.join(os.path.dirname(__file__), "vector_store"))
    embedding_model = os.environ.get("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001").split("/")[-1]
    dimensions = int(os.environ.get("GEMINI_EMBEDDING_DIMENSIONS", "3072"))
    model_slug = re.sub(r"[^a-z0-9_-]", "-", embedding_model.lower())
    collection_name = f"cognisync-pdf-{model_slug}-{dimensions}"
    with _VECTOR_LOCK:
        if _CHROMA_COLLECTION is None:
            client = chromadb.PersistentClient(path=store_path)
            _CHROMA_COLLECTION = client.get_or_create_collection(
                name=collection_name, metadata={"hnsw:space": "cosine", "embedding_model": embedding_model,
                                                "embedding_dimensions": dimensions})
    return _CHROMA_COLLECTION


def _embed(texts: List[str], task_type: str) -> List[List[float]]:
    if not texts:
        return []
    model = os.environ.get("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001")
    try:
        with _client() as client:
            response = client.models.embed_content(
                model=model,
                contents=texts,
                config=types.EmbedContentConfig(
                    task_type=task_type,
                    output_dimensionality=int(os.environ.get("GEMINI_EMBEDDING_DIMENSIONS", "3072")),
                ),
            )
        return [list(item.values) for item in (response.embeddings or [])]
    except GeminiConfigurationError:
        raise
    except Exception as exc:
        raise GeminiGenerationError(f"Gemini embeddings failed: {exc}") from exc


def index_document(user_id: int, filename: str, subject: str, chunks: List[Dict[str, Any]],
                   progress_callback: Optional[Callable[[int, int], None]] = None) -> int:
    """Persist text, page metadata, and Gemini embeddings in ChromaDB."""
    if not chunks:
        return 0
    collection = _collection()
    ids = [hashlib.sha256(f"{user_id}:{filename}:{item['chunk_index']}".encode()).hexdigest() for item in chunks]
    texts = [str(item["text"]) for item in chunks]
    embeddings: List[List[float]] = []
    for start in range(0, len(texts), 64):
        embeddings.extend(_embed(texts[start:start + 64], "RETRIEVAL_DOCUMENT"))
        if progress_callback:
            progress_callback(min(start + 64, len(texts)), len(texts))
    if len(embeddings) != len(texts):
        raise GeminiGenerationError("Gemini returned an incomplete embedding batch. The PDF was not indexed.")
    expected_dimensions = int(os.environ.get("GEMINI_EMBEDDING_DIMENSIONS", "3072"))
    if any(len(vector) != expected_dimensions for vector in embeddings):
        raise GeminiGenerationError(
            f"Gemini returned an embedding with the wrong size; expected {expected_dimensions} dimensions."
        )
    metadatas = [{"user_id": str(user_id), "filename": filename, "subject": subject,
                  "page_number": int(item.get("page_number", 1)), "chunk_index": int(item["chunk_index"]),
                  "ocr_used": bool(item.get("ocr_used", False))}
                 for item in chunks]
    with _VECTOR_LOCK:
        try:
            collection.upsert(ids=ids, documents=texts, embeddings=embeddings, metadatas=metadatas)
        except Exception as exc:
            raise GeminiGenerationError(
                "ChromaDB could not store these PDF chunks. Check the embedding model and dimension settings."
            ) from exc
    return len(texts)


def indexed_chunk_count(user_id: int, filename: str) -> int:
    collection = _collection()
    with _VECTOR_LOCK:
        where = {"$and": [{"user_id": str(user_id)}, {"filename": filename}]}
        return len(collection.get(where=where, include=["metadatas"])["ids"])


def retrieve_indexed_chunks(user_id: int, filenames: List[str], query: str, limit: int = 10) -> List[Dict[str, Any]]:
    """Retrieve persisted PDF passages semantically from the signed-in user's files."""
    if not filenames:
        return []
    collection = _collection()
    where = {"$and": [{"user_id": str(user_id)}, {"filename": {"$in": filenames}}]}
    with _VECTOR_LOCK:
        total = collection.count()
        if total == 0:
            return []
        available = collection.get(where=where, include=["metadatas"])
        count = len(available["ids"])
        if count == 0:
            return []
        if not (query or "").strip():
            results = collection.get(where=where, limit=min(limit, count), include=["documents", "metadatas"])
            return [{"text": text, "score": 0.0, "chunk": meta["chunk_index"],
                     "page_number": meta["page_number"], "filename": meta["filename"]}
                    for text, meta in zip(results["documents"], results["metadatas"])]
    query_embedding = _embed([query], "RETRIEVAL_QUERY")[0]
    expected_dimensions = int(os.environ.get("GEMINI_EMBEDDING_DIMENSIONS", "3072"))
    if len(query_embedding) != expected_dimensions:
        raise GeminiGenerationError(
            f"Gemini returned a query embedding with the wrong size; expected {expected_dimensions} dimensions."
        )
    with _VECTOR_LOCK:
        results = collection.query(query_embeddings=[query_embedding], n_results=min(limit, count),
                                   where=where, include=["documents", "metadatas", "distances"])
    docs = (results.get("documents") or [[]])[0]
    metas = (results.get("metadatas") or [[]])[0]
    distances = (results.get("distances") or [[]])[0]
    return [{"text": text, "score": round(1.0 - float(distance), 4),
             "chunk": meta["chunk_index"], "page_number": meta["page_number"], "filename": meta["filename"]}
            for text, meta, distance in zip(docs, metas, distances)]


def delete_indexed_document(user_id: int, filename: str) -> None:
    collection = _collection()
    with _VECTOR_LOCK:
        collection.delete(where={"$and": [{"user_id": str(user_id)}, {"filename": filename}]})


def chunk_text(text: str, max_chars: int = 1400, overlap: int = 180) -> List[str]:
    clean = re.sub(r"\s+", " ", text).strip()
    chunks = []
    start = 0
    while start < len(clean):
        end = min(len(clean), start + max_chars)
        if end < len(clean):
            boundary = clean.rfind(". ", start + max_chars // 2, end)
            if boundary > start:
                end = boundary + 1
        piece = clean[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(clean):
            break
        start = max(start + 1, end - overlap)
    return chunks


def retrieve_chunks(text: str, query: str, limit: int = 8) -> List[Dict[str, Any]]:
    chunks = chunk_text(text)
    if not chunks:
        return []
    if not (query or "").strip():
        return [{"text": chunk, "score": 0.0, "chunk": i} for i, chunk in enumerate(chunks[:limit])]
    try:
        matrix = TfidfVectorizer(stop_words="english", ngram_range=(1, 2)).fit_transform(chunks + [query or "key concepts"])
        scores = cosine_similarity(matrix[-1], matrix[:-1]).ravel()
    except ValueError:
        return []
    ranked = sorted(enumerate(scores), key=lambda pair: pair[1], reverse=True)
    selected = [(i, s) for i, s in ranked[:limit] if s > 0]
    return [{"text": chunks[i], "score": round(float(score), 4), "chunk": i} for i, score in selected]


SUBJECT_SCHEMA = {
    "type": "OBJECT", "required": ["subject", "confidence"], "properties": {
        "subject": {"type": "STRING"}, "confidence": {"type": "NUMBER"}
    }
}
SUMMARY_SCHEMA = {
    "type": "OBJECT", "required": ["title", "summary"], "properties": {
        "title": {"type": "STRING"}, "summary": {"type": "STRING"}
    }
}
QUIZ_SCHEMA = {
    "type": "OBJECT", "required": ["questions"], "properties": {
        "questions": {"type": "ARRAY", "items": {"type": "OBJECT", "required": [
            "question", "options", "answer", "explanation", "source_index"
        ], "properties": {
            "question": {"type": "STRING"},
            "options": {"type": "ARRAY", "items": {"type": "STRING"}},
            "answer": {"type": "STRING"},
            "explanation": {"type": "STRING"},
            "source_index": {"type": "INTEGER"}
        }}}
    }
}


def classify_document(text: str) -> Dict[str, Any]:
    sample = text[:16000]
    result = _generate_json(
        "Classify the academic subject represented by this course material. Return a concise subject label "
        "such as Biology, Mathematics, or Computer Science; do not return a chapter title.\n\nMATERIAL:\n" + sample,
        SUBJECT_SCHEMA,
    )
    subject = re.sub(r"\s+", " ", str(result.get("subject", "")).strip())[:80]
    if not subject:
        raise GeminiGenerationError("Gemini did not return a subject label.")
    return {"subject": subject, "confidence": float(result.get("confidence", 0))}


def summarize_text(text: str, topic: str = "", retrieved_passages: List[Dict[str, Any]] = None) -> Dict[str, Any]:
    passages = retrieved_passages if retrieved_passages is not None else retrieve_chunks(text, topic, limit=10)
    if not passages:
        raise ValueError("No relevant text could be retrieved from the selected PDFs.")
    context = "\n\n".join(f"[Passage {i}; page {p.get('page_number', 'n/a')}] {p['text']}" for i, p in enumerate(passages))
    result = _generate_json(
        "Write a concise, accurate study summary using only the supplied retrieved passages. "
        "Do not add facts that are not supported by them. The title should name the central topic. "
        f"Focus: {topic or 'main concepts'}\n\nRETRIEVED PASSAGES:\n{context}", SUMMARY_SCHEMA,
    )
    summary = str(result.get("summary", "")).strip()
    if not summary:
        raise GeminiGenerationError("Gemini returned an empty summary.")
    return {"title": str(result.get("title") or topic or "Study summary").strip(), "summary": summary,
            "sources": passages, "subject": ""}


def generate_quiz_questions(topic: str, pdf_text: str = "", quantity: int = 5, difficulty: str = "medium",
                            retrieved_passages: List[Dict[str, Any]] = None,
                            subject: str = "", description: str = "") -> List[Dict[str, Any]]:
    query = "key concepts definitions and important facts" if topic.strip().lower() in {"all", "all topics", "everything"} else topic
    passages = retrieved_passages if retrieved_passages is not None else (
        retrieve_chunks(pdf_text, query, limit=max(8, min(18, quantity * 2))) if pdf_text else []
    )
    if passages:
        context = "\n\n".join(f"[{i}; page {p.get('page_number', 'n/a')}] {p['text']}" for i, p in enumerate(passages))
        prompt = (
            "Create multiple-choice questions for a student's uploaded course material. Use ONLY the context below. "
            "Do not invent facts. Each item must have four distinct options, exactly one correct answer, a brief explanation, "
            "and source_index pointing to the passage that supports the answer. Avoid questions whose answer is not explicit. "
            f"Topic focus: {topic}. Difficulty: {difficulty}. Number of questions: {quantity}.\n\nPASSAGES:\n{context}"
        )
    else:
        desc_line = f" Additional description/focus: {description}." if description else ""
        subj_line = f" Subject: {subject}." if subject else ""
        prompt = (
            "Create multiple-choice questions for a student studying this topic. "
            "Each item must have four distinct options, exactly one correct answer, a brief explanation, "
            "and source_index set to 0. "
            f"{subj_line} Topic focus: {topic}.{desc_line} Difficulty: {difficulty}. Number of questions: {quantity}."
        )
    result = _generate_json(prompt, QUIZ_SCHEMA)
    questions = []
    for item in result.get("questions", [])[:quantity]:
        options = [str(x).strip() for x in item.get("options", [])]
        answer = str(item.get("answer", "")).strip()
        if len(options) != 4 or len(set(options)) != 4 or answer not in options:
            continue
        if passages:
            try:
                source_index = int(item.get("source_index", -1))
            except (TypeError, ValueError):
                continue
            if not 0 <= source_index < len(passages):
                continue
            source_text = passages[source_index]["text"]
            source_page = passages[source_index].get("page_number")
        else:
            source_text = ""
            source_page = None
        questions.append({"question": str(item.get("question", "")).strip(), "options": options,
                          "answer": answer, "explanation": str(item.get("explanation", "")).strip(),
                          "source": source_text,
                          "source_page": source_page})
    return questions
