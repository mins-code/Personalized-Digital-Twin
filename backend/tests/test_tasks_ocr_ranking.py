"""Tests for pending tasks CRUD & workload integration, model-ranked study windows,
scanned study PDF OCR fallback, and meaning-checker evaluation suite."""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import fitz
import pytest

import context_builder
import db
import models
import rag_engine
import seed_demo

REPO_ROOT = Path(__file__).resolve().parents[2]


# ── 1. Pending Tasks CRUD, Isolation, Workload & Point-in-Time Context ──────

def test_pending_tasks_crud_isolation_and_status_toggle(make_client):
    anon = make_client()
    assert anon.get("/api/tasks").status_code == 401

    client_a = make_client()
    client_b = make_client()
    assert client_a.post("/register", json={"student_id": "tasks_a", "password": "PassTasks1!"}).status_code == 200
    assert client_b.post("/register", json={"student_id": "tasks_b", "password": "PassTasks2!"}).status_code == 200

    # Validation checks
    assert client_a.post("/api/tasks", json={"title": "   "}).status_code == 400
    assert client_a.post("/api/tasks", json={"title": "Bad effort", "estimated_effort_hours": 0.1}).status_code == 400
    assert client_a.post("/api/tasks", json={"title": "Bad date", "due_date": "not-a-date"}).status_code == 400

    # Create two pending tasks for User A
    r1 = client_a.post(
        "/api/tasks",
        json={
            "title": "Graph theory problem set",
            "subject": "Algorithms",
            "due_date": "2026-05-01",
            "estimated_effort_hours": 3.5,
        },
    )
    assert r1.status_code == 201
    t1 = r1.get_json()["task"]
    assert t1["status"] == "pending"
    assert t1["completed_at"] is None

    r2 = client_a.post(
        "/api/tasks",
        json={
            "title": "Read OS paging chapter",
            "subject": "Operating Systems",
            "estimated_effort_hours": 1.5,
        },
    )
    assert r2.status_code == 201
    t2 = r2.get_json()["task"]

    # GET summary reflects both open tasks (5.0h total)
    listed = client_a.get("/api/tasks").get_json()
    assert len(listed["tasks"]) == 2
    assert listed["summary"]["pending_count"] == 2
    assert listed["summary"]["confirmed_pending_task_count"] == 2
    assert listed["summary"]["estimated_pending_effort_hours"] == 5.0

    # User B cannot see, update, or delete User A's tasks
    assert client_b.get("/api/tasks").get_json()["tasks"] == []
    assert client_b.put(f"/api/tasks/{t1['id']}", json={"status": "completed"}).status_code == 404
    assert client_b.delete(f"/api/tasks/{t1['id']}").status_code == 404

    # Toggle t1 pending -> completed sets completed_at and updates summary
    done = client_a.put(f"/api/tasks/{t1['id']}", json={"status": "completed"})
    assert done.status_code == 200
    done_data = done.get_json()
    assert done_data["task"]["status"] == "completed"
    assert done_data["task"]["completed_at"] is not None
    assert done_data["summary"]["pending_count"] == 1
    assert done_data["summary"]["estimated_pending_effort_hours"] == 1.5

    # Filter by status
    assert len(client_a.get("/api/tasks?status=pending").get_json()["tasks"]) == 1
    assert len(client_a.get("/api/tasks?status=completed").get_json()["tasks"]) == 1

    # Reopen t1 completed -> pending clears completed_at
    reopened = client_a.put(f"/api/tasks/{t1['id']}", json={"status": "pending", "estimated_effort_hours": 4.0})
    assert reopened.status_code == 200
    assert reopened.get_json()["task"]["status"] == "pending"
    assert reopened.get_json()["task"]["completed_at"] is None
    assert reopened.get_json()["summary"]["estimated_pending_effort_hours"] == 5.5

    # Delete t2
    dele = client_a.delete(f"/api/tasks/{t2['id']}")
    assert dele.status_code == 200
    assert dele.get_json()["deleted_id"] == t2["id"]
    assert dele.get_json()["summary"]["pending_count"] == 1
    assert dele.get_json()["summary"]["estimated_pending_effort_hours"] == 4.0


def test_pending_tasks_workload_and_context_builder_point_in_time(auth_client, isolated_db):
    # Backward compatibility: pending_tasks=None keeps None counts and 0 points
    base_wl = models.calculate_workload_metrics([], reference_date="2026-04-13")
    assert base_wl["confirmed_pending_task_count"] is None
    assert base_wl["estimated_pending_effort_hours"] is None
    assert base_wl["pending_tasks_source"] == "none"
    assert base_wl["workload_contributors"]["pending_tasks_points"] == 0.0

    # Student-supplied pending tasks feed into workload_score and contributors
    tasks = [
        {"title": "HW 1", "status": "pending", "estimated_effort_hours": 3.0},
        {"title": "HW 2", "status": "pending", "estimated_effort_hours": 2.0},
        {"title": "Done", "status": "completed", "estimated_effort_hours": 10.0},
    ]
    with_tasks = models.calculate_workload_metrics([], reference_date="2026-04-13", pending_tasks=tasks)
    assert with_tasks["confirmed_pending_task_count"] == 2
    assert with_tasks["estimated_pending_effort_hours"] == 5.0
    assert with_tasks["pending_tasks_source"] == "student_supplied"
    assert with_tasks["workload_contributors"]["pending_tasks_points"] == 15.0  # min(25, 5*3)
    assert with_tasks["workload_score"] == 15.0

    # Dashboard meta reflects live pending tasks from DB
    auth_client.post(
        "/api/tasks",
        json={"title": "Essay draft", "subject": "History", "estimated_effort_hours": 4.0},
    )
    meta = auth_client.get("/api/dashboard-meta").get_json()
    wl = meta["workload_metrics"]
    assert wl["confirmed_pending_task_count"] == 1
    assert wl["estimated_pending_effort_hours"] == 4.0
    assert wl["workload_contributors"]["pending_tasks_points"] == 12.0

    # Point-in-time filtering in context_builder.load_pending_tasks & build_score_context
    conn = db.get_db(isolated_db)
    uid = conn.execute("SELECT id FROM users WHERE student_id = 'test_student'").fetchone()["id"]
    conn.execute("DELETE FROM pending_tasks WHERE user_id = ?", (uid,))
    as_of = "2026-03-10 12:00:00"
    # 1. Open task created before as_of -> INCLUDED
    conn.execute(
        """
        INSERT INTO pending_tasks (user_id, title, subject, estimated_effort_hours, status, created_at)
        VALUES (?, 'Open past', 'Physics', 2.0, 'pending', '2026-03-08 09:00:00')
        """,
        (uid,),
    )
    # 2. Task completed AFTER as_of (still pending at as_of!) -> INCLUDED
    conn.execute(
        """
        INSERT INTO pending_tasks (user_id, title, subject, estimated_effort_hours, status, completed_at, created_at)
        VALUES (?, 'Completed later', 'Physics', 3.0, 'completed', '2026-03-11 09:00:00', '2026-03-09 09:00:00')
        """,
        (uid,),
    )
    # 3. Task completed BEFORE as_of -> EXCLUDED
    conn.execute(
        """
        INSERT INTO pending_tasks (user_id, title, subject, estimated_effort_hours, status, completed_at, created_at)
        VALUES (?, 'Already done', 'Physics', 4.0, 'completed', '2026-03-09 18:00:00', '2026-03-07 09:00:00')
        """,
        (uid,),
    )
    # 4. Future task created AFTER as_of -> EXCLUDED
    conn.execute(
        """
        INSERT INTO pending_tasks (user_id, title, subject, estimated_effort_hours, status, created_at)
        VALUES (?, 'Future task', 'Physics', 5.0, 'pending', '2026-03-10 12:00:01')
        """,
        (uid,),
    )
    conn.commit()

    pit_tasks = context_builder.load_pending_tasks(conn, uid, as_of=as_of)
    pit_titles = {t["title"] for t in pit_tasks}
    assert pit_titles == {"Open past", "Completed later"}

    ctx = context_builder.build_score_context(conn, uid, "Physics", as_of=as_of)
    conn.close()
    assert ctx["context_meta"]["pending_task_count"] == 2
    assert ctx["context_meta"]["estimated_pending_effort_hours"] == 5.0
    assert ctx["workload_score"] == 15.0  # 5.0h * 3.0


# ── 2. Model-Ranked Study Windows ───────────────────────────────────────────

def _make_hour_sensitive_attempts(n: int = 12):
    """Build synthetic attempts where morning study hours score clearly higher than late evening."""
    base = datetime(2026, 3, 1, 9, 0, 0)
    rows = []
    for i in range(n):
        hour = 8 + (i % 7) * 2  # 8, 10, 12, 14, 16, 18, 20
        dur = 1.0 + (i % 3) * 0.5
        diff = 3.0
        # Strong negative slope on study_hour so morning (08:00-10:00) beats evening (18:00-20:00)
        score = max(35.0, min(96.0, 95.0 - 2.2 * (hour - 8) + 4.0 * dur))
        snap = {
            "study_duration_hrs": dur,
            "study_hour": hour,
            "subject_difficulty": diff,
            "sleep_hours": 7.5,
            "readiness_score": 75.0,
            "workload_score": 25.0,
            "commute_deviation": 2.0,
            "prior_subject_score": 78.0,
            "prior_perceived_difficulty": 3.0,
        }
        rows.append({
            "id": i + 1,
            "topic": f"Topic {i % 3}",
            "created_at": (base + timedelta(days=i)).strftime("%Y-%m-%d %H:%M:%S"),
            "score": round(score, 1),
            "feature_snapshot": json.dumps(snap),
        })
    return rows


def test_rank_study_windows_fallback_and_model_ranked():
    events = [
        {"event_type": "class", "day_of_week": 0, "start_time": "09:00", "end_time": "11:00"},
    ]
    # Monday 2026-04-13 with 30-min commute blocks 08:30-11:30 (so 08:00, 09:00, 10:00, 11:00 blocked!)
    windows = models.recommend_study_windows(events, "2026-04-13", commute_one_way_min=30)
    starts = [w["start_time"] for w in windows]
    assert "08:00" not in starts and "11:00" not in starts and "12:00" in starts

    base_scenario = {
        "study_duration_hrs": 2.0,
        "study_hour": 12,
        "subject_difficulty": 3.0,
        "sleep_hours": 7.5,
        "readiness_score": 75.0,
        "workload_score": 25.0,
        "commute_deviation": 2.0,
        "prior_subject_score": 78.0,
        "prior_perceived_difficulty": 3.0,
    }

    # 1. Below 10 attempts -> availability_fallback in chronological order
    few = _make_hour_sensitive_attempts(5)
    fb = models.rank_study_windows(windows, {"Algorithms": few}, base_scenario)
    assert [w["start_time"] for w in fb] == starts
    assert all(w["ranking_mode"] == "availability_fallback" for w in fb)
    assert all(w["predicted_score"] is None and w["ranked_subject"] is None for w in fb)

    # 2. >= 10 linked attempts -> model_ranked sorted descending by predicted_score
    enough = _make_hour_sensitive_attempts(14)
    ranked = models.rank_study_windows(
        windows,
        {"Algorithms": enough, "History": few},
        base_scenario,
        calibration_by_subject={"Algorithms": (-1.5, 6)},
    )
    assert len(ranked) == len(windows)
    assert all(w["ranking_mode"] == "model_ranked" for w in ranked)
    assert all(w["ranked_subject"] == "Algorithms" for w in ranked)
    # Schedule/commute blocked hours still excluded
    assert all(w["start_time"] not in ("08:00", "09:00", "10:00", "11:00") for w in ranked)
    # Sorted descending by predicted_score
    scores = [w["predicted_score"] for w in ranked]
    assert scores == sorted(scores, reverse=True)
    # Earlier unblocked hour (12:00) beats late evening (21:00)
    assert ranked[0]["start_time"] == "12:00"
    assert ranked[0]["prediction_interval"]["coverage"] == pytest.approx(0.80)
    assert "Estimated " in ranked[0]["reason"]
    assert "Algorithms" in ranked[0]["reason"]


def test_dashboard_meta_model_ranked_windows_and_demo_seed_tasks(tmp_path: Path, monkeypatch):
    temp_db = tmp_path / "seeded_round2.db"
    summary = seed_demo.seed_demo_database(db_path=str(temp_db), quiet=True)
    assert summary["pending_tasks"] == 3
    assert summary["completed_tasks"] == 1

    monkeypatch.setenv("COGNISYNC_DB_PATH", str(temp_db))
    monkeypatch.setattr(db, "DB_PATH", str(temp_db))
    import app as app_module
    app_module.app.config["TESTING"] = True
    client = app_module.app.test_client()

    assert client.post(
        "/login",
        json={"student_id": seed_demo.DEMO_STUDENT_ID, "password": seed_demo.DEMO_PASSWORD},
    ).status_code == 200

    # Verify /api/tasks returns 3 pending + 1 completed seeded tasks
    tasks_resp = client.get("/api/tasks")
    assert tasks_resp.status_code == 200
    tasks_data = tasks_resp.get_json()
    assert len(tasks_data["tasks"]) == 4
    assert tasks_data["summary"]["pending_count"] == 3
    assert tasks_data["summary"]["estimated_pending_effort_hours"] == 6.0

    # Verify /api/dashboard-meta integrates pending tasks AND model-ranked study windows
    meta = client.get("/api/dashboard-meta").get_json()
    assert meta["workload_metrics"]["confirmed_pending_task_count"] == 3
    assert meta["workload_metrics"]["estimated_pending_effort_hours"] == 6.0
    assert meta["recommended_windows"]
    first_win = meta["recommended_windows"][0]
    assert first_win["ranking_mode"] == "model_ranked"
    assert first_win["ranked_subject"] == "Algorithms"
    assert first_win["predicted_score"] is not None
    assert first_win["prediction_interval"]["coverage"] == pytest.approx(0.80)

    # Requesting a subject with < 10 attempts falls back gracefully
    meta_os = client.get("/api/dashboard-meta?subject=Operating%20Systems").get_json()
    # Either falls back to Algorithms (most-attempted eligible) or availability_fallback, never 500
    assert meta_os["recommended_windows"]
    assert meta_os["recommended_windows"][0]["ranking_mode"] in ("model_ranked", "availability_fallback")


# ── 3. Scanned Study PDF OCR Path ───────────────────────────────────────────

def _create_image_only_pdf(path: Path, text: str = "DYNAMIC PROGRAMMING MEMOIZATION 2026") -> None:
    """Create a genuine image-only PDF with ZERO selectable text layer."""
    # Step 1: Render text to a PNG raster image in a scratch doc
    tmp_doc = fitz.open()
    tmp_page = tmp_doc.new_page(width=600, height=200)
    tmp_page.insert_text((30, 110), text, fontsize=24, fontname="helv", color=(0, 0, 0))
    pix = tmp_page.get_pixmap(dpi=200, alpha=False)
    png_bytes = pix.tobytes("png")
    tmp_doc.close()

    # Step 2: Embed ONLY the PNG image into the target PDF (no text objects at all)
    out_doc = fitz.open()
    out_page = out_doc.new_page(width=600, height=200)
    out_page.insert_image(out_page.rect, stream=png_bytes)
    out_doc.save(str(path))
    out_doc.close()


def _create_text_pdf(path: Path, text: str = "Normal selectable textbook paragraph about binary search.") -> None:
    doc = fitz.open()
    page = doc.new_page(width=600, height=200)
    page.insert_text((30, 80), text, fontsize=14, fontname="helv")
    doc.save(str(path))
    doc.close()


def test_scanned_pdf_ocr_mocked_and_real(tmp_path: Path, monkeypatch):
    scanned_pdf = tmp_path / "scanned.pdf"
    text_pdf = tmp_path / "normal.pdf"
    _create_image_only_pdf(scanned_pdf, "DYNAMIC PROGRAMMING MEMOIZATION")
    _create_text_pdf(text_pdf)

    # Confirm scanned PDF genuinely has no text layer
    with fitz.open(str(scanned_pdf)) as doc:
        assert doc[0].get_text("text").strip() == ""

    # 1. Normal text PDF yields ocr_used=False
    normal_chunks = rag_engine.extract_pdf_chunks(str(text_pdf))
    assert len(normal_chunks) == 1
    assert normal_chunks[0]["ocr_used"] is False
    assert "binary search" in normal_chunks[0]["text"].lower()

    # 2. Mocked OCR check: image-only PDF triggers OCR and sets ocr_used=True
    ocr_calls = []

    def fake_ocr(img_bytes: bytes) -> str:
        ocr_calls.append(len(img_bytes))
        return "Mocked OCR extracted textbook content about memoization."

    monkeypatch.setattr(rag_engine, "_run_ocr_on_image_bytes", fake_ocr)
    mocked_chunks = rag_engine.extract_pdf_chunks(str(scanned_pdf))
    assert len(ocr_calls) == 1
    assert len(mocked_chunks) == 1
    assert mocked_chunks[0]["ocr_used"] is True
    assert "memoization" in mocked_chunks[0]["text"].lower()

    mocked_text = rag_engine.extract_text_from_pdf(str(scanned_pdf))
    assert "memoization" in mocked_text.lower()

    # 3. Graceful empty result if OCR yields nothing
    monkeypatch.setattr(rag_engine, "_run_ocr_on_image_bytes", lambda _b: "")
    assert rag_engine.extract_pdf_chunks(str(scanned_pdf)) == []
    assert rag_engine.extract_text_from_pdf(str(scanned_pdf)) == ""

    # 4. Real OCR check if RapidOCR/pytesseract is installed in this environment
    monkeypatch.undo()
    if rag_engine.ocr_available():
        real_chunks = rag_engine.extract_pdf_chunks(str(scanned_pdf))
        assert len(real_chunks) >= 1
        assert real_chunks[0]["ocr_used"] is True
        combined = " ".join(c["text"].lower() for c in real_chunks)
        assert "dynamic" in combined or "programming" in combined or "memoization" in combined


# ── 4. Meaning-Checker Evaluation Suite Validation ──────────────────────────

def test_meaning_eval_dataset_and_harness(tmp_path: Path):
    dataset_path = REPO_ROOT / "meaning_eval" / "labelled_claims.json"
    script_path = REPO_ROOT / "meaning_eval" / "evaluate_meaning_checker.py"
    assert dataset_path.is_file(), "meaning_eval/labelled_claims.json missing"
    assert script_path.is_file(), "meaning_eval/evaluate_meaning_checker.py missing"

    data = json.loads(dataset_path.read_text(encoding="utf-8"))
    claims = data["claims"] if isinstance(data, dict) and "claims" in data else data
    assert len(claims) >= 50

    expected_categories = {
        "supported",
        "contradicted",
        "insufficiently_supported",
        "number_unit_change",
        "negation_change",
        "condition_change",
        "technical_term_change",
    }
    present_categories = {item["category"] for item in claims}
    assert expected_categories <= present_categories

    # Run evaluate_meaning_checker.py writing into tmp_path so we verify clean execution
    out_json = tmp_path / "eval_results.json"
    out_md = tmp_path / "eval_report.md"
    proc = subprocess.run(
        [
            sys.executable,
            str(script_path),
            "--out-json",
            str(out_json),
            "--out-md",
            str(out_md),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    assert out_json.is_file()
    assert out_md.is_file()

    results = json.loads(out_json.read_text(encoding="utf-8"))
    primary = results["primary_evaluation"]

    assert primary["accuracy"] >= 0.80
    assert primary["macro_f1"] >= 0.80
    assert primary["false_alarm_rate"] <= 0.25
    assert "confusion_matrix" in primary

    report_md = out_md.read_text(encoding="utf-8")
    assert "advisory" in report_md.lower()
