"""Flask blueprint for Textbook Meaning-Preservation Checker (PRD Section 6.14)."""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional, Tuple

from flask import Blueprint, jsonify, request, session

from db import get_db
from meaning_checker import check_meaning_preservation
from rag_engine import (
    GeminiConfigurationError,
    GeminiGenerationError,
    _generate_json,
    extract_pdf_chunks,
    retrieve_chunks,
    retrieve_indexed_chunks,
)

meaning_bp = Blueprint("meaning", __name__)

UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "uploads")

REVISION_SCHEMA: Dict[str, Any] = {
    "type": "OBJECT",
    "required": ["revised_text", "changes_summary"],
    "properties": {
        "revised_text": {"type": "STRING"},
        "changes_summary": {"type": "STRING"},
    },
}


def _get_current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    conn = get_db()
    try:
        return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    finally:
        conn.close()


def _safe_upload_path(stored_path: str) -> Optional[str]:
    normalized = str(stored_path or "").replace("\\", "/")
    if not normalized:
        return None
    root = os.path.abspath(UPLOAD_DIR)
    path = os.path.abspath(os.path.join(root, *normalized.split("/")))
    if os.path.commonpath([path, root]) != root:
        return None
    return path if os.path.isfile(path) else None


def _normalize_passages(raw_passages: Any) -> List[Dict[str, Any]]:
    normalized: List[Dict[str, Any]] = []
    if isinstance(raw_passages, str):
        if raw_passages.strip():
            return [{"text": raw_passages.strip(), "page_number": None}]
        return []
    if not isinstance(raw_passages, list):
        return []
    for item in raw_passages:
        if isinstance(item, str) and item.strip():
            normalized.append({"text": item.strip(), "page_number": None})
        elif isinstance(item, dict):
            text = str(item.get("text") or item.get("source") or item.get("content") or "").strip()
            if not text:
                continue
            page = item.get("page_number")
            if page is None:
                page = item.get("source_page", item.get("page"))
            normalized.append({
                "text": text,
                "page_number": page,
                "filename": item.get("filename") or item.get("document"),
            })
    return normalized


def _resolve_source_passages(
    user_id: int,
    data: Dict[str, Any],
    query_fallback: str,
) -> Tuple[List[Dict[str, Any]], Optional[Tuple[Dict[str, Any], int]]]:
    """Use supplied source_passages or retrieve them from the user's indexed PDFs."""
    direct = _normalize_passages(data.get("source_passages"))
    if direct:
        return direct, None

    selected_files = data.get("selected_files") or []
    subject = str(data.get("subject") or "").strip()
    topic = str(data.get("topic") or "").strip()

    if not isinstance(selected_files, list):
        return [], ({"error": "selected_files must be a list of filenames."}, 400)

    conn = get_db()
    try:
        if selected_files:
            placeholders = ",".join("?" for _ in selected_files)
            rows = conn.execute(
                f"SELECT filename, subject FROM syllabuses WHERE user_id = ? AND category = 'study_pdf' "
                f"AND filename IN ({placeholders})",
                (user_id, *selected_files),
            ).fetchall()
            if len(rows) != len(set(selected_files)):
                return [], ({"error": "One or more selected study documents were not found for your account."}, 400)
        elif subject:
            rows = conn.execute(
                "SELECT filename, subject FROM syllabuses WHERE user_id = ? AND category = 'study_pdf' AND subject = ?",
                (user_id, subject),
            ).fetchall()
        else:
            return [], (
                {"error": "Provide source_passages, selected_files, or a subject with uploaded study PDFs."},
                400,
            )
    finally:
        conn.close()

    filenames = [row["filename"] for row in rows]
    if not filenames:
        return [], ({"error": "No uploaded study PDFs found for the requested subject/files."}, 400)

    query = topic or (query_fallback[:400] if query_fallback else "")
    passages: List[Dict[str, Any]] = []
    retrieval_error: Optional[Exception] = None
    try:
        passages = retrieve_indexed_chunks(user_id, filenames, query, limit=12)
    except (GeminiConfigurationError, GeminiGenerationError) as exc:
        retrieval_error = exc
    except Exception as exc:
        retrieval_error = exc

    # Local PDF TF-IDF fallback if vector store/Gemini embeddings are unavailable
    if not passages:
        local_chunks: List[Dict[str, Any]] = []
        for fn in filenames:
            pdf_path = _safe_upload_path(fn)
            if not pdf_path:
                continue
            for ch in extract_pdf_chunks(pdf_path):
                ch["filename"] = fn
                local_chunks.append(ch)
        if local_chunks:
            combined_text = "\n".join(c["text"] for c in local_chunks)
            ranked = retrieve_chunks(combined_text, query, limit=10)
            if ranked:
                for item in ranked:
                    idx = item.get("chunk", 0)
                    page_num = local_chunks[idx]["page_number"] if 0 <= idx < len(local_chunks) else None
                    fname = local_chunks[idx].get("filename") if 0 <= idx < len(local_chunks) else None
                    passages.append({
                        "text": item["text"],
                        "page_number": page_num,
                        "filename": fname,
                    })
            else:
                passages = local_chunks[:10]

    if not passages:
        if isinstance(retrieval_error, GeminiConfigurationError):
            return [], ({"error": str(retrieval_error)}, 503)
        if isinstance(retrieval_error, GeminiGenerationError):
            return [], ({"error": str(retrieval_error)}, 502)
        return [], ({"error": "Could not retrieve source textbook passages for these files."}, 422)

    return _normalize_passages(passages), None


@meaning_bp.route("/api/check-meaning", methods=["POST"])
def check_meaning():
    user = _get_current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401

    data = request.get_json(silent=True) or {}
    simplified_text = str(data.get("simplified_text") or "").strip()
    if not simplified_text:
        return jsonify({"error": "simplified_text is required."}), 400

    passages, err = _resolve_source_passages(user["id"], data, simplified_text)
    if err:
        body, status = err
        return jsonify(body), status

    result = check_meaning_preservation(simplified_text, passages)
    result["source_passages_used"] = len(passages)
    return jsonify(result), 200


@meaning_bp.route("/api/revise-simplification", methods=["POST"])
def revise_simplification():
    user = _get_current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401

    data = request.get_json(silent=True) or {}
    simplified_text = str(data.get("simplified_text") or "").strip()
    if not simplified_text:
        return jsonify({"error": "simplified_text is required."}), 400

    passages, err = _resolve_source_passages(user["id"], data, simplified_text)
    if err:
        body, status = err
        return jsonify(body), status

    topic = str(data.get("topic") or "").strip()
    flagged_claims = data.get("flagged_claims")
    if not isinstance(flagged_claims, list) or not flagged_claims:
        initial_check = check_meaning_preservation(simplified_text, passages)
        flagged_claims = [c for c in initial_check.get("claims", []) if c.get("label") != "supported"]

    context_blocks = "\n\n".join(
        f"[Passage {idx + 1}; page {p.get('page_number', 'n/a')}] {p['text']}"
        for idx, p in enumerate(passages)
    )
    flagged_lines = []
    for item in flagged_claims:
        if isinstance(item, dict):
            claim_txt = str(item.get("claim") or "").strip()
            label = str(item.get("label") or "flagged")
            reason = str(item.get("reason") or "").strip()
            flags = item.get("flags") or []
            flag_msgs = "; ".join(str(f.get("message") or "") for f in flags if isinstance(f, dict))
            detail = flag_msgs or reason
            if claim_txt:
                flagged_lines.append(f"- [{label}] {claim_txt} -> Issue: {detail}")
        elif isinstance(item, str) and item.strip():
            flagged_lines.append(f"- {item.strip()}")

    flagged_section = "\n".join(flagged_lines) if flagged_lines else "- Ensure every sentence is strictly supported by the passages."
    prompt = (
        "Revise the simplified study explanation so that it is strictly faithful to the source textbook passages below.\n"
        "Rules:\n"
        "1. Preserve exact numbers, units, dates, negations, conditions, exceptions, and technical terms from the source.\n"
        "2. Fix every flagged issue listed below without introducing any facts not present in the passages.\n"
        "3. Keep the explanation clear, concise, and easy for a student to read.\n"
        f"Topic focus: {topic or 'main concepts'}\n\n"
        f"ORIGINAL SIMPLIFIED EXPLANATION:\n{simplified_text}\n\n"
        f"FLAGGED CLAIMS TO FIX:\n{flagged_section}\n\n"
        f"SOURCE TEXTBOOK PASSAGES:\n{context_blocks}"
    )

    try:
        generated = _generate_json(prompt, REVISION_SCHEMA)
    except GeminiConfigurationError as exc:
        return jsonify({"error": str(exc)}), 503
    except GeminiGenerationError as exc:
        return jsonify({"error": str(exc)}), 502

    revised_text = str(generated.get("revised_text") or "").strip()
    changes_summary = str(generated.get("changes_summary") or "").strip()
    if not revised_text:
        return jsonify({"error": "Gemini returned an empty revised explanation."}), 502

    recheck = check_meaning_preservation(revised_text, passages)
    recheck["source_passages_used"] = len(passages)

    return jsonify({
        "revised_text": revised_text,
        "changes_summary": changes_summary or "Revised flagged statements to match the source passages.",
        "check_result": recheck,
    }), 200
