"""End-to-end verification of backend/seed_demo.py against key API endpoints."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import db
import app as app_module
import seed_demo


def test_seed_demo_cli_and_endpoints(tmp_path: Path, monkeypatch):
    temp_db = tmp_path / "demo_test.db"
    real_db = Path(db.DEFAULT_DB_PATH).resolve()
    real_existed_before = real_db.exists()
    real_mtime_before = real_db.stat().st_mtime if real_existed_before else None

    # 1. Run seed_demo.py via CLI --db on a temp DB
    proc = subprocess.run(
        [sys.executable, str(Path(seed_demo.__file__).resolve()), "--db", str(temp_db)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert "SYNTHETIC DEMO DATA" in proc.stdout
    assert temp_db.is_file()

    # Verify primary backend/cognisync.db was NEVER mutated
    if real_existed_before:
        assert real_db.stat().st_mtime == real_mtime_before
    else:
        assert not real_db.exists()

    # 2. Point Flask app at the seeded temp DB and login as demo_student
    monkeypatch.setenv("COGNISYNC_DB_PATH", str(temp_db))
    monkeypatch.setattr(db, "DB_PATH", str(temp_db))
    app_module.app.config["TESTING"] = True
    client = app_module.app.test_client()

    login = client.post(
        "/login",
        json={"student_id": seed_demo.DEMO_STUDENT_ID, "password": seed_demo.DEMO_PASSWORD},
    )
    assert login.status_code == 200
    assert login.get_json()["success"] is True

    # 3. Verify GET /api/dashboard-meta
    meta = client.get("/api/dashboard-meta")
    assert meta.status_code == 200
    meta_data = meta.get_json()
    assert meta_data["student_id"] == seed_demo.DEMO_STUDENT_ID
    assert meta_data["log_count"] == 14
    assert meta_data["fatigue_estimate"]["status"] == "prediction"
    assert meta_data["commute_status"]["actual_duration_min"] > 0
    assert meta_data["workload_metrics"]["exam_count_next_7d"] >= 1

    # 4. Verify POST /api/predict-instant (personalized model + calibration active)
    pred = client.post(
        "/api/predict-instant",
        json={"subject": "Algorithms", "study_hour": 10, "study_duration": 1.5, "subject_difficulty": 3.0},
    )
    assert pred.status_code == 200
    pred_data = pred.get_json()
    assert pred_data["status"] == "personalized_subject_model"
    assert pred_data["calibration_applied"] is True
    assert pred_data["score"] is not None
    assert pred_data["prediction_interval"]["coverage"] == 0.8
    assert len(pred_data["feature_attributions"]) > 0

    # 5. Verify POST /api/retention-scenario
    scen = client.post(
        "/api/retention-scenario",
        json={"study_hour": 10, "study_duration": 1.5, "subject_difficulty": 3.0},
    )
    assert scen.status_code == 200
    scen_data = scen.get_json()
    assert scen_data["status"] == "scenario_index"
    assert scen_data["retention_index"] is not None
    assert len(scen_data["score_model_subjects"]) >= 1

    # 6. Verify POST /api/predict-delayed-retention
    delayed = client.post(
        "/api/predict-delayed-retention",
        json={"subject": "Algorithms", "delay_interval_days": 3, "initial_score": 84.0},
    )
    assert delayed.status_code == 200
    delayed_data = delayed.get_json()
    assert delayed_data["status"] == "delayed_retention_model"
    assert delayed_data["score"] is not None
    assert delayed_data["prediction_interval"]["coverage"] == 0.8

    # 7. Verify GET /api/model-status
    mstatus = client.get("/api/model-status")
    assert mstatus.status_code == 200
    ms_data = mstatus.get_json()
    assert ms_data["next_quiz_score"]["status"] == "active"
    assert ms_data["delayed_retention"]["status"] == "active"
    assert ms_data["fatigue"]["status"] == "pretrained_shared"

    # 8. Verify GET /api/quiz-history
    hist = client.get("/api/quiz-history")
    assert hist.status_code == 200
    hist_data = hist.get_json()
    attempts = hist_data.get("attempts") or hist_data.get("history") or []
    assert len(attempts) == 22  # 14 immediate + 8 delayed
    delayed_items = [a for a in attempts if a.get("is_delayed_retention")]
    immediate_items = [a for a in attempts if not a.get("is_delayed_retention")]
    assert len(immediate_items) == 14
    assert len(delayed_items) == 8

    # 9. Verify delayed schedules exist (2 pending/due + 8 completed)
    dq = client.get("/api/delayed-quizzes")
    assert dq.status_code == 200
    dq_data = dq.get_json()
    assert dq_data["counts"]["completed"] == 8
    assert dq_data["counts"]["due"] + dq_data["counts"]["pending"] == 2
