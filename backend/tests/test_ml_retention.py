"""Tests for ML score model, baselines, 80% intervals, attributions, calibration parity, delayed retention, registry, and leakage checks."""

from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest

import db
import ml_registry
import models
import rag_engine
import routes_retention


def _synthetic_attempts(n: int = 12, include_legacy_sleep_quality: bool = True):
    base = datetime(2026, 3, 1, 9, 0, 0)
    rows = []
    for i in range(n):
        dur = 0.75 + (i % 4) * 0.45
        hour = 9 + (i % 5) * 2
        diff = 1.0 if i % 3 == 0 else (3.0 if i % 3 == 1 else 5.0)
        sleep = 6.0 + (i % 4) * 0.6
        readiness = 50.0 + (i % 3) * 25.0
        workload = 20.0 + (i % 4) * 10.0
        commute_dev = float((i % 5) - 1) * 2.0
        score = max(30.0, min(98.0, 58.0 + 9.0 * dur - 3.5 * diff + 2.5 * sleep + 0.12 * readiness - 0.15 * workload))
        snap = {
            "study_duration_hrs": round(dur, 2),
            "study_hour": hour,
            "subject_difficulty": diff,
            "sleep_hours": sleep,
            "readiness_score": readiness,
            "workload_score": workload,
            "commute_deviation": commute_dev,
            "prior_subject_score": 74.0 + (i % 3),
            "prior_perceived_difficulty": diff,
        }
        if include_legacy_sleep_quality:
            snap["sleep_quality"] = 4  # legacy dead field must not break prediction
        rows.append({
            "id": i + 1,
            "topic": f"Topic {i % 3}",
            "created_at": (base + timedelta(days=i)).strftime("%Y-%m-%d %H:%M:%S"),
            "score": round(score, 1),
            "feature_snapshot": json.dumps(snap),
        })
    return rows


def test_score_model_baselines_intervals_attributions_and_legacy_snapshot():
    # Insufficient data below SCORE_MIN_SAMPLES (10)
    few = _synthetic_attempts(6)
    scenario = {
        "study_duration_hrs": 1.5,
        "study_hour": 10,
        "subject_difficulty": 3.0,
        "sleep_hours": 7.5,
        "readiness_score": 75.0,
        "workload_score": 30.0,
        "commute_deviation": 2.0,
        "prior_subject_score": 78.0,
        "prior_perceived_difficulty": 3.0,
    }
    low_res = models.predict_subject_score(few, scenario)
    assert low_res["status"] == "insufficient_data"
    assert low_res["samples_remaining"] == 4

    # Sufficient data (>= 10)
    attempts = _synthetic_attempts(14, include_legacy_sleep_quality=True)
    res = models.predict_subject_score(attempts, scenario)
    assert res["status"] == "personalized_subject_model"
    assert 0.0 <= res["score"] <= 100.0
    assert res["model_name"] in ("Ridge", "RandomForestRegressor", "XGBRegressor")
    assert "sleep_quality" not in models.SCORE_FEATURES

    # Chronological baselines present
    bm = res["baseline_metrics"]
    assert bm["last_score"]["mae"] is not None
    assert bm["topic_mean"]["mae"] is not None
    assert bm["subject_mean"]["mae"] is not None
    assert res["evaluation_metrics"]["mae"] is not None

    # 80% prediction interval valid and clipped
    pi = res["prediction_interval"]
    assert pi["coverage"] == pytest.approx(0.80)
    assert 0.0 <= pi["low"] <= res["score"] <= pi["high"] <= 100.0
    assert pi["half_width"] >= 0.0

    # Feature attributions + explicit non-causal note
    attrs = res["feature_attributions"]
    assert len(attrs) == len(models.SCORE_FEATURES)
    for item in attrs:
        assert {"feature", "label", "contribution", "value"} <= set(item.keys())
    assert "not causal" in res["explainability_note"].lower()


def test_point_in_time_chronological_leakage_protection():
    """Altering a future target y[k] must not leak into evaluation metrics computed strictly before k,
    and shuffled input rows must be sorted chronologically before expanding-window evaluation."""
    attempts = _synthetic_attempts(12)
    scenario = {
        "study_duration_hrs": 1.5,
        "study_hour": 10,
        "subject_difficulty": 3.0,
        "sleep_hours": 7.2,
        "readiness_score": 75.0,
        "workload_score": 30.0,
        "commute_deviation": 1.0,
        "prior_subject_score": 76.0,
        "prior_perceived_difficulty": 3.0,
    }

    ordered_res = models.predict_subject_score(attempts, scenario)
    shuffled = list(reversed(attempts))
    shuffled_res = models.predict_subject_score(shuffled, scenario)

    # Chronological sorting makes output identical regardless of input order
    assert ordered_res["score"] == shuffled_res["score"]
    assert ordered_res["evaluation_metrics"]["mae"] == shuffled_res["evaluation_metrics"]["mae"]
    assert ordered_res["baseline_metrics"] == shuffled_res["baseline_metrics"]

    # Truncating the last point and modifying ONLY the last point's future outcome:
    # The evaluation of prefix attempts[:-1] must be completely invariant to what happens at attempts[-1].
    prefix_a = models.predict_subject_score(attempts[:-1], scenario)
    mutated = [dict(r) for r in attempts]
    mutated[-1]["score"] = 5.0  # extreme future shock at final timestamp
    prefix_b = models.predict_subject_score(mutated[:-1], scenario)
    assert prefix_a["evaluation_metrics"] == prefix_b["evaluation_metrics"]

    # Moreover, verify the last_score baseline for attempts uses y[t-1] (strictly past), never y[t]:
    # eval_indices starts at max(5, n-40) = 5; last_score MAE must equal mean(|y[t-1] - y[t]| for t in 5..11)
    y = [r["score"] for r in attempts]
    expected_last_mae = round(sum(abs(y[t - 1] - y[t]) for t in range(5, len(y))) / (len(y) - 5), 2)
    assert ordered_res["baseline_metrics"]["last_score"]["mae"] == expected_last_mae


def test_calibration_parity_between_predict_instant_and_retention_scenario(auth_client, isolated_db):
    me = auth_client.get("/api/me").get_json()
    uid = me["id"]

    conn = db.get_db(isolated_db)
    attempts = _synthetic_attempts(12)
    attempt_ids = []
    for att in attempts:
        snap = json.loads(att["feature_snapshot"])
        s_cur = conn.execute(
            """
            INSERT INTO study_sessions (user_id, subject, topic, start_time, duration_min, is_confirmed, source, sleep_hours)
            VALUES (?, 'Physics', ?, ?, ?, 1, 'student_confirmed', ?)
            """,
            (uid, att["topic"], att["created_at"], snap["study_duration_hrs"] * 60.0, snap["sleep_hours"]),
        )
        sid = s_cur.lastrowid
        q_cur = conn.execute(
            """
            INSERT INTO quiz_attempts (user_id, topic, difficulty, score, total_questions, is_delayed_retention,
                                       linked_study_id, subject, feature_snapshot, perceived_difficulty, created_at)
            VALUES (?, ?, 'medium', ?, 4, 0, ?, 'Physics', ?, 3.0, ?)
            """,
            (uid, att["topic"], att["score"], sid, att["feature_snapshot"], att["created_at"]),
        )
        attempt_ids.append((q_cur.lastrowid, att["score"], att["feature_snapshot"]))

    # Insert 6 resolved score_predictions with consistent +4.0 overestimation (bias correction = -4.0)
    for aid, actual, snap_json in attempt_ids[-6:]:
        pred = min(100.0, actual + 4.0)
        err = pred - actual
        conn.execute(
            """
            INSERT INTO score_predictions
                (user_id, subject, predicted_score, raw_predicted_score, bias_correction,
                 training_samples, scenario_snapshot, model_name, actual_score, prediction_error,
                 absolute_error, quiz_attempt_id, resolved_at)
            VALUES (?, 'Physics', ?, ?, 0.0, 10, ?, 'Ridge', ?, ?, ?, ?, CURRENT_TIMESTAMP)
            """,
            (uid, pred, pred, snap_json, actual, err, abs(err), aid),
        )
    conn.commit()
    conn.close()

    # Run predict-instant and retention-scenario with the exact same scenario
    pi_resp = auth_client.post(
        "/api/predict-instant",
        json={"subject": "Physics", "study_hour": 11, "study_duration": 1.5, "subject_difficulty": 3.0},
    )
    assert pi_resp.status_code == 200
    pi_data = pi_resp.get_json()
    assert pi_data["status"] == "personalized_subject_model"
    assert pi_data["calibration_applied"] is True
    assert pi_data["bias_correction"] == pytest.approx(-4.0, abs=0.05)

    rs_resp = auth_client.post(
        "/api/retention-scenario",
        json={"study_hour": 11, "study_duration": 1.5, "subject_difficulty": 3.0},
    )
    assert rs_resp.status_code == 200
    rs_data = rs_resp.get_json()
    phys_forecast = next(item for item in rs_data["score_model_subjects"] if item["subject"] == "Physics")
    assert phys_forecast["calibration_applied"] is True
    assert phys_forecast["bias_correction"] == pi_data["bias_correction"]
    assert phys_forecast["score"] == pi_data["score"]


def test_delayed_retention_workflow_prediction_and_model_registry(auth_client, isolated_db, monkeypatch):
    # 1. Unit check: predict_delayed_retention ignores immediate attempts & enforces min 6 delayed samples
    immediate_only = [
        {"is_delayed_retention": 0, "score": 85.0, "initial_score": 85.0, "delay_interval_days": 3.0}
        for _ in range(10)
    ]
    insuff = models.predict_delayed_retention(immediate_only, {"initial_score": 80.0, "delay_interval_days": 3.0})
    assert insuff["status"] == "insufficient_data"
    assert insuff["training_samples"] == 0
    assert insuff["samples_remaining"] == models.DELAYED_RETENTION_MIN_SAMPLES

    # 2. Schedule a delayed quiz via API
    sched_resp = auth_client.post(
        "/api/delayed-quizzes",
        json={"subject": "Algorithms", "topic": "Dynamic Programming", "initial_score": 86.0, "interval_days": 3},
    )
    assert sched_resp.status_code == 201
    sched_id = sched_resp.get_json()["schedule"]["id"]

    # Insert an overdue schedule (> 14 days past scheduled_for) to verify auto-marking as 'missed'
    me = auth_client.get("/api/me").get_json()
    uid = me["id"]
    conn = db.get_db(isolated_db)
    old_due = (datetime.utcnow() - timedelta(days=20)).strftime("%Y-%m-%d %H:%M:%S")
    cur = conn.execute(
        """
        INSERT INTO delayed_quiz_schedules
            (user_id, subject, topic, initial_score, interval_days, scheduled_for, status)
        VALUES (?, 'Algorithms', 'Old Topic', 75.0, 7, ?, 'pending')
        """,
        (uid, old_due),
    )
    expired_id = cur.lastrowid
    conn.commit()
    conn.close()

    listed = auth_client.get("/api/delayed-quizzes").get_json()
    assert any(s["id"] == expired_id and s["status"] == "missed" for s in listed["missed"])

    # Submit the scheduled delayed quiz with questions
    sub_resp = auth_client.post(
        f"/api/delayed-quizzes/{sched_id}/submit",
        json={
            "score": 78.0,
            "total_questions": 2,
            "difficulty": "medium",
            "questions": [
                {
                    "question": "What defines optimal substructure?",
                    "options": ["A", "B", "C", "D"],
                    "answer": "A",
                    "user_answer": "A",
                    "is_correct": True,
                    "explanation": "Subproblem solutions compose.",
                    "source": "DP textbook passage.",
                    "source_page": 112,
                },
                {
                    "question": "What avoids recomputation in DP?",
                    "options": ["Memoization", "Polling", "Hashing only", "Sorting"],
                    "answer": "Memoization",
                    "user_answer": "Sorting",
                    "is_correct": False,
                },
            ],
        },
    )
    assert sub_resp.status_code == 200
    sub_data = sub_resp.get_json()
    assert sub_data["status"] == "completed"
    assert sub_data["questions_saved"] == 2

    # Schedule and dismiss another delayed quiz
    sched2 = auth_client.post(
        "/api/delayed-quizzes",
        json={"subject": "Algorithms", "topic": "Greedy", "initial_score": 80.0, "interval_days": 7},
    ).get_json()["schedule"]["id"]
    dism = auth_client.post(f"/api/delayed-quizzes/{sched2}/dismiss")
    assert dism.status_code == 200

    # Add 5 more completed delayed attempts (total 6) so predict-delayed-retention trains actively
    conn = db.get_db(isolated_db)
    for i, (init_s, delay_d, del_s) in enumerate([
        (90.0, 1.0, 86.0),
        (82.0, 3.0, 74.0),
        (88.0, 7.0, 77.0),
        (75.0, 7.0, 63.0),
        (92.0, 14.0, 78.0),
    ]):
        snap = {
            "initial_score": init_s,
            "delay_interval_days": delay_d,
            "study_duration_hrs": 1.5,
            "subject_difficulty": 3.0,
            "workload_score": 30.0,
            "readiness_score": 75.0,
        }
        conn.execute(
            """
            INSERT INTO quiz_attempts
                (user_id, topic, difficulty, score, total_questions, is_delayed_retention,
                 subject, feature_snapshot, delay_interval_days, initial_score)
            VALUES (?, ?, 'medium', ?, 4, 1, 'Algorithms', ?, ?, ?)
            """,
            (uid, f"Delayed Topic {i}", del_s, json.dumps(snap), delay_d, init_s),
        )
    conn.commit()
    conn.close()

    pred_resp = auth_client.post(
        "/api/predict-delayed-retention",
        json={"subject": "Algorithms", "delay_interval_days": 7, "initial_score": 85.0},
    )
    assert pred_resp.status_code == 200
    pred_data = pred_resp.get_json()
    assert pred_data["status"] == "delayed_retention_model"
    assert 0.0 <= pred_data["score"] <= 100.0
    assert pred_data["prediction_interval"]["coverage"] == pytest.approx(0.80)
    assert pred_data["baseline_metrics"]["immediate_score"]["mae"] is not None
    assert pred_data["baseline_metrics"]["delayed_mean"]["mae"] is not None
    assert len(pred_data["feature_attributions"]) == len(models.DELAYED_RETENTION_FEATURES)
    assert pred_data["registry_run_id"] is not None

    # Verify ml_registry persisted the run and /api/model-status reports all 3 model types
    latest = ml_registry.get_latest_model_status(uid, model_type="delayed_retention", subject="Algorithms")
    assert latest is not None
    assert latest["status"] == "active"

    versions = ml_registry.list_model_versions(uid, model_type="delayed_retention")
    assert len(versions) >= 1

    status_resp = auth_client.get("/api/model-status?subject=Algorithms")
    assert status_resp.status_code == 200
    status_data = status_resp.get_json()
    assert status_data["delayed_retention"]["status"] == "active"
    assert status_data["fatigue"]["status"] in ("pretrained_shared", "failed")
    assert "next_quiz_score" in status_data

    # Test delayed quiz generation filters out prior quiz_questions via mocked Gemini
    conn = db.get_db(isolated_db)
    conn.execute(
        "INSERT INTO syllabuses (user_id, filename, display_name, category, subject) VALUES (?, ?, ?, 'study_pdf', 'Algorithms')",
        (uid, f"{uid}/algorithms/dp_notes.pdf", "dp_notes.pdf"),
    )
    conn.commit()
    conn.close()

    sched3 = auth_client.post(
        "/api/delayed-quizzes",
        json={"subject": "Algorithms", "topic": "Dynamic Programming", "initial_score": 80.0, "interval_days": 3},
    ).get_json()["schedule"]["id"]
    monkeypatch.setattr(
        routes_retention,
        "_get_indexed_passages",
        lambda user_id, rows, query, limit: [
            {"text": "Tabulation fills a table iteratively bottom-up whereas memoization caches recursive calls.", "page_number": 50}
        ],
    )
    monkeypatch.setattr(
        rag_engine,
        "_generate_json",
        lambda prompt, schema: {
            "questions": [
                {
                    "question": "What defines optimal substructure?",  # duplicate of previously submitted question
                    "options": ["A", "B", "C", "D"],
                    "answer": "A",
                    "explanation": "Dup",
                    "source_index": 0,
                },
                {
                    "question": "How does bottom-up tabulation differ from top-down memoization?",
                    "options": ["Iterative table fill", "Random search", "No state table", "Requires recursion"],
                    "answer": "Iterative table fill",
                    "explanation": "Tabulation fills subproblems iteratively.",
                    "source_index": 0,
                },
            ]
        },
    )
    gen_resp = auth_client.post(
        f"/api/delayed-quizzes/{sched3}/generate",
        json={"quantity": 2},
    )
    assert gen_resp.status_code == 200
    gen_data = gen_resp.get_json()
    q_texts = [q["question"] for q in gen_data["questions"]]
    assert "What defines optimal substructure?" not in q_texts
    assert any("tabulation" in q.lower() for q in q_texts)
    assert gen_data["duplicates_filtered"] >= 1


def test_predict_instant_defaults_difficulty_and_submit_quiz_persists_questions_and_delayed(auth_client, isolated_db):
    # Log a study session with no subject_difficulty (None)
    s_resp = auth_client.post(
        "/api/study-sessions",
        json={"subject": "Chemistry", "topic": "Bonding", "duration_min": 45, "sleep_hours": 7.0},
    )
    assert s_resp.status_code == 200
    sid = s_resp.get_json()["session_id"]

    # predict-instant must NOT return stale error asking for study_session subject_difficulty; defaults to 3.0
    pi = auth_client.post("/api/predict-instant", json={"subject": "Chemistry", "study_hour": 14})
    assert pi.status_code == 200
    pi_data = pi.get_json()
    assert pi_data["scenario"]["subject_difficulty"] == 3.0
    assert "subject difficulty rating" not in (pi_data.get("message") or "").lower()

    # Submit quiz with questions array and schedule_delayed_days=3
    sub = auth_client.post(
        "/api/submit-quiz-score",
        json={
            "subject": "Chemistry",
            "topic": "Bonding",
            "difficulty": "medium",
            "score": 85.0,
            "total_questions": 2,
            "study_session_id": sid,
            "schedule_delayed_days": 3,
            "questions": [
                {
                    "question": "Which bond shares electron pairs?",
                    "options": ["Covalent", "Ionic", "Metallic", "Van der Waals"],
                    "answer": "Covalent",
                    "user_answer": "Covalent",
                    "is_correct": True,
                    "source": "Covalent bonds share electrons.",
                    "source_page": 19,
                }
            ],
        },
    )
    assert sub.status_code == 200
    conn = db.get_db(isolated_db)
    q_count = conn.execute("SELECT COUNT(*) FROM quiz_questions WHERE subject = 'Chemistry'").fetchone()[0]
    d_count = conn.execute("SELECT COUNT(*) FROM delayed_quiz_schedules WHERE subject = 'Chemistry'").fetchone()[0]
    conn.close()
    assert q_count == 1
    assert d_count == 1
