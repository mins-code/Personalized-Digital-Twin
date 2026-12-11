"""Profile, privacy consent, data portability, and account deletion routes."""
import os
import shutil
from datetime import datetime, timezone
from flask import Blueprint, current_app, jsonify, request, session

from db import get_db
from rag_engine import delete_indexed_document

profile_bp = Blueprint('profile', __name__)


def _get_current_user():
    user_id = session.get('user_id')
    if not user_id:
        return None
    conn = get_db()
    try:
        return conn.execute('SELECT * FROM users WHERE id = ?', (user_id,)).fetchone()
    finally:
        conn.close()


def _serialize_profile(user) -> dict:
    return {
        'id': user['id'],
        'student_id': user['student_id'],
        'timezone': user['timezone'] or 'UTC',
        'institution': user['institution'],
        'semester': user['semester'],
        'home_location': user['home_location'],
        'college_location': user['college_location'],
        'home_lat': user['home_lat'],
        'home_lng': user['home_lng'],
        'college_lat': user['college_lat'],
        'college_lng': user['college_lng'],
        'commute_tracking_opt_in': bool(user['commute_tracking_opt_in']),
        'commute_paused': bool(user['commute_paused']),
        'google_health_connected': bool(user['google_health_connected']),
        'created_at': user['created_at'],
    }


def _safe_upload_path(stored_path: str) -> str:
    normalized = str(stored_path or '').replace('\\', '/')
    upload_root = os.path.abspath(
        current_app.config.get('UPLOAD_FOLDER', os.path.join(os.path.dirname(__file__), 'uploads'))
    )
    path = os.path.abspath(os.path.join(upload_root, *normalized.split('/')))
    if os.path.commonpath([path, upload_root]) != upload_root:
        raise ValueError('Invalid stored document path')
    return path


def _parse_optional_coord(data: dict, key: str, low: float, high: float, current_value):
    if key not in data:
        return current_value
    raw = data.get(key)
    if raw in (None, ''):
        return None
    try:
        val = float(raw)
    except (TypeError, ValueError):
        raise ValueError(f'{key} must be a valid number between {low} and {high}.')
    if not low <= val <= high:
        raise ValueError(f'{key} must be between {low} and {high}.')
    return round(val, 6)


def _parse_optional_str(data: dict, key: str, max_len: int, current_value, default_if_empty=None):
    if key not in data:
        return current_value
    raw = data.get(key)
    if raw is None:
        return default_if_empty
    cleaned = str(raw).strip()[:max_len]
    return cleaned if cleaned else default_if_empty


def _parse_optional_bool_int(data: dict, key: str, current_value) -> int:
    if key not in data:
        return int(bool(current_value))
    return 1 if bool(data.get(key)) else 0


@profile_bp.route('/api/profile', methods=['GET', 'PUT'])
def profile_api():
    user = _get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401

    if request.method == 'GET':
        prof = _serialize_profile(user)
        return jsonify({**prof, 'profile': prof})

    data = request.json or {}
    try:
        tz = _parse_optional_str(data, 'timezone', 64, user['timezone'] or 'UTC', default_if_empty='UTC')
        institution = _parse_optional_str(data, 'institution', 160, user['institution'], default_if_empty=None)
        semester = _parse_optional_str(data, 'semester', 80, user['semester'], default_if_empty=None)
        home_location = _parse_optional_str(data, 'home_location', 240, user['home_location'], default_if_empty=None)
        college_location = _parse_optional_str(data, 'college_location', 240, user['college_location'], default_if_empty=None)
        home_lat = _parse_optional_coord(data, 'home_lat', -90.0, 90.0, user['home_lat'])
        home_lng = _parse_optional_coord(data, 'home_lng', -180.0, 180.0, user['home_lng'])
        college_lat = _parse_optional_coord(data, 'college_lat', -90.0, 90.0, user['college_lat'])
        college_lng = _parse_optional_coord(data, 'college_lng', -180.0, 180.0, user['college_lng'])
        commute_opt_in = _parse_optional_bool_int(data, 'commute_tracking_opt_in', user['commute_tracking_opt_in'])
        commute_paused = _parse_optional_bool_int(data, 'commute_paused', user['commute_paused'])
        google_health_connected = _parse_optional_bool_int(data, 'google_health_connected', user['google_health_connected'])
    except ValueError as exc:
        return jsonify({'error': str(exc)}), 400

    conn = get_db()
    try:
        conn.execute('''
            UPDATE users
            SET timezone = ?, institution = ?, semester = ?,
                home_location = ?, college_location = ?,
                home_lat = ?, home_lng = ?, college_lat = ?, college_lng = ?,
                commute_tracking_opt_in = ?, commute_paused = ?, google_health_connected = ?
            WHERE id = ?
        ''', (
            tz, institution, semester,
            home_location, college_location,
            home_lat, home_lng, college_lat, college_lng,
            commute_opt_in, commute_paused, google_health_connected,
            user['id'],
        ))
        conn.commit()
        updated = conn.execute('SELECT * FROM users WHERE id = ?', (user['id'],)).fetchone()
    finally:
        conn.close()

    prof = _serialize_profile(updated)
    return jsonify({'success': True, 'message': 'Profile settings saved.', 'profile': prof, **prof})


@profile_bp.route('/api/export-data', methods=['GET'])
def export_data():
    user = _get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401

    user_tables = (
        'study_sessions',
        'health_records',
        'academic_schedules',
        'academic_events',
        'commute_records',
        'quiz_attempts',
        'quiz_questions',
        'score_predictions',
        'syllabuses',
        'saved_summaries',
        'study_events',
        'candidate_sessions',
        'content_reports',
        'delayed_quiz_schedules',
        'model_registry',
    )

    conn = get_db()
    try:
        exported = {
            'exported_at': datetime.now(timezone.utc).isoformat(),
            'profile': _serialize_profile(user),
        }
        for table in user_tables:
            rows = conn.execute(
                f'SELECT * FROM {table} WHERE user_id = ? ORDER BY id ASC',
                (user['id'],),
            ).fetchall()
            exported[table] = [dict(row) for row in rows]
    finally:
        conn.close()

    return jsonify(exported)


@profile_bp.route('/api/account', methods=['DELETE'])
def delete_account():
    user = _get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401

    user_id = user['id']
    conn = get_db()
    try:
        syllabus_rows = conn.execute(
            'SELECT filename, category FROM syllabuses WHERE user_id = ?',
            (user_id,),
        ).fetchall()
        schedule_rows = conn.execute(
            'SELECT filename FROM academic_schedules WHERE user_id = ?',
            (user_id,),
        ).fetchall()

        # Remove indexed vectors and uploaded files best-effort so cleanup never 500s
        for item in syllabus_rows:
            if item['category'] == 'study_pdf':
                try:
                    delete_indexed_document(user_id, item['filename'])
                except Exception as exc:
                    current_app.logger.warning('Vector cleanup failed for user %s file %s: %s', user_id, item['filename'], exc)
            try:
                p = _safe_upload_path(item['filename'])
                if os.path.exists(p):
                    os.remove(p)
            except (ValueError, OSError):
                pass

        for item in schedule_rows:
            try:
                p = _safe_upload_path(item['filename'])
                if os.path.exists(p):
                    os.remove(p)
            except (ValueError, OSError):
                pass

        upload_root = os.path.abspath(
            current_app.config.get('UPLOAD_FOLDER', os.path.join(os.path.dirname(__file__), 'uploads'))
        )
        for rel_dir in (str(user_id), os.path.join('schedules', str(user_id))):
            candidate_dir = os.path.abspath(os.path.join(upload_root, rel_dir))
            if os.path.commonpath([candidate_dir, upload_root]) == upload_root and os.path.isdir(candidate_dir):
                shutil.rmtree(candidate_dir, ignore_errors=True)

        # Delete user rows in child-before-parent order
        tables_to_clear = (
            'quiz_questions',
            'score_predictions',
            'delayed_quiz_schedules',
            'quiz_attempts',
            'candidate_sessions',
            'study_events',
            'study_sessions',
            'health_records',
            'academic_events',
            'academic_schedules',
            'commute_records',
            'syllabuses',
            'saved_summaries',
            'content_reports',
            'model_registry',
        )
        for table in tables_to_clear:
            conn.execute(f'DELETE FROM {table} WHERE user_id = ?', (user_id,))
        conn.execute('DELETE FROM users WHERE id = ?', (user_id,))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    session.clear()
    return jsonify({
        'success': True,
        'message': 'Your account, uploaded files, vector index entries, and all associated records have been deleted.',
    })
