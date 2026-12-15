"""Score-model training threshold and failed-training behaviour."""

from __future__ import annotations

import json

import pytest

import app as app_module
import db
import ml_registry
import models
import seed_demo


def _attempts(n):
    return [{"id": i + 1, "topic": "t", "created_at": f"2026-01-{i + 1:02d} 10:00:00", "score": 50 + i,
             "feature_snapshot": json.dumps({"study_duration_hrs": 1 + i % 3, "study_hour": 9 + i % 5,
                                             "subject_difficulty": 3})} for i in range(n)]


SCENARIO = {"study_duration_hrs": 2, "study_hour": 10, "subject_difficulty": 3}


@pytest.mark.parametrize("n, status", [(models.SCORE_MIN_SAMPLES - 1, "insufficient_data"),
                                       (models.SCORE_MIN_SAMPLES, "personalized_subject_model"),
                                       (models.SCORE_MIN_SAMPLES + 1, "personalized_subject_model")])
def test_training_threshold(n, status):
    out = models.predict_subject_score(_attempts(n), SCENARIO)
    assert out["status"] == status and out["training_samples"] == n
    if status == "insufficient_data":
        assert out["samples_remaining"] == 1 and out["score"] is None
    else:
        assert 0 <= out["score"] <= 100 and out["training_cutoff"].startswith(f"2026-01-{n:02d}")


class _BrokenPipeline:
    def fit(self, X, y):
        raise RuntimeError("solver did not converge")


def test_failed_fit_is_reported_registered_and_recovers(tmp_path, monkeypatch):
    demo_db = str(tmp_path / "demo.db")
    seed_demo.seed_demo_database(demo_db, quiet=True)
    monkeypatch.setenv("COGNISYNC_DB_PATH", demo_db)
    monkeypatch.setattr(db, "DB_PATH", demo_db)
    client = app_module.app.test_client()
    client.post("/login", json={"student_id": seed_demo.DEMO_STUDENT_ID, "password": seed_demo.DEMO_PASSWORD})
    conn = db.get_db(demo_db)
    uid = conn.execute("SELECT id FROM users WHERE student_id = ?", (seed_demo.DEMO_STUDENT_ID,)).fetchone()[0]
    before = conn.execute("SELECT COUNT(*) FROM score_predictions").fetchone()[0]
    conn.close()

    real_builder = models._build_candidate_pipeline
    monkeypatch.setattr(models, "_build_candidate_pipeline", lambda name: (_BrokenPipeline(), {}))
    failed = client.post("/api/predict-instant", json={"subject": "Algorithms", "record_prediction": True})
    assert failed.status_code == 200
    body = failed.get_json()
    assert body["status"] == "model_error" and body["score"] is None and body["prediction_id"] is None
    assert "did not converge" in body["message"]
    assert ml_registry.get_latest_model_status(uid, model_type="next_quiz_score", subject="Algorithms")["status"] == "failed"
    conn = db.get_db(demo_db)
    assert conn.execute("SELECT COUNT(*) FROM score_predictions").fetchone()[0] == before
    conn.close()

    monkeypatch.setattr(models, "_build_candidate_pipeline", real_builder)
    ok = client.post("/api/predict-instant", json={"subject": "Algorithms"}).get_json()
    assert ok["status"] == "personalized_subject_model"
    assert ml_registry.get_latest_model_status(uid, model_type="next_quiz_score", subject="Algorithms")["status"] == "active"
