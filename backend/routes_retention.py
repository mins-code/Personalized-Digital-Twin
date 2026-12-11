"""Flask blueprint for delayed retention quizzes, delayed forecasting, and ML model status."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from flask import Blueprint, current_app, jsonify, request, session

from db import get_db
from ml_registry import (
    get_latest_model_status,
    list_model_versions,
    record_model_run,
    status_label_for,
)
from models import (
    DELAYED_FEATURE_SCHEMA_VERSION,
    DELAYED_MODEL_VERSION,
    DELAYED_RETENTION_MIN_SAMPLES,
    FATIGUE_FEATURES,
    FATIGUE_MODEL_PATH,
    SCORE_CALIBRATION_MIN_SAMPLES,
    SCORE_FEATURE_SCHEMA_VERSION,
    SCORE_MIN_SAMPLES,
    SCORE_MODEL_VERSION,
    _load_fatigue_model,
    calculate_workload_metrics,
    predict_delayed_retention,
    predict_wearable_fatigue,
)
import rag_engine

retention_bp = Blueprint("retention", __name__)

ALLOWED_INTERVAL_DAYS = (1, 3, 7, 14)
OVERDUE_MISSED_DAYS = 14
OVERDUE_FLAG_DAYS = 2


# --------------------------------------------------------------------------- #
# Local Helpers (no circular import of app.py)
# --------------------------------------------------------------------------- #

def get_current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    conn = get_db()
    try:
        return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    finally:
        conn.close()


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _parse_datetime(value: Any) -> Optional[datetime]:
    if not value:
        return None
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).replace(tzinfo=None) if value.tzinfo else value
    raw = str(value).strip()
    if not raw:
        return None
    cleaned = raw.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(cleaned)
        return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(raw[:len(fmt) + 2], fmt)
        except ValueError:
            continue
    return None


def _quiz_difficulty_level(value: Any) -> float:
    return {"easy": 1.0, "medium": 3.0, "hard": 5.0}.get(str(value or "").strip().lower(), 3.0)


def _load_active_academic_events(conn, user_id: int) -> List[Dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT e.*, s.effective_from AS valid_from, s.effective_to AS valid_to,
               s.category AS schedule_category, s.is_active AS schedule_active
        FROM academic_events e
        LEFT JOIN academic_schedules s ON s.id = e.schedule_id
        WHERE e.user_id = ? AND e.is_confirmed = 1
          AND (e.schedule_id IS NULL OR s.is_active = 1)
        ORDER BY e.event_date, e.day_of_week, e.start_time, e.id
        """,
        (user_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def _get_fatigue_estimate(conn, user_id: int) -> Dict[str, Any]:
    columns = ", ".join(FATIGUE_FEATURES)
    row = conn.execute(
        f"SELECT record_date, {columns} FROM health_records WHERE user_id = ? ORDER BY record_date DESC, id DESC LIMIT 1",
        (user_id,),
    ).fetchone()
    features = {name: (row[name] if row else None) for name in FATIGUE_FEATURES}
    sources = {name: "wearable" for name, value in features.items() if value is not None}
    record_date = row["record_date"] if row else None
    if features["sleep_duration_min"] is None:
        manual_sleep = conn.execute(
            "SELECT sleep_hours, date(start_time) AS record_date FROM study_sessions "
            "WHERE user_id = ? AND sleep_hours IS NOT NULL ORDER BY start_time DESC, id DESC LIMIT 1",
            (user_id,),
        ).fetchone()
        if manual_sleep:
            features["sleep_duration_min"] = float(manual_sleep["sleep_hours"]) * 60.0
            sources["sleep_duration_min"] = "manual sleep duration"
            record_date = manual_sleep["record_date"]
    return predict_wearable_fatigue(features, sources, record_date)


def _syllabus_path(stored_path: str) -> str:
    normalized = str(stored_path or "").replace("\\", "/")
    upload_folder = current_app.config.get("UPLOAD_FOLDER") or os.path.join(os.path.dirname(__file__), "uploads")
    root = os.path.abspath(upload_folder)
    path = os.path.abspath(os.path.join(root, *normalized.split("/")))
    if os.path.commonpath([path, root]) != root:
        raise ValueError("Invalid stored document path")
    return path


def _get_indexed_passages(user_id: int, rows, query: str, limit: int) -> List[Dict[str, Any]]:
    filenames = [row["filename"] for row in rows]
    for row in rows:
        if rag_engine.indexed_chunk_count(user_id, row["filename"]) == 0:
            chunks = rag_engine.extract_pdf_chunks(_syllabus_path(row["filename"]))
            if chunks:
                rag_engine.index_document(
                    user_id,
                    row["filename"],
                    row["subject"] or "Subject pending",
                    chunks,
                )
    return rag_engine.retrieve_indexed_chunks(user_id, filenames, query, limit=limit)


def _normalize_question_text(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9\s]", " ", str(text or "").lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def _tokenize_question(text: str) -> Set[str]:
    norm = _normalize_question_text(text)
    return {tok for tok in norm.split() if len(tok) > 2}


def _is_duplicate_question(
    candidate: str,
    prior_normalized: Set[str],
    prior_tokens: Sequence[Set[str]],
) -> bool:
    norm = _normalize_question_text(candidate)
    if not norm:
        return True
    if norm in prior_normalized:
        return True
    cand_tokens = _tokenize_question(candidate)
    if len(cand_tokens) >= 4:
        for existing in prior_tokens:
            if len(existing) < 4:
                continue
            union = cand_tokens | existing
            if union and (len(cand_tokens & existing) / len(union)) >= 0.78:
                return True
    return False


def _serialize_schedule(row, now: datetime, completed_score: Optional[float] = None) -> Dict[str, Any]:
    data = dict(row)
    raw_files = data.get("source_files_json")
    try:
        source_files = json.loads(raw_files) if raw_files else []
        if not isinstance(source_files, list):
            source_files = []
    except (TypeError, ValueError):
        source_files = []

    scheduled_dt = _parse_datetime(data.get("scheduled_for"))
    status = str(data.get("status") or "pending")
    is_due = False
    is_overdue = status == "missed"
    days_until_due = None

    if scheduled_dt is not None:
        delta_days = (scheduled_dt - now).total_seconds() / 86400.0
        days_until_due = round(delta_days, 2)
        if status == "pending":
            is_due = scheduled_dt <= now
            is_overdue = (now - scheduled_dt) > timedelta(days=OVERDUE_FLAG_DAYS)

    display_status = "due" if (status == "pending" and is_due) else status
    return {
        "id": data["id"],
        "user_id": data["user_id"],
        "subject": data["subject"],
        "topic": data["topic"],
        "source_quiz_attempt_id": data.get("source_quiz_attempt_id"),
        "source_study_session_id": data.get("source_study_session_id"),
        "source_files": source_files,
        "initial_score": data.get("initial_score"),
        "interval_days": data.get("interval_days"),
        "scheduled_for": data.get("scheduled_for"),
        "status": status,
        "display_status": display_status,
        "is_due": is_due,
        "is_overdue": is_overdue,
        "days_until_due": days_until_due,
        "completed_attempt_id": data.get("completed_attempt_id"),
        "completed_score": completed_score,
        "created_at": data.get("created_at"),
        "completed_at": data.get("completed_at"),
    }


# --------------------------------------------------------------------------- #
# Delayed Retention Quiz Endpoints
# --------------------------------------------------------------------------- #

@retention_bp.route("/api/delayed-quizzes", methods=["GET"])
def list_delayed_quizzes():
    user = get_current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401

    now = _utc_now_naive()
    conn = get_db()
    try:
        # Auto-mark pending schedules > 14 days past scheduled_for as 'missed'.
        pending_rows = conn.execute(
            "SELECT id, scheduled_for FROM delayed_quiz_schedules WHERE user_id = ? AND status = 'pending'",
            (user["id"],),
        ).fetchall()
        expired_ids = []
        for row in pending_rows:
            sched_dt = _parse_datetime(row["scheduled_for"])
            if sched_dt is not None and (now - sched_dt) > timedelta(days=OVERDUE_MISSED_DAYS):
                expired_ids.append(row["id"])
        if expired_ids:
            placeholders = ",".join("?" for _ in expired_ids)
            conn.execute(
                f"UPDATE delayed_quiz_schedules SET status = 'missed' WHERE user_id = ? AND id IN ({placeholders})",
                (user["id"], *expired_ids),
            )
            conn.commit()

        rows = conn.execute(
            """
            SELECT d.*, qa.score AS completed_score
            FROM delayed_quiz_schedules d
            LEFT JOIN quiz_attempts qa ON qa.id = d.completed_attempt_id AND qa.user_id = d.user_id
            WHERE d.user_id = ?
            ORDER BY d.scheduled_for ASC, d.id DESC
            """,
            (user["id"],),
        ).fetchall()
    finally:
        conn.close()

    schedules = [_serialize_schedule(row, now, row["completed_score"]) for row in rows]
    due = [s for s in schedules if s["status"] == "pending" and s["is_due"]]
    pending = [s for s in schedules if s["status"] == "pending" and not s["is_due"]]
    completed = [s for s in schedules if s["status"] == "completed"]
    missed = [s for s in schedules if s["status"] in ("missed", "dismissed")]

    return jsonify({
        "schedules": schedules,
        "due": due,
        "pending": pending,
        "completed": completed,
        "missed": missed,
        "counts": {
            "due": len(due),
            "pending": len(pending),
            "completed": len(completed),
            "missed": len(missed),
            "total": len(schedules),
        },
    })


@retention_bp.route("/api/delayed-quizzes", methods=["POST"])
def create_delayed_quiz():
    user = get_current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401

    data = request.get_json(silent=True) or {}
    raw_interval = data.get("interval_days", 3)
    try:
        interval_days = int(raw_interval)
        if interval_days not in ALLOWED_INTERVAL_DAYS:
            raise ValueError()
    except (TypeError, ValueError):
        return jsonify({"error": f"interval_days must be one of {list(ALLOWED_INTERVAL_DAYS)}."}), 400

    subject = str(data.get("subject") or "").strip()[:100]
    topic = str(data.get("topic") or "").strip()[:200]
    source_quiz_attempt_id = data.get("source_quiz_attempt_id")
    source_study_session_id = data.get("source_study_session_id")
    initial_score = data.get("initial_score")
    source_files = data.get("source_files")

    if source_files is not None and not isinstance(source_files, list):
        return jsonify({"error": "source_files must be a list of filenames."}), 400

    conn = get_db()
    try:
        if source_quiz_attempt_id not in (None, ""):
            try:
                source_quiz_attempt_id = int(source_quiz_attempt_id)
            except (TypeError, ValueError):
                return jsonify({"error": "source_quiz_attempt_id must be an integer."}), 400
            attempt = conn.execute(
                "SELECT id, subject, topic, score, linked_study_id FROM quiz_attempts WHERE id = ? AND user_id = ?",
                (source_quiz_attempt_id, user["id"]),
            ).fetchone()
            if not attempt:
                return jsonify({"error": "Source quiz attempt not found for this account."}), 404
            if not subject:
                subject = str(attempt["subject"] or "").strip()[:100]
            if not topic:
                topic = str(attempt["topic"] or "").strip()[:200]
            if initial_score in (None, ""):
                initial_score = float(attempt["score"])
            if source_study_session_id in (None, "") and attempt["linked_study_id"] is not None:
                source_study_session_id = int(attempt["linked_study_id"])
        else:
            source_quiz_attempt_id = None

        if source_study_session_id not in (None, ""):
            try:
                source_study_session_id = int(source_study_session_id)
            except (TypeError, ValueError):
                return jsonify({"error": "source_study_session_id must be an integer."}), 400
            study_row = conn.execute(
                "SELECT id FROM study_sessions WHERE id = ? AND user_id = ?",
                (source_study_session_id, user["id"]),
            ).fetchone()
            if not study_row:
                return jsonify({"error": "Source study session not found for this account."}), 404
        else:
            source_study_session_id = None

        if not subject or not topic:
            return jsonify({"error": "Subject and topic are required to schedule a delayed retention quiz."}), 400

        if initial_score not in (None, ""):
            try:
                initial_score = float(initial_score)
                if not 0.0 <= initial_score <= 100.0:
                    raise ValueError()
            except (TypeError, ValueError):
                return jsonify({"error": "initial_score must be between 0 and 100."}), 400
        else:
            initial_score = None

        now = _utc_now_naive()
        raw_scheduled_for = data.get("scheduled_for")
        if raw_scheduled_for:
            sched_dt = _parse_datetime(raw_scheduled_for)
            if sched_dt is None:
                return jsonify({"error": "scheduled_for must be a valid ISO date or datetime."}), 400
            scheduled_for = sched_dt.replace(microsecond=0).isoformat()
        else:
            scheduled_for = (now + timedelta(days=interval_days)).replace(microsecond=0).isoformat()

        clean_files = [str(f).strip() for f in (source_files or []) if str(f).strip()]
        cur = conn.execute(
            """
            INSERT INTO delayed_quiz_schedules (
                user_id, subject, topic, source_quiz_attempt_id, source_study_session_id,
                source_files_json, initial_score, interval_days, scheduled_for, status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')
            """,
            (
                user["id"],
                subject,
                topic,
                source_quiz_attempt_id,
                source_study_session_id,
                json.dumps(clean_files),
                initial_score,
                interval_days,
                scheduled_for,
            ),
        )
        schedule_id = cur.lastrowid
        conn.commit()
        row = conn.execute(
            "SELECT * FROM delayed_quiz_schedules WHERE id = ? AND user_id = ?",
            (schedule_id, user["id"]),
        ).fetchone()
    finally:
        conn.close()

    schedule = _serialize_schedule(row, now)
    return jsonify({
        "success": True,
        "id": schedule_id,
        "schedule": schedule,
        "message": f"Scheduled a {interval_days}-day delayed retention quiz for {subject} · {topic}.",
    }), 201


@retention_bp.route("/api/delayed-quizzes/<int:schedule_id>/dismiss", methods=["POST"])
def dismiss_delayed_quiz(schedule_id: int):
    user = get_current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401

    data = request.get_json(silent=True) or {}
    new_status = str(data.get("status") or "dismissed").strip().lower()
    if new_status not in ("dismissed", "missed"):
        return jsonify({"error": "status must be 'dismissed' or 'missed'."}), 400

    conn = get_db()
    try:
        row = conn.execute(
            "SELECT id, status FROM delayed_quiz_schedules WHERE id = ? AND user_id = ?",
            (schedule_id, user["id"]),
        ).fetchone()
        if not row:
            return jsonify({"error": "Delayed quiz schedule not found."}), 404
        if row["status"] == "completed":
            return jsonify({"error": "Cannot dismiss a delayed quiz that has already been completed."}), 409
        conn.execute(
            "UPDATE delayed_quiz_schedules SET status = ? WHERE id = ? AND user_id = ?",
            (new_status, schedule_id, user["id"]),
        )
        conn.commit()
    finally:
        conn.close()

    return jsonify({
        "success": True,
        "id": schedule_id,
        "status": new_status,
        "message": f"Delayed retention quiz marked as {new_status}.",
    })


@retention_bp.route("/api/delayed-quizzes/<int:schedule_id>/generate", methods=["POST"])
def generate_delayed_quiz(schedule_id: int):
    user = get_current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401

    data = request.get_json(silent=True) or {}
    try:
        quantity = max(1, min(20, int(data.get("quantity", 5))))
    except (TypeError, ValueError):
        return jsonify({"error": "Question count must be between 1 and 20."}), 400
    difficulty = str(data.get("difficulty") or "medium").strip().lower()
    if difficulty not in ("easy", "medium", "hard"):
        return jsonify({"error": "Difficulty must be easy, medium, or hard."}), 400

    conn = get_db()
    try:
        schedule = conn.execute(
            "SELECT * FROM delayed_quiz_schedules WHERE id = ? AND user_id = ?",
            (schedule_id, user["id"]),
        ).fetchone()
        if not schedule:
            return jsonify({"error": "Delayed quiz schedule not found."}), 404

        requested_files = data.get("selected_files")
        if requested_files is None:
            try:
                requested_files = json.loads(schedule["source_files_json"] or "[]")
            except (TypeError, ValueError):
                requested_files = []

        if requested_files:
            placeholders = ",".join("?" for _ in requested_files)
            owned_files = conn.execute(
                f"SELECT filename, subject FROM syllabuses WHERE user_id = ? AND category = 'study_pdf' AND filename IN ({placeholders})",
                (user["id"], *requested_files),
            ).fetchall()
            if len(owned_files) != len(set(requested_files)):
                return jsonify({"error": "One or more selected source documents are unavailable."}), 400
        else:
            owned_files = conn.execute(
                "SELECT filename, subject FROM syllabuses WHERE user_id = ? AND category = 'study_pdf' AND lower(subject) = lower(?) ORDER BY id DESC",
                (user["id"], schedule["subject"]),
            ).fetchall()

        if not owned_files:
            return jsonify({
                "error": f"No uploaded study PDFs were found for {schedule['subject']}. Upload material before generating a delayed quiz."
            }), 400

        # Gather prior quiz questions for this user + subject + topic so we avoid repeats.
        prior_rows = conn.execute(
            """
            SELECT question_text FROM quiz_questions
            WHERE user_id = ? AND lower(COALESCE(subject, '')) = lower(?)
              AND lower(COALESCE(topic, '')) = lower(?)
            ORDER BY id DESC LIMIT 30
            """,
            (user["id"], schedule["subject"], schedule["topic"]),
        ).fetchall()
        prior_texts = [str(r["question_text"]).strip() for r in prior_rows if str(r["question_text"] or "").strip()]
    finally:
        conn.close()

    prior_normalized = {_normalize_question_text(t) for t in prior_texts if t}
    prior_tokens = [_tokenize_question(t) for t in prior_texts if t]

    topic = schedule["topic"]
    query = (
        "key concepts definitions and important facts"
        if str(topic).strip().lower() in {"all", "all topics", "everything"}
        else topic
    )

    try:
        passages = _get_indexed_passages(user["id"], owned_files, query, max(8, min(18, quantity * 2 + 2)))
        if prior_texts:
            avoid_excerpt = "; ".join(t[:160] for t in prior_texts[:12])
            augmented_topic = (
                f"{topic} (Delayed retention follow-up quiz: write NEW questions testing different details "
                f"or angles and DO NOT repeat or paraphrase these previously asked questions: {avoid_excerpt})"
            )
            request_qty = min(20, quantity + min(4, len(prior_texts)))
        else:
            augmented_topic = f"{topic} (Delayed retention follow-up quiz)"
            request_qty = quantity

        raw_questions = rag_engine.generate_quiz_questions(
            augmented_topic,
            quantity=request_qty,
            difficulty=difficulty,
            retrieved_passages=passages,
        )
    except rag_engine.GeminiConfigurationError as exc:
        return jsonify({"error": str(exc)}), 503
    except rag_engine.GeminiGenerationError as exc:
        return jsonify({"error": str(exc)}), 502

    distinct_questions: List[Dict[str, Any]] = []
    seen_in_batch: Set[str] = set()
    duplicates_filtered = 0
    for q in raw_questions or []:
        q_text = str(q.get("question") or "").strip()
        q_norm = _normalize_question_text(q_text)
        if not q_norm or q_norm in seen_in_batch or _is_duplicate_question(q_text, prior_normalized, prior_tokens):
            duplicates_filtered += 1
            continue
        seen_in_batch.add(q_norm)
        distinct_questions.append(q)
        if len(distinct_questions) >= quantity:
            break

    if not distinct_questions:
        return jsonify({
            "error": "Could not generate distinct delayed-retention questions from these passages without repeating prior questions."
        }), 422

    return jsonify({
        "delayed_schedule_id": schedule["id"],
        "subject": schedule["subject"],
        "topic": schedule["topic"],
        "difficulty": difficulty,
        "interval_days": schedule["interval_days"],
        "initial_score": schedule["initial_score"],
        "questions": distinct_questions,
        "prior_questions_excluded": len(prior_texts),
        "duplicates_filtered": duplicates_filtered,
        "source_count": len(owned_files),
    })


@retention_bp.route("/api/delayed-quizzes/<int:schedule_id>/submit", methods=["POST"])
def submit_delayed_quiz(schedule_id: int):
    user = get_current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401

    data = request.get_json(silent=True) or {}
    questions_payload = data.get("questions")
    if questions_payload is not None and not isinstance(questions_payload, list):
        return jsonify({"error": "questions must be a list when provided."}), 400

    try:
        score = float(data.get("score"))
        default_total = len(questions_payload) if isinstance(questions_payload, list) and questions_payload else 0
        total_q = int(data.get("total_questions", default_total))
        if not 0.0 <= score <= 100.0 or total_q < 1:
            raise ValueError()
    except (TypeError, ValueError):
        return jsonify({"error": "Score must be 0-100 and total_questions must be positive."}), 400

    difficulty = str(data.get("difficulty") or "medium").strip().lower()
    if difficulty not in ("easy", "medium", "hard"):
        difficulty = "medium"

    perceived_difficulty = data.get("perceived_difficulty")
    try:
        perceived_difficulty = None if perceived_difficulty in (None, "") else float(perceived_difficulty)
        if perceived_difficulty is not None and not 1.0 <= perceived_difficulty <= 5.0:
            raise ValueError()
    except (TypeError, ValueError):
        return jsonify({"error": "Perceived difficulty must be between 1 and 5."}), 400

    conn = get_db()
    try:
        schedule = conn.execute(
            "SELECT * FROM delayed_quiz_schedules WHERE id = ? AND user_id = ?",
            (schedule_id, user["id"]),
        ).fetchone()
        if not schedule:
            return jsonify({"error": "Delayed quiz schedule not found."}), 404
        if schedule["status"] == "completed":
            return jsonify({"error": "This delayed retention quiz has already been completed."}), 409

        subject = schedule["subject"]
        topic = schedule["topic"]

        raw_delay = data.get("delay_interval_days")
        if raw_delay not in (None, ""):
            try:
                delay_interval_days = float(raw_delay)
                if delay_interval_days <= 0:
                    raise ValueError()
            except (TypeError, ValueError):
                return jsonify({"error": "delay_interval_days must be positive."}), 400
        else:
            delay_interval_days = float(schedule["interval_days"] or 3.0)

        raw_initial = data.get("initial_score")
        if raw_initial not in (None, ""):
            try:
                initial_score = float(raw_initial)
                if not 0.0 <= initial_score <= 100.0:
                    raise ValueError()
            except (TypeError, ValueError):
                return jsonify({"error": "initial_score must be between 0 and 100."}), 400
        elif schedule["initial_score"] is not None:
            initial_score = float(schedule["initial_score"])
        elif schedule["source_quiz_attempt_id"] is not None:
            src_attempt = conn.execute(
                "SELECT score FROM quiz_attempts WHERE id = ? AND user_id = ?",
                (schedule["source_quiz_attempt_id"], user["id"]),
            ).fetchone()
            initial_score = float(src_attempt["score"]) if src_attempt else None
        else:
            initial_score = None

        # Resolve linked study session and context features for snapshot.
        linked_study_id = schedule["source_study_session_id"]
        study_session = None
        if linked_study_id is not None:
            study_session = conn.execute(
                "SELECT * FROM study_sessions WHERE id = ? AND user_id = ?",
                (linked_study_id, user["id"]),
            ).fetchone()
        if study_session is None:
            study_session = conn.execute(
                "SELECT * FROM study_sessions WHERE user_id = ? AND subject = ? ORDER BY id DESC LIMIT 1",
                (user["id"], subject),
            ).fetchone()
            if study_session is not None:
                linked_study_id = study_session["id"]

        events = _load_active_academic_events(conn, user["id"])
        workload = calculate_workload_metrics(events)
        fatigue_estimate = _get_fatigue_estimate(conn, user["id"])
        readiness_score = (
            100.0 * (4 - fatigue_estimate["fatigue_code"]) / 4.0
            if fatigue_estimate.get("fatigue_code") is not None
            else None
        )
        commute = conn.execute(
            "SELECT deviation_min FROM commute_records WHERE user_id = ? ORDER BY id DESC LIMIT 1",
            (user["id"],),
        ).fetchone()
        prior = conn.execute(
            "SELECT AVG(score) AS score FROM quiz_attempts WHERE user_id = ? AND subject = ?",
            (user["id"], subject),
        ).fetchone()["score"]
        prior_diff = conn.execute(
            "SELECT AVG(perceived_difficulty) AS value FROM quiz_attempts "
            "WHERE user_id = ? AND subject = ? AND perceived_difficulty IS NOT NULL",
            (user["id"], subject),
        ).fetchone()["value"]

        study_duration_hrs = (
            float(study_session["duration_min"]) / 60.0
            if study_session and study_session["duration_min"] is not None
            else 1.0
        )
        study_hour = _utc_now_naive().hour
        if study_session and study_session["start_time"]:
            parsed_start = _parse_datetime(study_session["start_time"])
            if parsed_start is not None:
                study_hour = parsed_start.hour

        snapshot = {
            "initial_score": initial_score,
            "delay_interval_days": delay_interval_days,
            "study_duration_hrs": round(study_duration_hrs, 3),
            "study_hour": study_hour,
            "subject_difficulty": _quiz_difficulty_level(difficulty),
            "sleep_hours": study_session["sleep_hours"] if study_session else None,
            "readiness_score": readiness_score,
            "workload_score": workload["workload_score"],
            "commute_deviation": commute["deviation_min"] if commute else None,
            "prior_subject_score": float(prior) if prior is not None else None,
            "prior_perceived_difficulty": float(prior_diff) if prior_diff is not None else None,
        }

        cur = conn.execute(
            """
            INSERT INTO quiz_attempts (
                user_id, topic, difficulty, score, total_questions,
                is_delayed_retention, linked_study_id, subject, feature_snapshot,
                perceived_difficulty, delayed_schedule_id, delay_interval_days, initial_score
            )
            VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user["id"],
                topic,
                difficulty,
                score,
                total_q,
                linked_study_id,
                subject,
                json.dumps(snapshot),
                perceived_difficulty,
                schedule_id,
                delay_interval_days,
                initial_score,
            ),
        )
        quiz_attempt_id = cur.lastrowid

        questions_saved = 0
        for item in (questions_payload or []):
            if not isinstance(item, dict):
                continue
            q_text = str(item.get("question_text") or item.get("question") or "").strip()
            if not q_text:
                continue
            options = item.get("options") if isinstance(item.get("options"), list) else []
            correct_answer = str(item.get("correct_answer") or item.get("answer") or "").strip()
            user_answer = item.get("user_answer")
            user_answer_str = None if user_answer is None else str(user_answer).strip()
            raw_is_correct = item.get("is_correct")
            if raw_is_correct is None and user_answer_str is not None and correct_answer:
                is_correct_val = 1 if user_answer_str == correct_answer else 0
            elif raw_is_correct is None:
                is_correct_val = None
            else:
                is_correct_val = 1 if bool(raw_is_correct) else 0
            explanation = str(item.get("explanation") or "").strip() or None
            source_passage = str(item.get("source_passage") or item.get("source") or "").strip() or None
            raw_page = item.get("source_page")
            try:
                source_page = int(raw_page) if raw_page not in (None, "") else None
            except (TypeError, ValueError):
                source_page = None

            conn.execute(
                """
                INSERT INTO quiz_questions (
                    quiz_attempt_id, user_id, subject, topic, question_text,
                    options_json, correct_answer, user_answer, is_correct,
                    explanation, source_passage, source_page
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    quiz_attempt_id,
                    user["id"],
                    subject,
                    topic,
                    q_text,
                    json.dumps(options),
                    correct_answer or None,
                    user_answer_str,
                    is_correct_val,
                    explanation,
                    source_passage,
                    source_page,
                ),
            )
            questions_saved += 1

        conn.execute(
            """
            UPDATE delayed_quiz_schedules
            SET status = 'completed', completed_attempt_id = ?, completed_at = CURRENT_TIMESTAMP
            WHERE id = ? AND user_id = ?
            """,
            (quiz_attempt_id, schedule_id, user["id"]),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    retention_delta = round(score - float(initial_score), 1) if initial_score is not None else None
    return jsonify({
        "success": True,
        "quiz_attempt_id": quiz_attempt_id,
        "delayed_schedule_id": schedule_id,
        "subject": subject,
        "topic": topic,
        "score": score,
        "new_score": score,
        "initial_score": initial_score,
        "delay_interval_days": delay_interval_days,
        "retention_delta": retention_delta,
        "questions_saved": questions_saved,
        "status": "completed",
        "message": f"Delayed retention quiz completed: {score:.1f}%.",
    })


# --------------------------------------------------------------------------- #
# Delayed Retention Prediction & Model Status Endpoints
# --------------------------------------------------------------------------- #

@retention_bp.route("/api/predict-delayed-retention", methods=["POST"])
def predict_delayed_retention_api():
    user = get_current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401

    data = request.get_json(silent=True) or {}
    subject = str(data.get("subject") or "").strip()[:100]
    subject_filter = subject if (subject and subject.lower() != "all") else None

    raw_delay = data.get("delay_interval_days", data.get("interval_days", 3))
    try:
        delay_interval_days = float(raw_delay)
        if not 0.5 <= delay_interval_days <= 90.0:
            raise ValueError()
    except (TypeError, ValueError):
        return jsonify({"error": "delay_interval_days must be between 0.5 and 90."}), 400

    conn = get_db()
    try:
        if subject_filter:
            attempts = [
                dict(row)
                for row in conn.execute(
                    """
                    SELECT id, score, initial_score, delay_interval_days, is_delayed_retention,
                           feature_snapshot, topic, subject, created_at
                    FROM quiz_attempts
                    WHERE user_id = ? AND is_delayed_retention = 1 AND lower(subject) = lower(?)
                    ORDER BY id ASC
                    """,
                    (user["id"], subject_filter),
                ).fetchall()
            ]
        else:
            attempts = [
                dict(row)
                for row in conn.execute(
                    """
                    SELECT id, score, initial_score, delay_interval_days, is_delayed_retention,
                           feature_snapshot, topic, subject, created_at
                    FROM quiz_attempts
                    WHERE user_id = ? AND is_delayed_retention = 1
                    ORDER BY id ASC
                    """,
                    (user["id"],),
                ).fetchall()
            ]

        events = _load_active_academic_events(conn, user["id"])
        workload = calculate_workload_metrics(events)
        fatigue_estimate = _get_fatigue_estimate(conn, user["id"])
        readiness_default = (
            100.0 * (4 - fatigue_estimate["fatigue_code"]) / 4.0
            if fatigue_estimate.get("fatigue_code") is not None
            else None
        )

        if subject_filter:
            latest_session = conn.execute(
                "SELECT duration_min FROM study_sessions WHERE user_id = ? AND lower(subject) = lower(?) ORDER BY id DESC LIMIT 1",
                (user["id"], subject_filter),
            ).fetchone()
            latest_immediate = conn.execute(
                "SELECT score FROM quiz_attempts WHERE user_id = ? AND COALESCE(is_delayed_retention, 0) = 0 AND lower(subject) = lower(?) ORDER BY id DESC LIMIT 1",
                (user["id"], subject_filter),
            ).fetchone()
        else:
            latest_session = conn.execute(
                "SELECT duration_min FROM study_sessions WHERE user_id = ? ORDER BY id DESC LIMIT 1",
                (user["id"],),
            ).fetchone()
            latest_immediate = conn.execute(
                "SELECT score FROM quiz_attempts WHERE user_id = ? AND COALESCE(is_delayed_retention, 0) = 0 ORDER BY id DESC LIMIT 1",
                (user["id"],),
            ).fetchone()

        def _parse_opt_float(key: str, default: Optional[float], low: float, high: float) -> Optional[float]:
            raw = data.get(key)
            if raw in (None, ""):
                return default
            val = float(raw)
            if not low <= val <= high:
                raise ValueError(f"{key} must be between {low} and {high}.")
            return val

        try:
            default_initial = float(latest_immediate["score"]) if latest_immediate else 75.0
            initial_score = _parse_opt_float("initial_score", default_initial, 0.0, 100.0)
            default_dur = (
                float(latest_session["duration_min"]) / 60.0
                if latest_session and latest_session["duration_min"] is not None
                else 1.5
            )
            raw_dur = data.get("study_duration_hrs", data.get("study_duration"))
            if raw_dur in (None, ""):
                study_duration_hrs = default_dur
            else:
                study_duration_hrs = float(raw_dur)
                if not 0.1 <= study_duration_hrs <= 16.0:
                    raise ValueError("study_duration must be between 0.1 and 16 hours.")
            subject_difficulty = _parse_opt_float("subject_difficulty", 3.0, 1.0, 5.0)
            workload_score = _parse_opt_float("workload_score", workload["workload_score"], 0.0, 100.0)
            readiness_score = _parse_opt_float("readiness_score", readiness_default, 0.0, 100.0)
        except (TypeError, ValueError) as exc:
            return jsonify({"error": str(exc) or "Invalid delayed retention scenario parameters."}), 400

        scenario = {
            "initial_score": initial_score,
            "delay_interval_days": delay_interval_days,
            "study_duration_hrs": round(float(study_duration_hrs), 3),
            "subject_difficulty": subject_difficulty,
            "workload_score": workload_score,
            "readiness_score": readiness_score,
        }

        result = predict_delayed_retention(attempts, scenario)
        registry_status = "active" if result.get("status") == "delayed_retention_model" else "insufficient_data"
        run_id = record_model_run(
            user_id=user["id"],
            model_type="delayed_retention",
            subject=subject_filter or "all",
            model_name=result.get("model_name") or "Ridge",
            version=result.get("model_version") or DELAYED_MODEL_VERSION,
            feature_schema_version=result.get("feature_schema_version") or DELAYED_FEATURE_SCHEMA_VERSION,
            training_samples=int(result.get("training_samples") or 0),
            training_cutoff=result.get("training_cutoff"),
            metrics=result.get("evaluation_metrics"),
            baseline_metrics=result.get("baseline_metrics"),
            hyperparameters=result.get("hyperparameters"),
            status=registry_status,
            notes=result.get("message") or result.get("model_description"),
            conn=conn,
        )
        conn.commit()
    finally:
        conn.close()

    return jsonify({
        **result,
        "subject": subject_filter,
        "scenario": scenario,
        "registry_run_id": run_id,
    })


@retention_bp.route("/api/model-status", methods=["GET"])
def model_status_api():
    user = get_current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401

    subject = str(request.args.get("subject") or "").strip() or None
    conn = get_db()
    try:
        # 1. Per-subject next-quiz score model status
        subject_counts_rows = conn.execute(
            """
            SELECT subject, COUNT(*) AS n, MAX(created_at) AS last_attempt_at
            FROM quiz_attempts
            WHERE user_id = ? AND subject IS NOT NULL AND linked_study_id IS NOT NULL
            GROUP BY subject
            ORDER BY n DESC, subject ASC
            """,
            (user["id"],),
        ).fetchall()

        per_subject_status = []
        for row in subject_counts_rows:
            subj_name = row["subject"]
            sample_n = int(row["n"] or 0)
            latest_run = get_latest_model_status(user["id"], model_type="next_quiz_score", subject=subj_name, conn=conn)
            cal_row = conn.execute(
                "SELECT COUNT(*) AS n FROM score_predictions WHERE user_id = ? AND subject = ? AND actual_score IS NOT NULL",
                (user["id"], subj_name),
            ).fetchone()
            cal_n = int(cal_row["n"] or 0)
            subj_state = (
                latest_run["status"]
                if (latest_run and latest_run.get("status") in ("active", "failed"))
                else ("active" if sample_n >= SCORE_MIN_SAMPLES else "insufficient_data")
            )
            per_subject_status.append({
                "subject": subj_name,
                "training_samples": sample_n,
                "minimum_samples": SCORE_MIN_SAMPLES,
                "samples_remaining": max(0, SCORE_MIN_SAMPLES - sample_n),
                "calibration_samples": cal_n,
                "calibration_active": cal_n >= SCORE_CALIBRATION_MIN_SAMPLES,
                "status": subj_state,
                "status_label": status_label_for(subj_state),
                "model_name": (latest_run.get("model_name") if latest_run else "Ridge"),
                "version": (latest_run.get("version") if latest_run else SCORE_MODEL_VERSION),
                "feature_schema_version": (
                    latest_run.get("feature_schema_version") if latest_run else SCORE_FEATURE_SCHEMA_VERSION
                ),
                "metrics": latest_run.get("metrics") if latest_run else None,
                "baseline_metrics": latest_run.get("baseline_metrics") if latest_run else None,
                "last_attempt_at": row["last_attempt_at"],
                "latest_run": latest_run,
            })

        score_latest = get_latest_model_status(user["id"], model_type="next_quiz_score", subject=subject, conn=conn)
        if subject:
            matched_subj = next((s for s in per_subject_status if s["subject"].casefold() == subject.casefold()), None)
            score_samples = matched_subj["training_samples"] if matched_subj else 0
            score_state = matched_subj["status"] if matched_subj else (
                score_latest["status"] if score_latest else "insufficient_data"
            )
        else:
            score_samples = sum(s["training_samples"] for s in per_subject_status)
            any_active = any(s["status"] == "active" for s in per_subject_status)
            score_state = "active" if any_active else (
                score_latest["status"] if (score_latest and score_latest.get("status") == "active") else "insufficient_data"
            )

        next_quiz_score_info = {
            "model_type": "next_quiz_score",
            "subject": subject,
            "status": score_state,
            "status_label": status_label_for(score_state),
            "model_name": (score_latest.get("model_name") if score_latest else "Ridge"),
            "version": (score_latest.get("version") if score_latest else SCORE_MODEL_VERSION),
            "feature_schema_version": (
                score_latest.get("feature_schema_version") if score_latest else SCORE_FEATURE_SCHEMA_VERSION
            ),
            "training_samples": score_samples,
            "minimum_samples": SCORE_MIN_SAMPLES,
            "active_subject_count": sum(1 for s in per_subject_status if s["status"] == "active"),
            "subjects": per_subject_status,
            "metrics": score_latest.get("metrics") if score_latest else None,
            "baseline_metrics": score_latest.get("baseline_metrics") if score_latest else None,
            "latest_run": score_latest,
        }

        # 2. Delayed retention model status
        if subject:
            delayed_row = conn.execute(
                """
                SELECT COUNT(*) AS n, MAX(created_at) AS last_attempt_at
                FROM quiz_attempts
                WHERE user_id = ? AND is_delayed_retention = 1 AND lower(subject) = lower(?)
                """,
                (user["id"], subject),
            ).fetchone()
        else:
            delayed_row = conn.execute(
                """
                SELECT COUNT(*) AS n, MAX(created_at) AS last_attempt_at
                FROM quiz_attempts
                WHERE user_id = ? AND is_delayed_retention = 1
                """,
                (user["id"],),
            ).fetchone()
        delayed_samples = int(delayed_row["n"] or 0)
        delayed_latest = get_latest_model_status(
            user["id"],
            model_type="delayed_retention",
            subject=(subject if subject else None),
            conn=conn,
        )
        if delayed_latest and delayed_latest.get("status") == "failed":
            delayed_state = "failed"
        elif delayed_samples >= DELAYED_RETENTION_MIN_SAMPLES or (
            delayed_latest and delayed_latest.get("status") == "active"
        ):
            delayed_state = "active"
        else:
            delayed_state = "insufficient_data"

        delayed_info = {
            "model_type": "delayed_retention",
            "subject": subject,
            "status": delayed_state,
            "status_label": status_label_for(delayed_state),
            "model_name": (delayed_latest.get("model_name") if delayed_latest else "Ridge"),
            "version": (delayed_latest.get("version") if delayed_latest else DELAYED_MODEL_VERSION),
            "feature_schema_version": (
                delayed_latest.get("feature_schema_version") if delayed_latest else DELAYED_FEATURE_SCHEMA_VERSION
            ),
            "training_samples": delayed_samples,
            "minimum_samples": DELAYED_RETENTION_MIN_SAMPLES,
            "samples_remaining": max(0, DELAYED_RETENTION_MIN_SAMPLES - delayed_samples),
            "metrics": delayed_latest.get("metrics") if delayed_latest else None,
            "baseline_metrics": delayed_latest.get("baseline_metrics") if delayed_latest else None,
            "last_attempt_at": delayed_row["last_attempt_at"],
            "latest_run": delayed_latest,
        }

        # 3. Pretrained wearable fatigue model status
        fatigue_model = _load_fatigue_model()
        fatigue_available = fatigue_model is not None or FATIGUE_MODEL_PATH.is_file()
        fatigue_state = "pretrained_shared" if fatigue_available else "failed"
        fatigue_latest = get_latest_model_status(user["id"], model_type="fatigue", conn=conn)
        fatigue_info = {
            "model_type": "fatigue",
            "status": fatigue_state,
            "status_label": status_label_for(fatigue_state),
            "model_name": "Pretrained Wearable RandomForestClassifier",
            "version": (fatigue_latest.get("version") if fatigue_latest else "wearable-rf-v1"),
            "feature_schema_version": "wearable_16_v1",
            "available": fatigue_available,
            "is_shared_pretrained": True,
            "latest_run": fatigue_latest,
        }

        recent_runs = list_model_versions(user["id"], subject=subject, limit=25, conn=conn)
    finally:
        conn.close()

    return jsonify({
        "next_quiz_score": next_quiz_score_info,
        "score": next_quiz_score_info,
        "delayed_retention": delayed_info,
        "fatigue": fatigue_info,
        "models": {
            "next_quiz_score": next_quiz_score_info,
            "delayed_retention": delayed_info,
            "fatigue": fatigue_info,
        },
        "recent_runs": recent_runs,
    })
