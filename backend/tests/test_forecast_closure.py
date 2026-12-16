"""Closed feedback loop: a recorded forecast is matched once with the real quiz score."""

from __future__ import annotations

import pytest

import app as app_module
import db
import seed_demo


@pytest.fixture()
def demo_client(tmp_path, monkeypatch):
    demo_db = str(tmp_path / "demo.db")
    seed_demo.seed_demo_database(demo_db, quiet=True)
    monkeypatch.setenv("COGNISYNC_DB_PATH", demo_db)
    monkeypatch.setattr(db, "DB_PATH", demo_db)
    client = app_module.app.test_client()
    assert client.post("/login", json={"student_id": seed_demo.DEMO_STUDENT_ID,
                                       "password": seed_demo.DEMO_PASSWORD}).status_code == 200
    return client, demo_db


def test_forecast_is_matched_once_and_snapshot_is_audited(demo_client):
    client, demo_db = demo_client
    pred = client.post("/api/predict-instant", json={"subject": "Algorithms", "record_prediction": True}).get_json()
    assert pred["status"] == "personalized_subject_model", pred
    assert pred["prediction_id"] and pred["scenario"]["context_meta"]["schema_version"] == "context_v1"

    submit = {"score": 70, "total_questions": 5, "subject": "Algorithms", "score_prediction_id": pred["prediction_id"]}
    assert client.post("/api/submit-quiz-score", json=submit).status_code == 200
    conn = db.get_db(demo_db)
    row = conn.execute("SELECT * FROM score_predictions WHERE id = ?", (pred["prediction_id"],)).fetchone()
    conn.close()
    assert row["actual_score"] == 70 and row["quiz_attempt_id"] is not None
    assert row["prediction_error"] == pytest.approx(row["predicted_score"] - 70)
    assert row["absolute_error"] == pytest.approx(abs(row["predicted_score"] - 70))

    assert client.post("/api/submit-quiz-score", json=submit).status_code == 400  # already matched
    other = client.post("/api/predict-instant", json={"subject": "Algorithms", "record_prediction": True}).get_json()
    wrong_subject = {**submit, "subject": "History", "score_prediction_id": other["prediction_id"]}
    assert client.post("/api/submit-quiz-score", json=wrong_subject).status_code == 400
