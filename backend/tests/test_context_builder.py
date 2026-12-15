"""Point-in-time and train/serve-parity checks for the canonical score context."""

from __future__ import annotations

import json

import db
from context_builder import build_score_context, local_hour
from models import SCORE_FEATURES

AS_OF = "2026-03-10 12:00:00"


def _user(conn, student_id="ctx_student", tz="UTC"):
    cur = conn.execute("INSERT INTO users (student_id, password_hash, timezone) VALUES (?, 'x', ?)", (student_id, tz))
    return cur.lastrowid


def _quiz(conn, uid, score, created_at, delayed=0, difficulty=None, subject="Physics"):
    conn.execute(
        "INSERT INTO quiz_attempts (user_id, topic, difficulty, score, total_questions, subject, "
        "is_delayed_retention, perceived_difficulty, created_at) VALUES (?, 't', 'medium', ?, 5, ?, ?, ?, ?)",
        (uid, score, subject, delayed, difficulty, created_at))


def _seed_past(conn, uid):
    _quiz(conn, uid, 60, "2026-03-01 09:00:00", difficulty=2)
    _quiz(conn, uid, 80, "2026-03-05 09:00:00", difficulty=4)
    _quiz(conn, uid, 10, "2026-03-06 09:00:00", delayed=1)  # delayed quiz: not an immediate prior
    _quiz(conn, uid, 99, "2026-03-07 09:00:00", subject="Chemistry")  # other subject
    conn.execute("INSERT INTO health_records (user_id, record_date, sleep_duration_min, source) "
                 "VALUES (?, '2026-03-09', 420, 'mock')", (uid,))
    conn.execute("INSERT INTO commute_records (user_id, trip_date, direction, expected_duration_min, "
                 "actual_duration_min, deviation_min, created_at) "
                 "VALUES (?, '2026-03-09', 'home_to_college', 30, 40, 10, '2026-03-09 08:00:00')", (uid,))


def _seed_future(conn, uid):
    _quiz(conn, uid, 0, "2026-03-10 12:00:01")  # one second later
    _quiz(conn, uid, 5, "2026-03-11 09:00:00")
    conn.execute("INSERT INTO health_records (user_id, record_date, sleep_duration_min, source) "
                 "VALUES (?, '2026-03-11', 120, 'mock')", (uid,))
    conn.execute("INSERT INTO commute_records (user_id, trip_date, direction, expected_duration_min, "
                 "actual_duration_min, deviation_min, created_at) "
                 "VALUES (?, '2026-03-11', 'home_to_college', 30, 90, 60, '2026-03-11 08:00:00')", (uid,))


def test_uses_only_immediate_same_subject_history_before_as_of(isolated_db):
    conn = db.get_db()
    uid = _user(conn)
    _seed_past(conn, uid)
    ctx = build_score_context(conn, uid, "physics", as_of=AS_OF)
    conn.close()

    assert ctx["prior_subject_score"] == 70.0  # mean of 60 and 80 only
    assert ctx["prior_perceived_difficulty"] == 3.0
    assert ctx["commute_deviation"] == 10.0
    meta = ctx["context_meta"]
    assert meta["prior_attempts_used"] == 2
    assert meta["fatigue_record_date"] == "2026-03-09" and meta["fatigue_sources"] == ["mock"]
    assert meta["as_of_utc"] == AS_OF and "study_duration_hrs" in meta["missing"]
    assert tuple(k for k in ctx if k != "context_meta") == SCORE_FEATURES


def test_rows_after_as_of_do_not_change_the_context(isolated_db):
    conn = db.get_db()
    uid = _user(conn)
    _seed_past(conn, uid)
    before = build_score_context(conn, uid, "Physics", as_of=AS_OF)
    _seed_future(conn, uid)
    after = build_score_context(conn, uid, "Physics", as_of=AS_OF)
    conn.close()
    assert before == after


def test_study_hour_uses_profile_timezone():
    assert local_hour("2026-01-01 20:00:00", "Asia/Kolkata") == 1  # 01:30 next day
    assert local_hour("2026-01-01T20:00:00Z", "UTC") == 20
    assert local_hour("2026-01-01 20:00:00", "Not/AZone") == 20
    assert local_hour(None, "UTC") is None


def test_submitted_quiz_snapshot_excludes_itself_and_delayed_attempts(auth_client, isolated_db):
    session = {"subject": "Physics", "topic": "Optics", "duration_min": 90}
    for score in (40, 60):
        resp = auth_client.post("/api/submit-quiz-score", json={
            "score": score, "total_questions": 5, "subject": "Physics", "difficulty": "hard",
            "study_session": session})
        assert resp.status_code == 200, resp.get_json()

    conn = db.get_db()
    uid = conn.execute("SELECT id FROM users WHERE student_id = 'test_student'").fetchone()[0]
    _quiz(conn, uid, 0, "2000-01-01 00:00:00", delayed=1)  # old delayed attempt must not leak in
    conn.commit()
    conn.close()
    resp = auth_client.post("/api/submit-quiz-score", json={
        "score": 90, "total_questions": 5, "subject": "Physics", "difficulty": "hard", "study_session": session})
    assert resp.status_code == 200, resp.get_json()

    conn = db.get_db()
    rows = conn.execute("SELECT score, feature_snapshot FROM quiz_attempts WHERE user_id = ? "
                        "AND is_delayed_retention = 0 ORDER BY id", (uid,)).fetchall()
    conn.close()
    snaps = [json.loads(r["feature_snapshot"]) for r in rows]
    assert [s["prior_subject_score"] for s in snaps] == [None, 40.0, 50.0]
    for snap in snaps:
        assert snap["context_meta"]["schema_version"] == "context_v1"
        assert snap["subject_difficulty"] == 5.0 and snap["study_duration_hrs"] == 1.5


def test_stale_health_and_commute_records_count_as_missing(isolated_db):
    conn = db.get_db()
    uid = _user(conn)
    conn.execute("INSERT INTO health_records (user_id, record_date, sleep_duration_min) VALUES (?, '2026-03-01', 420)", (uid,))
    conn.execute("INSERT INTO study_sessions (user_id, subject, start_time, duration_min, sleep_hours) "
                 "VALUES (?, 'Physics', '2026-03-02 10:00:00', 60, 7)", (uid,))
    conn.execute("INSERT INTO commute_records (user_id, trip_date, direction, expected_duration_min, "
                 "actual_duration_min, deviation_min, created_at) "
                 "VALUES (?, '2026-02-01', 'home_to_college', 30, 40, 10, '2026-02-01 08:00:00')", (uid,))
    ctx = build_score_context(conn, uid, "Physics", as_of=AS_OF)
    conn.close()
    assert ctx["readiness_score"] is None and ctx["context_meta"]["fatigue_record_date"] is None
    assert ctx["commute_deviation"] is None
