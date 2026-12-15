"""ChromaDB regression checks with fake embeddings: sizes, user isolation, deletion."""

from __future__ import annotations

import hashlib

import pytest

pytest.importorskip("chromadb")
import rag_engine  # noqa: E402


def _fake_embed(dims):
    def embed(texts, task_type):
        # Deterministic vectors so the same words land close together.
        out = []
        for text in texts:
            digest = hashlib.sha256(text.split()[0].encode()).digest()
            out.append([digest[i % len(digest)] / 255.0 + 0.01 for i in range(dims)])
        return out
    return embed


@pytest.fixture()
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("COGNISYNC_VECTOR_DIR", str(tmp_path / "vectors"))
    monkeypatch.setenv("GEMINI_EMBEDDING_DIMENSIONS", "8")
    monkeypatch.setattr(rag_engine, "_CHROMA_COLLECTION", None)
    monkeypatch.setattr(rag_engine, "_embed", _fake_embed(8))
    yield monkeypatch
    rag_engine._CHROMA_COLLECTION = None


def _chunks(*texts):
    return [{"text": t, "page_number": i + 1, "chunk_index": i} for i, t in enumerate(texts)]


def test_index_retrieve_is_user_scoped_and_delete_is_per_file(store):
    assert rag_engine.index_document(1, "a.pdf", "Physics", _chunks("optics lenses", "waves sound")) == 2
    rag_engine.index_document(1, "b.pdf", "Physics", _chunks("optics mirrors"))
    rag_engine.index_document(2, "a.pdf", "Physics", _chunks("optics other user"))

    hits = rag_engine.retrieve_indexed_chunks(1, ["a.pdf", "b.pdf"], "optics", limit=10)
    assert {h["filename"] for h in hits} == {"a.pdf", "b.pdf"} and len(hits) == 3
    assert "other user" not in " ".join(h["text"] for h in hits)
    assert hits[0]["page_number"] >= 1

    rag_engine.delete_indexed_document(1, "a.pdf")
    assert rag_engine.indexed_chunk_count(1, "a.pdf") == 0
    assert rag_engine.indexed_chunk_count(1, "b.pdf") == 1
    assert rag_engine.indexed_chunk_count(2, "a.pdf") == 1


def test_wrong_embedding_size_is_rejected_before_storing(store):
    store.setattr(rag_engine, "_embed", _fake_embed(5))
    with pytest.raises(rag_engine.GeminiGenerationError, match="wrong size"):
        rag_engine.index_document(1, "a.pdf", "Physics", _chunks("optics"))
    store.setattr(rag_engine, "_embed", _fake_embed(8))
    assert rag_engine.indexed_chunk_count(1, "a.pdf") == 0


def test_changing_dimensions_uses_a_separate_collection(store):
    rag_engine.index_document(1, "a.pdf", "Physics", _chunks("optics"))
    first = rag_engine._collection().name
    store.setenv("GEMINI_EMBEDDING_DIMENSIONS", "16")
    store.setattr(rag_engine, "_embed", _fake_embed(16))
    store.setattr(rag_engine, "_CHROMA_COLLECTION", None)
    assert rag_engine._collection().name != first and first.endswith("-8")
    # Old 8-dim vectors cannot collide with 16-dim ones; the file must be re-indexed.
    assert rag_engine.indexed_chunk_count(1, "a.pdf") == 0
    assert rag_engine.index_document(1, "a.pdf", "Physics", _chunks("optics")) == 1
