"""PDF upload: Gemini-suggested subject, student confirmation/edit/cancel, and failure cleanup."""

from __future__ import annotations

import io
import os
import sqlite3
import time

import fitz
import pytest

import app as app_module


def _pdf_bytes():
    doc = fitz.open()
    doc.new_page().insert_text((72, 72), "Snell's law relates angles of refraction in optics.")
    data = doc.tobytes()
    doc.close()
    return data


@pytest.fixture()
def fake_gemini(monkeypatch):
    monkeypatch.setattr(app_module, "classify_document", lambda text: {"subject": "Physics", "confidence": 0.91})
    calls = []
    monkeypatch.setattr(app_module, "index_document",
                        lambda uid, fn, subject, chunks, progress_callback=None: calls.append((uid, fn, subject)) or len(chunks))
    return calls


def _upload(client):
    resp = client.post("/api/upload-syllabus", data={"file": (io.BytesIO(_pdf_bytes()), "notes.pdf")},
                       content_type="multipart/form-data")
    assert resp.status_code == 202, resp.get_json()
    return resp.get_json()["job_id"]


def _wait(client, job_id, status):
    for _ in range(200):
        job = client.get(f"/api/upload-jobs/{job_id}").get_json()
        if job.get("status") == status:
            return job
        time.sleep(0.02)
    raise AssertionError(f"job never reached {status}: {job}")


def _syllabus_rows(db_path):
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute("SELECT filename, subject, subject_slug FROM syllabuses").fetchall()
    finally:
        conn.close()


def test_student_can_rename_the_suggested_subject(auth_client, isolated_db, fake_gemini, make_client):
    job_id = _upload(auth_client)
    job = _wait(auth_client, job_id, "awaiting_subject")
    assert job["suggested_subject"] == "Physics" and job["subject_confidence"] == 0.91

    other = make_client()
    other.post("/register", json={"student_id": "intruder", "password": "IntruderPass123!"})
    assert other.post(f"/api/upload-jobs/{job_id}/subject", json={"subject": "Mine"}).status_code == 404
    assert auth_client.post(f"/api/upload-jobs/{job_id}/subject", json={"subject": " "}).status_code == 400

    assert auth_client.post(f"/api/upload-jobs/{job_id}/subject", json={"subject": "Optics 101"}).status_code == 200
    done = _wait(auth_client, job_id, "completed")
    rows = _syllabus_rows(isolated_db)
    assert [(r[1], r[2]) for r in rows] == [("Optics 101", "optics-101")]
    assert fake_gemini[0][2] == "Optics 101" and done["subject"] == "Optics 101"
    assert os.path.isfile(app_module.syllabus_path(rows[0][0]))


def test_cancel_leaves_nothing_behind(auth_client, isolated_db, fake_gemini):
    job_id = _upload(auth_client)
    _wait(auth_client, job_id, "awaiting_subject")
    auth_client.post(f"/api/upload-jobs/{job_id}/subject", json={"action": "cancel"})
    _wait(auth_client, job_id, "cancelled")
    assert _syllabus_rows(isolated_db) == [] and fake_gemini == []
    staging = os.path.join(app_module.app.config["UPLOAD_FOLDER"], ".staging")
    assert not os.listdir(staging)


def test_indexing_failure_removes_the_saved_pdf_and_record(auth_client, isolated_db, monkeypatch):
    monkeypatch.setattr(app_module, "classify_document", lambda text: {"subject": "Physics", "confidence": 0.9})

    def broken_index(*args, **kwargs):
        raise app_module.GeminiGenerationError("embedding quota exceeded")
    monkeypatch.setattr(app_module, "index_document", broken_index)

    job_id = _upload(auth_client)
    _wait(auth_client, job_id, "awaiting_subject")
    auth_client.post(f"/api/upload-jobs/{job_id}/subject", json={"subject": "Physics"})
    job = _wait(auth_client, job_id, "failed")
    assert "quota" in job["error"]
    assert _syllabus_rows(isolated_db) == []
    subject_dir = os.path.join(app_module.app.config["UPLOAD_FOLDER"], "1", "physics")
    assert not os.path.isdir(subject_dir) or not os.listdir(subject_dir)


def test_confirm_subject_immediately_clears_awaiting_subject_status(auth_client, isolated_db, monkeypatch):
    import threading
    indexing_started = threading.Event()
    allow_finish = threading.Event()
    monkeypatch.setattr(app_module, "classify_document", lambda text: {"subject": "Physics", "confidence": 0.9})

    def slow_index(uid, fn, subject, chunks, progress_callback=None):
        indexing_started.set()
        allow_finish.wait(timeout=5)
        return len(chunks)

    monkeypatch.setattr(app_module, "index_document", slow_index)

    job_id = _upload(auth_client)
    _wait(auth_client, job_id, "awaiting_subject")
    resp = auth_client.post(f"/api/upload-jobs/{job_id}/subject", json={"subject": "Physics"})
    assert resp.status_code == 200

    # Immediately after confirmation and while indexing is running, status must NOT remain awaiting_subject.
    snap = auth_client.get(f"/api/upload-jobs/{job_id}").get_json()
    assert snap["status"] == "processing"
    assert indexing_started.wait(timeout=3)
    snap_during = auth_client.get(f"/api/upload-jobs/{job_id}").get_json()
    assert snap_during["status"] == "processing"

    allow_finish.set()
    done = _wait(auth_client, job_id, "completed")
    assert done["chunk_count"] >= 1
