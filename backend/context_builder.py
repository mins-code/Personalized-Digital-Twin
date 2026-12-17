"""Canonical point-in-time context for the score models (HANDOFF §4).

Quiz submission (training rows), the what-if forecast (serving) and delayed
quizzes all build their feature snapshot here, so training and serving use the
same definitions. Every source is filtered to records that existed at `as_of`,
so a snapshot never sees data from after the moment it describes.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from models import FATIGUE_FEATURES, SCORE_FEATURES, calculate_workload_metrics, predict_wearable_fatigue

CONTEXT_SCHEMA_VERSION = "context_v1"
QUIZ_DIFFICULTY_LEVELS = {"easy": 1.0, "medium": 3.0, "hard": 5.0}
# Older records are treated as missing, not as the current state.
HEALTH_MAX_AGE_DAYS = 3
COMMUTE_MAX_AGE_DAYS = 14


def utc_now() -> str:
    """Current UTC time in SQLite CURRENT_TIMESTAMP format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def quiz_difficulty_level(value: Any) -> float:
    """Map the chosen quiz difficulty onto the score model's 1–5 feature."""
    return QUIZ_DIFFICULTY_LEVELS.get(str(value or "").strip().lower(), 3.0)


def local_hour(utc_timestamp: Any, tz_name: Optional[str]) -> Optional[int]:
    """Hour of day in the student's profile timezone for a stored UTC timestamp."""
    if not utc_timestamp:
        return None
    try:
        dt = datetime.fromisoformat(str(utc_timestamp).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    try:
        tz = ZoneInfo(tz_name or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        tz = timezone.utc
    return dt.astimezone(tz).hour


def load_academic_events(conn, user_id):
    """Return only confirmed events from active imported schedules and manual entries."""
    rows = conn.execute('''
        SELECT e.*, s.effective_from AS valid_from, s.effective_to AS valid_to,
               s.category AS schedule_category, s.is_active AS schedule_active
        FROM academic_events e
        LEFT JOIN academic_schedules s ON s.id = e.schedule_id
        WHERE e.user_id = ? AND e.is_confirmed = 1
          AND (e.schedule_id IS NULL OR s.is_active = 1)
        ORDER BY e.event_date, e.day_of_week, e.start_time, e.id
    ''', (user_id,)).fetchall()
    return [dict(row) for row in rows]


def load_pending_tasks(conn, user_id: int, as_of: Optional[str] = None) -> List[Dict[str, Any]]:
    """Return open student-supplied pending tasks as known at ``as_of`` (UTC).

    Gracefully returns an empty list on legacy databases that do not yet have
    the ``pending_tasks`` table. When ``as_of`` is given, excludes tasks created
    after ``as_of`` and treats tasks completed strictly after ``as_of`` as open
    at that point in time so historical snapshots have no future leakage.
    """
    try:
        if as_of is None:
            rows = conn.execute(
                """
                SELECT id, title, subject, due_date, estimated_effort_hours,
                       status, completed_at, created_at
                FROM pending_tasks
                WHERE user_id = ? AND lower(COALESCE(status, 'pending')) != 'completed'
                ORDER BY COALESCE(due_date, '9999-12-31') ASC, id ASC
                """,
                (user_id,),
            ).fetchall()
            return [dict(row) for row in rows]

        rows = conn.execute(
            """
            SELECT id, title, subject, due_date, estimated_effort_hours,
                   status, completed_at, created_at
            FROM pending_tasks
            WHERE user_id = ?
              AND datetime(created_at) <= datetime(?)
              AND (
                  lower(COALESCE(status, 'pending')) != 'completed'
                  OR (completed_at IS NOT NULL AND datetime(completed_at) > datetime(?))
              )
            ORDER BY COALESCE(due_date, '9999-12-31') ASC, id ASC
            """,
            (user_id, as_of, as_of),
        ).fetchall()
        out = []
        for row in rows:
            item = dict(row)
            item["status"] = "pending"
            out.append(item)
        return out
    except sqlite3.OperationalError:
        return []


def get_fatigue_estimate(conn, user_id, as_of: Optional[str] = None):
    """Fatigue from the latest health record in the HEALTH_MAX_AGE_DAYS before `as_of`; manual sleep fills duration only."""
    as_of = as_of or utc_now()
    columns = ", ".join(FATIGUE_FEATURES)
    row = conn.execute(
        f"SELECT record_date, source, {columns} FROM health_records "
        "WHERE user_id = ? AND record_date <= date(?) AND record_date >= date(?, ?) "
        "ORDER BY record_date DESC, id DESC LIMIT 1",
        (user_id, as_of, as_of, f"-{HEALTH_MAX_AGE_DAYS} days"),
    ).fetchone()
    features = {name: (row[name] if row else None) for name in FATIGUE_FEATURES}
    sources = {name: (row["source"] or "wearable") for name, value in features.items() if value is not None}
    record_date = row["record_date"] if row else None
    if features["sleep_duration_min"] is None:
        manual_sleep = conn.execute(
            "SELECT sleep_hours, date(start_time) AS record_date FROM study_sessions "
            "WHERE user_id = ? AND sleep_hours IS NOT NULL AND datetime(start_time) <= datetime(?) "
            "AND date(start_time) >= date(?, ?) ORDER BY start_time DESC, id DESC LIMIT 1",
            (user_id, as_of, as_of, f"-{HEALTH_MAX_AGE_DAYS} days"),
        ).fetchone()
        if manual_sleep:
            features["sleep_duration_min"] = float(manual_sleep["sleep_hours"]) * 60.0
            sources["sleep_duration_min"] = "manual sleep duration"
            record_date = manual_sleep["record_date"]
    return predict_wearable_fatigue(features, sources, record_date)


def readiness_from_fatigue(fatigue: Dict[str, Any]) -> Optional[float]:
    code = fatigue.get("fatigue_code")
    return 100.0 * (4 - code) / 4.0 if code is not None else None


def build_score_context(conn, user_id: int, subject: str, *, as_of: Optional[str] = None,
                        study_session: Optional[Dict[str, Any]] = None,
                        quiz_difficulty: Optional[str] = None,
                        tz_name: Optional[str] = None) -> Dict[str, Any]:
    """Score-model features for `subject` as known at `as_of` (UTC, default now).

    Prior-score features use only immediate (non-delayed) attempts stored by
    `as_of`; callers build the snapshot before inserting the attempt, so it is
    never in its own history. Returns the SCORE_FEATURES values plus a `context_meta` entry with
    the snapshot time, schema version, source dates and missing features.
    """
    as_of = as_of or utc_now()
    fatigue = get_fatigue_estimate(conn, user_id, as_of)
    pending_tasks = load_pending_tasks(conn, user_id, as_of=as_of)
    workload = calculate_workload_metrics(
        load_academic_events(conn, user_id),
        reference_date=as_of[:10],
        pending_tasks=pending_tasks,
    )
    commute = conn.execute(
        "SELECT deviation_min, trip_date FROM commute_records "
        "WHERE user_id = ? AND datetime(created_at) <= datetime(?) AND COALESCE(is_confirmed, 1) = 1 "
        "AND trip_date >= date(?, ?) ORDER BY created_at DESC, id DESC LIMIT 1",
        (user_id, as_of, as_of, f"-{COMMUTE_MAX_AGE_DAYS} days"),
    ).fetchone()
    prior = conn.execute(
        "SELECT AVG(score) AS score, AVG(perceived_difficulty) AS difficulty, COUNT(*) AS n FROM quiz_attempts "
        "WHERE user_id = ? AND lower(subject) = lower(?) AND COALESCE(is_delayed_retention, 0) = 0 "
        "AND datetime(created_at) <= datetime(?)",
        (user_id, subject, as_of),
    ).fetchone()

    session = dict(study_session) if study_session else {}
    if quiz_difficulty is not None:
        difficulty = quiz_difficulty_level(quiz_difficulty)
    elif session.get("subject_difficulty") not in (None, ""):
        difficulty = float(session["subject_difficulty"])
    else:
        difficulty = 3.0

    features = {
        "study_duration_hrs": (float(session["duration_min"]) / 60.0
                               if session.get("duration_min") is not None else None),
        "study_hour": local_hour(session.get("start_time") or as_of, tz_name),
        "subject_difficulty": difficulty,
        "sleep_hours": session.get("sleep_hours"),
        "readiness_score": readiness_from_fatigue(fatigue),
        "workload_score": workload["workload_score"],
        "commute_deviation": float(commute["deviation_min"]) if commute else None,
        "prior_subject_score": float(prior["score"]) if prior["score"] is not None else None,
        "prior_perceived_difficulty": float(prior["difficulty"]) if prior["difficulty"] is not None else None,
    }
    assert tuple(features) == SCORE_FEATURES
    features["context_meta"] = {
        "schema_version": CONTEXT_SCHEMA_VERSION,
        "as_of_utc": as_of,
        "timezone": tz_name or "UTC",
        "prior_attempts_used": int(prior["n"] or 0),
        "fatigue_record_date": fatigue.get("record_date"),
        "fatigue_sources": fatigue.get("feature_sources", []),
        "commute_trip_date": commute["trip_date"] if commute else None,
        "pending_task_count": workload["confirmed_pending_task_count"],
        "estimated_pending_effort_hours": workload["estimated_pending_effort_hours"],
        "missing": [name for name in SCORE_FEATURES if features[name] is None],
    }
    return features
