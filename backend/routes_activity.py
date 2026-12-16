"""In-app study activity capture, candidate sessions, and content accuracy reports."""
import json
from datetime import datetime, timezone
from flask import Blueprint, jsonify, request, session

from db import get_db

activity_bp = Blueprint('activity', __name__)

ALLOWED_EVENT_TYPES = frozenset({
    'pdf_view',
    'summary_request',
    'quiz_start',
    'quiz_submit',
    'study_ping',
    'study_check_confirmed',
    'study_check_declined',
    'study_continuation_confirmed',
    'study_continuation_declined',
})
ALLOWED_REPORT_TYPES = frozenset({
    'summary',
    'quiz_question',
    'meaning_check',
    'other',
})
SESSION_GAP_MINUTES = 20.0


def _get_current_user():
    user_id = session.get('user_id')
    if not user_id:
        return None
    conn = get_db()
    try:
        return conn.execute('SELECT * FROM users WHERE id = ?', (user_id,)).fetchone()
    finally:
        conn.close()


def _parse_timestamp(value) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value).strip()
    if text.endswith('Z'):
        text = text[:-1] + '+00:00'
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        try:
            parsed = datetime.strptime(text[:19], '%Y-%m-%d %H:%M:%S')
        except ValueError:
            raise ValueError('Invalid timestamp format; use ISO-8601.')
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _format_ts(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')


def _optional_nonneg_float(data: dict, key: str):
    raw = data.get(key)
    if raw in (None, ''):
        return None
    val = float(raw)
    if val < 0:
        raise ValueError(f'{key} must be non-negative.')
    return val


@activity_bp.route('/api/study-events', methods=['POST'])
def record_study_event():
    user = _get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401

    data = request.json or {}
    event_type = str(data.get('event_type') or '').strip().lower()
    if event_type not in ALLOWED_EVENT_TYPES:
        return jsonify({
            'error': f"Unsupported event_type. Use one of: {', '.join(sorted(ALLOWED_EVENT_TYPES))}."
        }), 400

    subject = str(data.get('subject') or '').strip()[:100] or None
    topic = str(data.get('topic') or '').strip()[:160] or None
    document_filename = str(data.get('document_filename') or '').strip()[:255] or None

    raw_meta = data.get('metadata') if 'metadata' in data else data.get('metadata_json')
    if isinstance(raw_meta, str):
        try:
            parsed_meta = json.loads(raw_meta) if raw_meta.strip() else {}
        except ValueError:
            parsed_meta = {'raw': raw_meta[:500]}
    elif isinstance(raw_meta, dict):
        parsed_meta = raw_meta
    else:
        parsed_meta = {}

    try:
        event_time = _parse_timestamp(data.get('timestamp'))
        active_seconds = _optional_nonneg_float(data, 'active_seconds')
        if active_seconds is None:
            active_seconds = _optional_nonneg_float(parsed_meta, 'active_seconds')
        active_delta_min = _optional_nonneg_float(data, 'active_delta_min')
        if active_delta_min is None:
            active_delta_min = _optional_nonneg_float(parsed_meta, 'active_delta_min')
        idle_seconds = _optional_nonneg_float(data, 'idle_seconds')
        if idle_seconds is None:
            idle_seconds = _optional_nonneg_float(parsed_meta, 'idle_seconds')
        idle_delta_min = _optional_nonneg_float(data, 'idle_delta_min')
        if idle_delta_min is None:
            idle_delta_min = _optional_nonneg_float(parsed_meta, 'idle_delta_min')
    except (TypeError, ValueError) as exc:
        return jsonify({'error': str(exc)}), 400

    if active_delta_min is None and active_seconds is not None:
        active_delta_min = active_seconds / 60.0
    if idle_delta_min is None and idle_seconds is not None:
        idle_delta_min = idle_seconds / 60.0

    ts_str = _format_ts(event_time)
    meta_json = json.dumps(parsed_meta) if parsed_meta else None

    conn = get_db()
    try:
        ev_cur = conn.execute('''
            INSERT INTO study_events
                (user_id, event_type, subject, topic, document_filename, metadata_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (user['id'], event_type, subject, topic, document_filename, meta_json, ts_str))
        event_id = ev_cur.lastrowid

        open_candidate = conn.execute('''
            SELECT * FROM candidate_sessions
            WHERE user_id = ? AND status = 'pending'
            ORDER BY id DESC LIMIT 1
        ''', (user['id'],)).fetchone()

        should_create_new = True
        gap_min = 0.0
        if open_candidate is not None:
            prev_end = _parse_timestamp(open_candidate['end_time'])
            gap_min = (event_time - prev_end).total_seconds() / 60.0
            existing_subject = (open_candidate['subject'] or '').strip()
            subject_conflict = (
                bool(existing_subject)
                and bool(subject)
                and existing_subject.casefold() != subject.casefold()
            )
            if gap_min <= SESSION_GAP_MINUTES and not subject_conflict:
                should_create_new = False

        if should_create_new:
            initial_active = round(active_delta_min if active_delta_min is not None else 1.0, 2)
            initial_idle = round(idle_delta_min if idle_delta_min is not None else 0.0, 2)
            cand_cur = conn.execute('''
                INSERT INTO candidate_sessions
                    (user_id, subject, topic, start_time, end_time,
                     active_duration_min, idle_duration_min, event_count, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, 1, 'pending')
            ''', (user['id'], subject, topic, ts_str, ts_str, initial_active, initial_idle))
            candidate_id = cand_cur.lastrowid
        else:
            added_active = (
                active_delta_min
                if active_delta_min is not None
                else max(0.0, min(gap_min, SESSION_GAP_MINUTES))
            )
            added_idle = idle_delta_min if idle_delta_min is not None else 0.0
            new_active = round(float(open_candidate['active_duration_min'] or 0.0) + added_active, 2)
            new_idle = round(float(open_candidate['idle_duration_min'] or 0.0) + added_idle, 2)
            new_subject = subject or open_candidate['subject']
            new_topic = topic or open_candidate['topic']
            new_end = ts_str if gap_min >= 0 else open_candidate['end_time']
            conn.execute('''
                UPDATE candidate_sessions
                SET subject = ?, topic = ?, end_time = ?,
                    active_duration_min = ?, idle_duration_min = ?,
                    event_count = event_count + 1
                WHERE id = ? AND user_id = ?
            ''', (new_subject, new_topic, new_end, new_active, new_idle, open_candidate['id'], user['id']))
            candidate_id = open_candidate['id']

        candidate_row = conn.execute(
            'SELECT * FROM candidate_sessions WHERE id = ? AND user_id = ?',
            (candidate_id, user['id']),
        ).fetchone()
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    return jsonify({
        'success': True,
        'event_id': event_id,
        'candidate_session': dict(candidate_row),
        'created_new_candidate': should_create_new,
    })


@activity_bp.route('/api/candidate-sessions', methods=['GET'])
def list_candidate_sessions():
    user = _get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401

    status_filter = str(request.args.get('status') or 'pending').strip().lower()
    conn = get_db()
    try:
        if status_filter == 'all':
            rows = conn.execute(
                'SELECT * FROM candidate_sessions WHERE user_id = ? ORDER BY id DESC LIMIT 30',
                (user['id'],),
            ).fetchall()
        else:
            rows = conn.execute(
                'SELECT * FROM candidate_sessions WHERE user_id = ? AND status = ? ORDER BY id DESC LIMIT 30',
                (user['id'], status_filter),
            ).fetchall()
    finally:
        conn.close()

    items = [dict(r) for r in rows]
    return jsonify({'candidate_sessions': items, 'sessions': items})


@activity_bp.route('/api/candidate-sessions/<int:cid>/confirm', methods=['POST'])
def confirm_candidate_session(cid):
    user = _get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401

    data = request.json or {}
    conn = get_db()
    try:
        candidate = conn.execute(
            'SELECT * FROM candidate_sessions WHERE id = ? AND user_id = ?',
            (cid, user['id']),
        ).fetchone()
        if not candidate:
            return jsonify({'error': 'Candidate session not found.'}), 404
        if candidate['status'] != 'pending':
            return jsonify({'error': f"Candidate session is already {candidate['status']}."}), 409

        subject = str(
            data.get('subject') if data.get('subject') not in (None, '') else (candidate['subject'] or '')
        ).strip()[:100]
        if not subject:
            return jsonify({'error': 'Subject is required to confirm a study session.'}), 400

        topic = str(
            data.get('topic') if data.get('topic') is not None else (candidate['topic'] or '')
        ).strip()[:160]

        raw_duration = data.get('duration_min')
        if raw_duration in (None, ''):
            duration_min = max(1.0, min(600.0, round(float(candidate['active_duration_min'] or 1.0), 1)))
        else:
            try:
                duration_min = float(raw_duration)
                if not 1.0 <= duration_min <= 600.0:
                    raise ValueError()
            except (TypeError, ValueError):
                return jsonify({'error': 'Duration must be between 1 and 600 minutes.'}), 400

        raw_sleep = data.get('sleep_hours')
        sleep_hours = None
        if raw_sleep not in (None, ''):
            try:
                sleep_hours = float(raw_sleep)
                if not 0.0 <= sleep_hours <= 18.0:
                    raise ValueError()
            except (TypeError, ValueError):
                return jsonify({'error': 'Sleep hours must be between 0 and 18.'}), 400

        cur = conn.execute('''
            INSERT INTO study_sessions
                (user_id, subject, topic, start_time, duration_min, is_confirmed, source,
                 sleep_hours, sleep_quality, rested_rating, subject_difficulty)
            VALUES (?, ?, ?, ?, ?, 1, 'in_app_observed', ?, NULL, NULL, NULL)
        ''', (user['id'], subject, topic, candidate['start_time'], duration_min, sleep_hours))
        session_id = cur.lastrowid

        conn.execute('''
            UPDATE candidate_sessions
            SET status = 'confirmed', confirmed_session_id = ?, subject = ?, topic = ?
            WHERE id = ? AND user_id = ?
        ''', (session_id, subject, topic, cid, user['id']))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    return jsonify({
        'success': True,
        'candidate_id': cid,
        'session_id': session_id,
        'subject': subject,
        'topic': topic,
        'duration_min': duration_min,
        'message': 'Study session confirmed and saved to your log.',
    })


@activity_bp.route('/api/candidate-sessions/<int:cid>/dismiss', methods=['POST'])
def dismiss_candidate_session(cid):
    user = _get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401

    conn = get_db()
    try:
        candidate = conn.execute(
            'SELECT id, status FROM candidate_sessions WHERE id = ? AND user_id = ?',
            (cid, user['id']),
        ).fetchone()
        if not candidate:
            return jsonify({'error': 'Candidate session not found.'}), 404
        conn.execute(
            "UPDATE candidate_sessions SET status = 'dismissed' WHERE id = ? AND user_id = ?",
            (cid, user['id']),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    return jsonify({
        'success': True,
        'candidate_id': cid,
        'message': 'Candidate session dismissed.',
    })


@activity_bp.route('/api/content-reports', methods=['GET', 'POST'])
def content_reports_api():
    user = _get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401

    conn = get_db()
    if request.method == 'POST':
        data = request.json or {}
        content_type = str(data.get('content_type') or '').strip().lower()
        reason = str(data.get('reason') or '').strip()[:120]
        if content_type not in ALLOWED_REPORT_TYPES:
            conn.close()
            return jsonify({
                'error': f"content_type must be one of: {', '.join(sorted(ALLOWED_REPORT_TYPES))}."
            }), 400
        if not reason:
            conn.close()
            return jsonify({'error': 'Please provide a reason for reporting this content.'}), 400

        subject = str(data.get('subject') or '').strip()[:100] or None
        topic = str(data.get('topic') or '').strip()[:160] or None
        reference_id = str(data.get('reference_id') or '').strip()[:120] or None
        content_excerpt = str(data.get('content_excerpt') or '').strip()[:2000] or None
        details = str(data.get('details') or '').strip()[:2000] or None

        try:
            cur = conn.execute('''
                INSERT INTO content_reports
                    (user_id, content_type, subject, topic, reference_id, content_excerpt, reason, details)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ''', (user['id'], content_type, subject, topic, reference_id, content_excerpt, reason, details))
            report_id = cur.lastrowid
            row = conn.execute('SELECT * FROM content_reports WHERE id = ?', (report_id,)).fetchone()
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

        return jsonify({
            'success': True,
            'report_id': report_id,
            'report': dict(row),
            'message': 'Content report recorded. Thank you for flagging this issue.',
        })

    try:
        rows = conn.execute(
            'SELECT * FROM content_reports WHERE user_id = ? ORDER BY id DESC LIMIT 100',
            (user['id'],),
        ).fetchall()
    finally:
        conn.close()
    return jsonify({'reports': [dict(r) for r in rows]})
