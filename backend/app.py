import os
import json
import importlib
import sqlite3
import threading
import uuid
from datetime import date, datetime, timedelta, timezone
from werkzeug.utils import secure_filename
from flask import Flask, jsonify, request, session
from flask_cors import CORS
from dotenv import load_dotenv

from db import init_db, get_db, hash_password, check_password, is_legacy_password_hash
from models import (FATIGUE_FEATURES, MANUAL_FATIGUE_FEATURES, predict_wearable_fatigue, predict_personal_fatigue, calculate_workload_metrics, recommend_study_windows,
                    predict_subject_score, SCORE_CALIBRATION_MIN_SAMPLES)
from rag_engine import (
    extract_text_from_pdf, extract_pdf_chunks, generate_quiz_questions, summarize_text, classify_document,
    index_document, indexed_chunk_count, retrieve_indexed_chunks, delete_indexed_document,
    GeminiConfigurationError, GeminiGenerationError,
)
from schedule_engine import extract_schedule, schedule_conflicts

load_dotenv()

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('COGNISYNC_SECRET_KEY', 'local-development-key-change-before-deployment')
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_SECURE'] = False

UPLOAD_DIR = os.path.join(os.path.dirname(__file__), 'uploads')
os.makedirs(UPLOAD_DIR, exist_ok=True)
app.config['UPLOAD_FOLDER'] = UPLOAD_DIR

CORS(app, supports_credentials=True, origins=["http://localhost:3000", "http://127.0.0.1:3000"])

init_db()
upload_jobs = {}
upload_jobs_lock = threading.Lock()
upload_subject_events = {}

def get_current_user():
    user_id = session.get('user_id')
    if not user_id:
        return None
    conn = get_db()
    user = conn.execute('SELECT * FROM users WHERE id = ?', (user_id,)).fetchone()
    conn.close()
    return user


def syllabus_path(stored_path):
    normalized = str(stored_path or '').replace('\\', '/')
    root = os.path.abspath(app.config['UPLOAD_FOLDER'])
    path = os.path.abspath(os.path.join(root, *normalized.split('/')))
    if os.path.commonpath([path, root]) != root:
        raise ValueError('Invalid stored document path')
    return path


def parse_study_session(data):
    subject = str(data.get('subject') or '').strip()[:100]
    topic = str(data.get('topic') or '').strip()[:160]
    if not subject:
        raise ValueError('Subject is required to log a study session.')
    try:
        duration = float(data.get('duration_min'))
        if not 1 <= duration <= 600:
            raise ValueError()
        def optional_number(name, low, high, integer=False):
            raw = data.get(name)
            if raw in (None, ''):
                return None
            val = float(raw)
            if not low <= val <= high:
                raise ValueError()
            return int(val) if integer else val
        sleep_hours = optional_number('sleep_hours', 0, 18)
        fatigue_features = {
            'sleep_efficiency_pct': optional_number('sleep_efficiency_pct', 0, 100),
            'sleep_fragmentation_index': optional_number('sleep_fragmentation_index', 0, 1),
            'sleep_onset_latency_min': optional_number('sleep_onset_latency_min', 0, 600),
            'total_steps': optional_number('total_steps', 0, 100000),
            'active_minutes': optional_number('active_minutes', 0, 1440),
            'mvpa_minutes': optional_number('mvpa_minutes', 0, 1440),
            'sedentary_minutes': optional_number('sedentary_minutes', 0, 1440),
        }
        label_raw = data.get('fatigue_label_code')
        fatigue_label_code = None if label_raw in (None, '') else int(label_raw)
        if fatigue_label_code is not None and fatigue_label_code not in range(5):
            raise ValueError()
        if fatigue_features['mvpa_minutes'] is not None and fatigue_features['active_minutes'] is not None and fatigue_features['mvpa_minutes'] > fatigue_features['active_minutes']:
            raise ValueError('Moderate-to-vigorous activity minutes cannot exceed total active minutes.')
    except (TypeError, ValueError):
        raise ValueError('Check duration, sleep, fatigue-feature ranges and the 0–4 tiredness category.')
    return {'subject': subject, 'topic': topic, 'duration_min': duration, 'sleep_hours': sleep_hours,
            'sleep_quality': None, 'rested_rating': None, 'subject_difficulty': None,
            **fatigue_features, 'fatigue_label_code': fatigue_label_code}


def insert_study_session(conn, user_id, values):
    cur = conn.execute('''
        INSERT INTO study_sessions (user_id, subject, topic, start_time, duration_min, is_confirmed, source,
                                    sleep_hours, sleep_quality, rested_rating, subject_difficulty,
                                    sleep_efficiency_pct, sleep_fragmentation_index, sleep_onset_latency_min,
                                    total_steps, active_minutes, mvpa_minutes, sedentary_minutes, fatigue_label_code)
        VALUES (?, ?, ?, datetime('now'), ?, 1, 'student_confirmed', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (user_id, values['subject'], values['topic'], values['duration_min'], values['sleep_hours'],
          values['sleep_quality'], values['rested_rating'], values['subject_difficulty'],
          values['sleep_efficiency_pct'], values['sleep_fragmentation_index'], values['sleep_onset_latency_min'],
          values['total_steps'], values['active_minutes'], values['mvpa_minutes'], values['sedentary_minutes'],
          values['fatigue_label_code']))
    return cur.lastrowid


def get_fatigue_estimate(conn, user_id):
    """Prefer a personalized model when ready; otherwise predict with wearable/manual context."""
    manual_rows = conn.execute(
        '''SELECT sleep_hours, total_steps, sedentary_minutes, fatigue_label_code, start_time
            FROM study_sessions WHERE user_id = ? AND fatigue_label_code IS NOT NULL
            ORDER BY start_time, id''',
        (user_id,),
    ).fetchall()
    observations = []
    for item in manual_rows:
        row = dict(item)
        row['sleep_duration_min'] = float(row['sleep_hours']) * 60 if row.get('sleep_hours') is not None else None
        observations.append(row)

    current_session = conn.execute(
        '''SELECT sleep_hours, total_steps, sedentary_minutes, start_time
           FROM study_sessions WHERE user_id = ?
             AND (sleep_hours IS NOT NULL OR total_steps IS NOT NULL OR sedentary_minutes IS NOT NULL)
           ORDER BY start_time DESC, id DESC LIMIT 1''',
        (user_id,),
    ).fetchone()
    if current_session:
        current = dict(current_session)
        current['sleep_duration_min'] = float(current['sleep_hours']) * 60 if current.get('sleep_hours') is not None else None
        personal = predict_personal_fatigue(observations, current)
        if personal:
            personal['record_date'] = str(current.get('start_time') or '')[:10]
            return personal

    columns = ', '.join(FATIGUE_FEATURES)
    row = conn.execute(
        f'SELECT record_date, {columns} FROM health_records WHERE user_id = ? ORDER BY record_date DESC, id DESC LIMIT 1',
        (user_id,)
    ).fetchone()
    features = {name: (row[name] if row else None) for name in FATIGUE_FEATURES}
    sources = {name: 'wearable' for name, value in features.items() if value is not None}
    record_date = row['record_date'] if row else None
    observed_features = set(name for name, value in features.items() if value is not None)
    manual_values = {}
    if current_session:
        current = dict(current_session)
        if current.get('sleep_hours') is not None:
            manual_values['sleep_duration_min'] = float(current['sleep_hours']) * 60
        for name in ('total_steps', 'sedentary_minutes'):
            if current.get(name) is not None:
                manual_values[name] = float(current[name])
        # Manual entries replace the same fields only when they are newer than the wearable sample.
        manual_date = str(current.get('start_time') or '')[:10]
        if manual_values:
            if record_date and manual_date < str(record_date):
                manual_values = {}
            else:
                features.update(manual_values)
                sources.update({name: 'manual study-log input' for name in manual_values})
                observed_features.update(manual_values)
                record_date = manual_date

    # When a user's history contains full health records, borrow only the missing
    # dimensions from that user's closest prior record using the manually supplied
    # sleep/step/sedentary values. The classifier's fitted median imputer handles
    # any dimensions still unavailable.
    query_features = {name: value for name, value in manual_values.items() if value is not None}
    inferred_count = 0
    if query_features:
        history_rows = conn.execute(
            f"SELECT {', '.join(FATIGUE_FEATURES)} FROM health_records WHERE user_id = ? ORDER BY record_date DESC, id DESC LIMIT 180",
            (user_id,),
        ).fetchall()
        scales = {'sleep_duration_min': 240.0, 'total_steps': 10000.0, 'sedentary_minutes': 400.0}
        candidates = []
        for history in history_rows:
            shared = [name for name in query_features if history[name] is not None]
            if not shared:
                continue
            distance = sum(((float(query_features[name]) - float(history[name])) / scales[name]) ** 2 for name in shared) / len(shared)
            candidates.append((distance, history))
        if candidates:
            _, nearest = min(candidates, key=lambda item: item[0])
            for name in FATIGUE_FEATURES:
                if features[name] is None and nearest[name] is not None:
                    features[name] = nearest[name]
                    sources[name] = 'similar prior health record'
                    inferred_count += 1

    prediction = predict_wearable_fatigue(features, sources, record_date)
    prediction['features_available'] = len(observed_features)
    prediction['available_features'] = sorted(observed_features)
    prediction['features_directly_observed'] = len(observed_features)
    prediction['features_inferred_from_history'] = inferred_count
    prediction['features_remaining_median_imputed'] = max(0, len(FATIGUE_FEATURES) - len(observed_features) - inferred_count)
    if query_features:
        prediction['message'] = (
            'Experimental estimate from the trained wearable-feature model. ' +
            (f'{inferred_count} missing features were filled from your closest prior health record; ' if inferred_count else '') +
            f'{prediction["features_remaining_median_imputed"]} remaining features were median-imputed.'
        )
    return prediction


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


def validate_academic_event(data, default_type='class'):
    title = str(data.get('title') or '').strip()[:180]
    event_type = str(data.get('event_type') or default_type).strip().lower()
    allowed = {'class', 'internal_assessment', 'semester_exam', 'exam', 'assignment_deadline',
               'project_deadline', 'deadline', 'holiday', 'other'}
    if not title or event_type not in allowed:
        raise ValueError('Enter an event title and a supported academic event type.')
    def time_value(name):
        value = data.get(name)
        if value in (None, ''):
            return None
        try:
            return datetime.strptime(str(value), '%H:%M').strftime('%H:%M')
        except ValueError:
            raise ValueError('Event times must use HH:MM 24-hour format.')
    start_time, end_time = time_value('start_time'), time_value('end_time')
    if (start_time is None) != (end_time is None) or (start_time and start_time >= end_time):
        raise ValueError('Enter a valid start time and later end time, or leave both blank.')
    raw_day = data.get('day_of_week')
    day_of_week = None if raw_day in (None, '') else int(raw_day)
    if day_of_week is not None and day_of_week not in range(7):
        raise ValueError('Choose a weekday from Monday (0) through Sunday (6).')
    event_date = data.get('event_date') or None
    if event_date:
        try:
            event_date = datetime.strptime(str(event_date), '%Y-%m-%d').date().isoformat()
        except ValueError:
            raise ValueError('Event date must use YYYY-MM-DD format.')
    if event_type == 'class' and day_of_week is None and event_date is None:
        raise ValueError('A class needs a recurring weekday or a one-off date.')
    if event_type != 'class' and event_date is None:
        raise ValueError('A calendar event needs a date.')
    return {
        'title': title,
        'subject': str(data.get('subject') or '').strip()[:120] or None,
        'event_type': event_type,
        'day_of_week': day_of_week,
        'start_time': start_time,
        'end_time': end_time,
        'event_date': event_date,
    }


def quiz_difficulty_level(value):
    """Map the chosen quiz difficulty onto the score model's 1–5 feature."""
    return {'easy': 1.0, 'medium': 3.0, 'hard': 5.0}.get(str(value or '').lower(), 3.0)


def update_upload_job(job_id, **changes):
    with upload_jobs_lock:
        upload_jobs.setdefault(job_id, {}).update(changes)


def process_study_pdf(job_id, user_id, temp_path, display_name, clean_name):
    stored_filename = None
    indexed = False
    record_created = False
    try:
        update_upload_job(job_id, stage='Extracting PDF text', progress=0.12)
        chunks = []
        classification = {'subject': 'Unclassified', 'confidence': 0.0}
        try:
            chunks = extract_pdf_chunks(temp_path)
            if chunks:
                extracted_text = '\n'.join(item['text'] for item in chunks)
                update_upload_job(job_id, stage='Classifying subject with Gemini', progress=0.32)
                classification = classify_document(extracted_text)
        except Exception:
            chunks = []
        subject_event = upload_subject_events[job_id]
        update_upload_job(job_id, status='awaiting_subject', stage='Confirm the subject folder', progress=0.38,
                          suggested_subject=classification['subject'], subject_confidence=classification.get('confidence'))
        if not subject_event.wait(timeout=1800):
            raise TimeoutError('Subject confirmation timed out. Upload the PDF again to continue.')
        with upload_jobs_lock:
            decision = upload_jobs[job_id].get('subject_decision')
        if decision == 'cancel':
            update_upload_job(job_id, status='cancelled', stage='Upload cancelled', progress=1.0)
            return
        subject = str(decision or '').strip()[:100]
        if not subject:
            raise ValueError('Enter a subject name to continue.')
        subject_slug = secure_filename(subject.lower().replace(' ', '-')) or 'unclassified'
        relative_dir = os.path.join(str(user_id), subject_slug)
        subject_dir = os.path.join(app.config['UPLOAD_FOLDER'], relative_dir)
        os.makedirs(subject_dir, exist_ok=True)
        stored_filename = os.path.join(relative_dir, f"{job_id}_{clean_name}").replace('\\', '/')
        save_path = syllabus_path(stored_filename)
        os.replace(temp_path, save_path)

        conn = get_db()
        try:
            conn.execute(
                'INSERT INTO syllabuses (user_id, filename, display_name, category, subject, subject_slug) VALUES (?, ?, ?, ?, ?, ?)',
                (user_id, stored_filename, display_name, 'study_pdf', subject, subject_slug)
            )
            conn.commit()
            record_created = True
        finally:
            conn.close()

        if chunks:
            update_upload_job(job_id, stage=f'Saved in {subject}; indexing {len(chunks)} chunks', progress=0.58,
                              subject=subject, chunk_count=len(chunks))
            def report_embedding_progress(done, total):
                update_upload_job(job_id, stage=f'Indexing PDF chunks ({done}/{total})',
                                  progress=0.58 + (0.34 * done / max(1, total)))

            indexed_chunks = index_document(user_id, stored_filename, subject, chunks,
                                            progress_callback=report_embedding_progress)
            indexed = True
        else:
            indexed_chunks = 0

        update_upload_job(job_id, status='completed', stage='Ready in subject folder', progress=1.0,
                          filename=stored_filename, subject=subject, chunk_count=indexed_chunks)
    except Exception as exc:
        if indexed and stored_filename:
            try:
                delete_indexed_document(user_id, stored_filename)
            except Exception:
                pass
        if stored_filename and not record_created:
            try:
                os.remove(syllabus_path(stored_filename))
            except OSError:
                pass
        update_upload_job(job_id, status='failed', stage='Upload failed', error=str(exc), progress=1.0)
    finally:
        upload_subject_events.pop(job_id, None)
        if os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass


def get_indexed_passages(user_id, rows, query, limit):
    """Backfill legacy uploaded PDFs once, then retrieve their persisted vectors."""
    filenames = [row['filename'] for row in rows]
    for row in rows:
        if indexed_chunk_count(user_id, row['filename']) == 0:
            chunks = extract_pdf_chunks(syllabus_path(row['filename']))
            if chunks:
                index_document(user_id, row['filename'], row['subject'] or 'Subject pending', chunks)
    return retrieve_indexed_chunks(user_id, filenames, query, limit=limit)

# ── Auth Endpoints ─────────────────────────────────────────────────
@app.route('/register', methods=['POST'])
def register():
    data = request.form if request.form else (request.json or {})
    student_id = data.get('student_id')
    password = data.get('password')
    confirm_password = data.get('confirm_password')

    if not student_id or not password:
        return jsonify({'error': 'Student ID and password are required'}), 400

    if confirm_password and password != confirm_password:
        return jsonify({'error': 'Passwords do not match'}), 400

    conn = get_db()
    existing = conn.execute('SELECT id FROM users WHERE student_id = ?', (student_id,)).fetchone()
    if existing:
        conn.close()
        return jsonify({'error': 'Student ID already registered'}), 400

    hashed = hash_password(password)
    cur = conn.cursor()
    cur.execute('''
        INSERT INTO users (student_id, password_hash, home_location, college_location, commute_tracking_opt_in) 
        VALUES (?, ?, NULL, NULL, 0)
    ''', (student_id, hashed))
    new_user_id = cur.lastrowid

    conn.commit()
    conn.close()

    session['user_id'] = new_user_id
    session['student_id'] = student_id
    return jsonify({'success': True, 'student_id': student_id, 'message': 'Registration successful'})

@app.route('/login', methods=['POST'])
def login():
    data = request.form if request.form else (request.json or {})
    student_id = data.get('student_id')
    password = data.get('password')

    if not student_id or not password:
        return jsonify({'error': 'Student ID and password are required'}), 400

    conn = get_db()
    user = conn.execute('SELECT * FROM users WHERE student_id = ?', (student_id,)).fetchone()

    if not user or not check_password(password, user['password_hash']):
        conn.close()
        return jsonify({'error': 'Invalid student ID or password'}), 401

    if is_legacy_password_hash(user['password_hash']):
        upgraded_hash = hash_password(password)
        conn.execute('UPDATE users SET password_hash = ? WHERE id = ?', (upgraded_hash, user['id']))
        conn.commit()
    conn.close()

    session['user_id'] = user['id']
    session['student_id'] = user['student_id']
    return jsonify({'success': True, 'student_id': user['student_id'], 'message': 'Login successful'})

@app.route('/logout', methods=['GET', 'POST'])
def logout():
    session.clear()
    return jsonify({'success': True, 'message': 'Logged out successfully'})

@app.route('/api/me', methods=['GET'])
def me():
    user = get_current_user()
    if not user:
        return jsonify({'authenticated': False})
    return jsonify({
        'authenticated': True,
        'student_id': user['student_id'],
        'id': user['id'],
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
    })

# ── Dashboard & Meta Endpoints ─────────────────────────────────────
@app.route('/api/dashboard-meta', methods=['GET'])
def dashboard_meta():
    user = get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401

    conn = get_db()
    # 1. Fetch academic events & compute workload
    events_list = load_academic_events(conn, user['id'])

    # 2. Fetch latest commute record
    commute = conn.execute(
        'SELECT * FROM commute_records WHERE user_id = ? ORDER BY id DESC LIMIT 1',
        (user['id'],)
    ).fetchone()
    commute_dict = dict(commute) if commute else {}
    workload = calculate_workload_metrics(
        events_list, commute_duration_min=commute['actual_duration_min'] if commute else None)

    fatigue_estimate = get_fatigue_estimate(conn, user['id'])

    # 5. Study Time Recommendation Engine (PRD Section 6.11)
    recommended_windows = recommend_study_windows(events_list)
    best_time = recommended_windows[0]['start_time'] if recommended_windows else None

    # 6. Count study sessions & progress
    sessions = conn.execute('SELECT * FROM study_sessions WHERE user_id = ?', (user['id'],)).fetchall()
    session_count = len(sessions)
    progress_percentage = min(round((session_count / 14.0) * 100), 100)

    conn.close()

    return jsonify({
        'student_id': user['student_id'],
        'best_time': best_time,
        'log_count': session_count,
        'progress_percentage': progress_percentage,
        'fatigue_estimate': fatigue_estimate,
        'workload_metrics': workload,
        'commute_status': commute_dict,
        'recommended_windows': recommended_windows[:4]
    })

@app.route('/api/dashboard-stats', methods=['GET'])
def dashboard_stats():
    user = get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401

    raw_limit = str(request.args.get('limit', '7')).strip().lower()
    conn = get_db()
    if raw_limit == 'all':
        quizzes = conn.execute(
            'SELECT id, score, topic, subject, difficulty, is_delayed_retention, created_at FROM quiz_attempts WHERE user_id = ? ORDER BY id DESC',
            (user['id'],)
        ).fetchall()
    else:
        try:
            limit_val = max(1, min(500, int(raw_limit)))
        except (TypeError, ValueError):
            limit_val = 7
        quizzes = conn.execute(
            'SELECT id, score, topic, subject, difficulty, is_delayed_retention, created_at FROM quiz_attempts WHERE user_id = ? ORDER BY id DESC LIMIT ?',
            (user['id'], limit_val)
        ).fetchall()
    conn.close()

    quizzes = list(reversed(quizzes))
    if not quizzes:
        return jsonify({'labels': [], 'scores': [], 'attempts': []})

    return jsonify({
        'labels': [f"{q['subject'] or 'Unclassified'} · {q['topic']}" for q in quizzes],
        'scores': [round(float(q['score']), 1) for q in quizzes],
        'attempts': [{
            'id': q['id'],
            'subject': q['subject'],
            'topic': q['topic'],
            'score': round(float(q['score']), 1),
            'difficulty': q['difficulty'],
            'is_delayed_retention': bool(q['is_delayed_retention']),
            'created_at': q['created_at'],
        } for q in quizzes],
    })


@app.route('/api/quiz-history', methods=['GET'])
def quiz_history():
    user = get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401

    subject_filter = str(request.args.get('subject') or '').strip()
    quiz_type = str(request.args.get('type') or 'all').strip().lower()
    raw_limit = str(request.args.get('limit') or 'all').strip().lower()

    where_clauses = ['qa.user_id = ?']
    params = [user['id']]
    if subject_filter:
        where_clauses.append('qa.subject = ?')
        params.append(subject_filter)
    if quiz_type == 'delayed':
        where_clauses.append('COALESCE(qa.is_delayed_retention, 0) = 1')
    elif quiz_type == 'immediate':
        where_clauses.append('COALESCE(qa.is_delayed_retention, 0) = 0')

    limit_sql = ''
    if raw_limit != 'all':
        try:
            limit_val = max(1, min(1000, int(raw_limit)))
            limit_sql = ' LIMIT ?'
            params.append(limit_val)
        except (TypeError, ValueError):
            pass

    sql = f'''
        SELECT qa.id, qa.subject, qa.topic, qa.score, qa.difficulty, qa.total_questions,
               qa.is_delayed_retention, qa.delayed_schedule_id, qa.delay_interval_days,
               qa.initial_score, qa.linked_study_id, qa.perceived_difficulty, qa.created_at,
               COUNT(qq.id) AS stored_question_count
        FROM quiz_attempts qa
        LEFT JOIN quiz_questions qq ON qq.quiz_attempt_id = qa.id
        WHERE {' AND '.join(where_clauses)}
        GROUP BY qa.id
        ORDER BY qa.id DESC{limit_sql}
    '''

    conn = get_db()
    rows = conn.execute(sql, tuple(params)).fetchall()
    conn.close()

    items = [{
        'id': row['id'],
        'subject': row['subject'],
        'topic': row['topic'],
        'score': round(float(row['score']), 1),
        'difficulty': row['difficulty'],
        'total_questions': int(row['total_questions']),
        'question_count': int(row['stored_question_count']) if row['stored_question_count'] else int(row['total_questions']),
        'stored_question_count': int(row['stored_question_count'] or 0),
        'is_delayed_retention': bool(row['is_delayed_retention']),
        'delayed_schedule_id': row['delayed_schedule_id'],
        'delay_interval_days': row['delay_interval_days'],
        'initial_score': row['initial_score'],
        'linked_study_id': row['linked_study_id'],
        'perceived_difficulty': row['perceived_difficulty'],
        'created_at': row['created_at'],
    } for row in rows]

    return jsonify({
        'attempts': items,
        'history': items,
        'total': len(items),
        'subjects': sorted({item['subject'] for item in items if item['subject']}),
    })

# ── Timetable & Academic Calendar Ingestion (PRD Section 6.3 & 6.4) ─
@app.route('/api/academic-events', methods=['GET', 'POST'])
def manage_academic_events():
    user = get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401

    conn = get_db()
    if request.method == 'POST':
        data = request.json or {}
        try:
            event = validate_academic_event(data)
            cur = conn.execute('''
                INSERT INTO academic_events
                    (user_id, title, subject, event_type, day_of_week, start_time, end_time, event_date, is_confirmed)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)
            ''', (user['id'], event['title'], event['subject'], event['event_type'], event['day_of_week'],
                  event['start_time'], event['end_time'], event['event_date']))
            conn.commit()
            return jsonify({'success': True, 'event_id': cur.lastrowid, 'message': 'Academic event saved and included in workload.'})
        except (ValueError, TypeError) as exc:
            conn.rollback()
            return jsonify({'error': str(exc) or 'Invalid academic event.'}), 400
        finally:
            conn.close()

    events = load_academic_events(conn, user['id'])
    conn.close()
    return jsonify({'events': events})


@app.route('/api/academic-events/<int:event_id>', methods=['PUT', 'DELETE'])
def update_academic_event(event_id):
    user = get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401
    conn = get_db()
    existing = conn.execute('SELECT * FROM academic_events WHERE id = ? AND user_id = ?',
                            (event_id, user['id'])).fetchone()
    if not existing:
        conn.close()
        return jsonify({'error': 'Academic event not found.'}), 404
    if request.method == 'DELETE':
        conn.execute('DELETE FROM academic_events WHERE id = ? AND user_id = ?', (event_id, user['id']))
        conn.commit()
        conn.close()
        return jsonify({'success': True, 'message': 'Event removed; workload has been recalculated.'})
    try:
        event = validate_academic_event(request.json or {}, existing['event_type'])
        schedule = None
        if existing['schedule_id']:
            schedule = conn.execute('SELECT is_active FROM academic_schedules WHERE id = ? AND user_id = ?',
                                    (existing['schedule_id'], user['id'])).fetchone()
        confirmed = 1 if schedule and schedule['is_active'] else (int(existing['is_confirmed']) if schedule else 1)
        if confirmed and schedule:
            peers = [dict(row) for row in conn.execute(
                'SELECT * FROM academic_events WHERE user_id = ? AND schedule_id = ? AND schedule_variant = ? AND id != ? AND is_confirmed = 1',
                (user['id'], existing['schedule_id'], existing['schedule_variant'], event_id)
            ).fetchall()]
            candidate = {**dict(existing), **event, 'schedule_variant': existing['schedule_variant']}
            issues = schedule_conflicts([*peers, candidate])
            if issues:
                conn.rollback()
                return jsonify({'error': 'This change conflicts with another period. Resolve the overlap before saving.',
                                'issues': issues}), 400
        conn.execute('''
            UPDATE academic_events SET title = ?, subject = ?, event_type = ?, day_of_week = ?,
                start_time = ?, end_time = ?, event_date = ?, is_confirmed = ?
            WHERE id = ? AND user_id = ?
        ''', (event['title'], event['subject'], event['event_type'], event['day_of_week'],
              event['start_time'], event['end_time'], event['event_date'], confirmed, event_id, user['id']))
        conn.commit()
        return jsonify({'success': True, 'message': 'Event updated; workload has been recalculated.'})
    except (ValueError, TypeError) as exc:
        conn.rollback()
        return jsonify({'error': str(exc) or 'Invalid academic event.'}), 400
    finally:
        conn.close()

@app.route('/api/upload-schedule', methods=['POST'])
def upload_schedule():
    """Upload a PDF/image, extract schedule rows, and save them as unconfirmed drafts."""
    user = get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401

    if 'file' not in request.files:
        return jsonify({'error': 'No file part in request'}), 400

    file = request.files['file']
    category = request.form.get('category', 'timetable').strip().lower()
    clean_name = secure_filename(file.filename or '')
    extension = os.path.splitext(clean_name)[1].lower()
    allowed = {'.pdf': 'application/pdf', '.png': 'image/png', '.jpg': 'image/jpeg',
               '.jpeg': 'image/jpeg', '.webp': 'image/webp'}
    if category not in ('timetable', 'calendar') or not clean_name or extension not in allowed:
        return jsonify({'error': 'Upload a timetable or calendar as PDF, PNG, JPG, JPEG, or WEBP.'}), 400
    if request.content_length and request.content_length > 26 * 1024 * 1024:
        return jsonify({'error': 'The schedule file must be 25 MB or smaller.'}), 413
    stored_name = f"schedules/{user['id']}/{uuid.uuid4().hex}_{clean_name}"
    save_path = syllabus_path(stored_name)
    os.makedirs(os.path.dirname(save_path), exist_ok=True)
    file.save(save_path)
    conn = get_db()
    schedule_id = None
    try:
        extracted = extract_schedule(save_path, allowed[extension], category)
        requested_from = request.form.get('effective_from') or extracted.get('effective_from')
        requested_to = request.form.get('effective_to') or extracted.get('effective_to')
        for value in (requested_from, requested_to):
            if value:
                datetime.strptime(value, '%Y-%m-%d')
        cur = conn.execute('''
            INSERT INTO academic_schedules
                (user_id, title, category, filename, effective_from, effective_to, is_active)
            VALUES (?, ?, ?, ?, ?, ?, 0)
        ''', (user['id'], request.form.get('title') or extracted['title'], category,
              stored_name, requested_from, requested_to))
        schedule_id = cur.lastrowid
        variants = extracted['variants']
        for variant in variants:
            for event in variant['events']:
                conn.execute('''
                    INSERT INTO academic_events
                        (user_id, title, subject, event_type, day_of_week, start_time, end_time, event_date,
                         is_confirmed, source_doc, schedule_id, schedule_variant, source_page,
                         extraction_confidence, extraction_notes)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?)
                ''', (user['id'], event['title'], event['subject'], event['event_type'], event['day_of_week'],
                      event['start_time'], event['end_time'], event['event_date'], stored_name, schedule_id,
                      event['schedule_variant'], event['source_page'], event['extraction_confidence'],
                      event['extraction_notes']))
        conn.commit()
        return jsonify({'success': True, 'schedule_id': schedule_id, 'title': extracted['title'],
                        'category': category, 'filename': stored_name, 'variants': variants,
                        'warnings': extracted['warnings'],
                        'message': f"Extracted {sum(len(v['events']) for v in variants)} draft records. Review and confirm before they affect workload."})
    except (ValueError, RuntimeError) as exc:
        conn.rollback()
        if schedule_id:
            conn.execute('DELETE FROM academic_schedules WHERE id = ? AND user_id = ?', (schedule_id, user['id']))
            conn.commit()
        try:
            os.remove(save_path)
        except OSError:
            pass
        return jsonify({'error': str(exc)}), 400
    except Exception:
        conn.rollback()
        if schedule_id:
            conn.execute('DELETE FROM academic_schedules WHERE id = ? AND user_id = ?', (schedule_id, user['id']))
            conn.commit()
        try:
            os.remove(save_path)
        except OSError:
            pass
        raise
    finally:
        conn.close()


@app.route('/api/academic-schedules', methods=['GET'])
def list_academic_schedules():
    user = get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401
    conn = get_db()
    schedules = [dict(row) for row in conn.execute(
        'SELECT * FROM academic_schedules WHERE user_id = ? ORDER BY id DESC', (user['id'],)
    ).fetchall()]
    for schedule in schedules:
        schedule['events'] = [dict(row) for row in conn.execute(
            'SELECT * FROM academic_events WHERE user_id = ? AND schedule_id = ? ORDER BY schedule_variant, day_of_week, start_time, event_date, id',
            (user['id'], schedule['id'])
        ).fetchall()]
        schedule['variants'] = sorted({row['schedule_variant'] or 'default' for row in schedule['events']})
        active_rows = [row for row in schedule['events'] if row['is_confirmed']]
        schedule['active_variant'] = active_rows[0]['schedule_variant'] if active_rows else None
    events = load_academic_events(conn, user['id'])
    conn.close()
    return jsonify({'schedules': schedules, 'events': events})


@app.route('/api/academic-schedules/<int:schedule_id>/events', methods=['POST'])
def add_schedule_event(schedule_id):
    user = get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401
    conn = get_db()
    schedule = conn.execute('SELECT * FROM academic_schedules WHERE id = ? AND user_id = ?',
                            (schedule_id, user['id'])).fetchone()
    if not schedule:
        conn.close()
        return jsonify({'error': 'Schedule source not found.'}), 404
    try:
        event = validate_academic_event(request.json or {}, 'class' if schedule['category'] == 'timetable' else 'other')
        active_row = conn.execute('SELECT schedule_variant FROM academic_events WHERE schedule_id = ? AND is_confirmed = 1 LIMIT 1',
                                  (schedule_id,)).fetchone()
        active_variant = active_row['schedule_variant'] if active_row else None
        variant = str((request.json or {}).get('variant') or active_variant or 'default')[:100]
        confirmed = bool(schedule['is_active'] and (variant == active_variant or active_variant is None))
        if confirmed:
            peers = [dict(row) for row in conn.execute(
                'SELECT * FROM academic_events WHERE user_id = ? AND schedule_id = ? AND schedule_variant = ? AND is_confirmed = 1',
                (user['id'], schedule_id, variant)
            ).fetchall()]
            candidate = {**event, 'schedule_variant': variant, 'is_confirmed': 1}
            issues = schedule_conflicts([*peers, candidate])
            if issues:
                conn.rollback()
                return jsonify({
                    'error': 'This period conflicts with another period in the active schedule. Resolve the overlap before saving.',
                    'issues': issues,
                }), 400
        cur = conn.execute('''
            INSERT INTO academic_events
                (user_id, title, subject, event_type, day_of_week, start_time, end_time, event_date,
                 is_confirmed, source_doc, schedule_id, schedule_variant, extraction_confidence, extraction_notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1.0, 'Student added')
        ''', (user['id'], event['title'], event['subject'], event['event_type'], event['day_of_week'],
              event['start_time'], event['end_time'], event['event_date'], int(confirmed), schedule['filename'],
              schedule_id, variant))
        conn.commit()
        return jsonify({'success': True, 'event_id': cur.lastrowid,
                        'message': 'Period added. Confirm the schedule before it affects workload.' if not confirmed else 'Period added to the active schedule.'})
    except (ValueError, TypeError) as exc:
        conn.rollback()
        return jsonify({'error': str(exc) or 'Invalid schedule event.'}), 400
    finally:
        conn.close()


@app.route('/api/academic-schedules/<int:schedule_id>', methods=['PUT', 'DELETE'])
def update_academic_schedule(schedule_id):
    user = get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401
    conn = get_db()
    schedule = conn.execute('SELECT * FROM academic_schedules WHERE id = ? AND user_id = ?',
                            (schedule_id, user['id'])).fetchone()
    if not schedule:
        conn.close()
        return jsonify({'error': 'Schedule source not found.'}), 404
    if request.method == 'PUT':
        data = request.json or {}
        title = str(data.get('title') or schedule['title']).strip()[:180]
        valid_from = data.get('effective_from') or None
        valid_to = data.get('effective_to') or None
        try:
            if valid_from:
                datetime.strptime(valid_from, '%Y-%m-%d')
            if valid_to:
                datetime.strptime(valid_to, '%Y-%m-%d')
            if valid_from and valid_to and valid_from > valid_to:
                raise ValueError('Start date must be before end date.')
            conn.execute('UPDATE academic_schedules SET title = ?, effective_from = ?, effective_to = ? WHERE id = ? AND user_id = ?',
                         (title, valid_from, valid_to, schedule_id, user['id']))
            conn.commit()
            return jsonify({'success': True, 'message': 'Schedule details saved.'})
        except ValueError as exc:
            conn.rollback()
            return jsonify({'error': str(exc)}), 400
        finally:
            conn.close()
    conn.execute('DELETE FROM academic_events WHERE user_id = ? AND schedule_id = ?', (user['id'], schedule_id))
    conn.execute('DELETE FROM academic_schedules WHERE id = ? AND user_id = ?', (schedule_id, user['id']))
    conn.commit()
    conn.close()
    try:
        os.remove(syllabus_path(schedule['filename']))
    except OSError:
        pass
    return jsonify({'success': True, 'message': 'Schedule removed and workload recalculated.'})


@app.route('/api/academic-schedules/<int:schedule_id>/confirm', methods=['POST'])
def confirm_academic_schedule(schedule_id):
    user = get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401
    data = request.json or {}
    variant = str(data.get('variant') or '').strip()
    conn = get_db()
    schedule = conn.execute('SELECT * FROM academic_schedules WHERE id = ? AND user_id = ?',
                            (schedule_id, user['id'])).fetchone()
    if not schedule:
        conn.close()
        return jsonify({'error': 'Schedule source not found.'}), 404
    drafts = [dict(row) for row in conn.execute(
        'SELECT * FROM academic_events WHERE user_id = ? AND schedule_id = ? AND schedule_variant = ?',
        (user['id'], schedule_id, variant)
    ).fetchall()]
    if not drafts:
        conn.close()
        return jsonify({'error': 'Choose a timetable variant containing extracted rows.'}), 400
    issues = schedule_conflicts(drafts)
    if issues:
        conn.close()
        return jsonify({'error': 'Correct missing or overlapping periods before confirming.', 'issues': issues}), 400
    conn.execute('''
        UPDATE academic_events SET is_confirmed = 0
        WHERE user_id = ? AND schedule_id = ?
    ''', (user['id'], schedule_id))
    conn.execute('''
        UPDATE academic_schedules SET is_active = 0
        WHERE user_id = ? AND category = ?
    ''', (user['id'], schedule['category']))
    conn.execute('''
        UPDATE academic_events SET is_confirmed = 0
        WHERE user_id = ? AND schedule_id IN (
            SELECT id FROM academic_schedules WHERE user_id = ? AND category = ?
        )
    ''', (user['id'], user['id'], schedule['category']))
    conn.execute('UPDATE academic_schedules SET is_active = 1 WHERE id = ? AND user_id = ?',
                 (schedule_id, user['id']))
    conn.execute('''UPDATE academic_events SET is_confirmed = 1
                    WHERE user_id = ? AND schedule_id = ? AND schedule_variant = ?''',
                 (user['id'], schedule_id, variant))
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'message': 'Selected schedule confirmed. Workload and study availability now use these periods.'})

# ── Commute Tracking (PRD Section 6.5) ─────────────────────────────
@app.route('/api/commute', methods=['GET', 'POST'])
def commute_api():
    user = get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401

    conn = get_db()
    if request.method == 'POST':
        data = request.json or {}
        direction = str(data.get('direction') or 'home_to_college').strip()
        trip_date = str(data.get('trip_date') or date.today().isoformat()).strip()
        departure_time = data.get('departure_time') or None
        if direction not in ('home_to_college', 'college_to_home'):
            conn.close()
            return jsonify({'error': 'Choose a valid commute direction.'}), 400
        try:
            datetime.strptime(trip_date, '%Y-%m-%d')
        except ValueError:
            conn.close()
            return jsonify({'error': 'Trip date must use YYYY-MM-DD format.'}), 400
        try:
            expected = float(data.get('expected_duration_min'))
            actual = float(data.get('actual_duration_min'))
            if not (0 < expected <= 480 and 0 < actual <= 480):
                raise ValueError()
        except (TypeError, ValueError):
            conn.close()
            return jsonify({'error': 'Enter the actual expected and observed commute durations in minutes.'}), 400
        deviation = round(actual - expected, 1)

        conn.execute('''
            INSERT INTO commute_records (
                user_id, trip_date, direction, expected_duration_min, actual_duration_min,
                deviation_min, departure_time, provider
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'manual')
        ''', (user['id'], trip_date, direction, expected, actual, deviation, departure_time))
        conn.commit()
        conn.close()
        return jsonify({'success': True, 'message': 'Commute record added', 'deviation_min': deviation})

    records = conn.execute('SELECT * FROM commute_records WHERE user_id = ? ORDER BY id DESC LIMIT 10', (user['id'],)).fetchall()
    conn.close()
    return jsonify({'records': [dict(r) for r in records]})

# ── Study Sessions (In-App Study Capture - PRD Section 6.7) ─────────
@app.route('/api/study-sessions', methods=['GET', 'POST'])
def study_sessions_api():
    user = get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401

    conn = get_db()
    if request.method == 'POST':
        data = request.form if request.form else (request.json or {})
        try:
            values = parse_study_session(data)
            session_id = insert_study_session(conn, user['id'], values)
            conn.commit()
            return jsonify({'success': True, 'session_id': session_id, 'message': 'Study session logged'})
        except ValueError as exc:
            conn.rollback()
            return jsonify({'error': str(exc)}), 400
        finally:
            conn.close()

    sessions = conn.execute('SELECT * FROM study_sessions WHERE user_id = ? ORDER BY id DESC LIMIT 15', (user['id'],)).fetchall()
    conn.close()
    return jsonify({'sessions': [dict(s) for s in sessions]})

# ── What-If Simulator (PRD Section 6.13) ───────────────────────────
@app.route('/api/predict-instant', methods=['POST'])
def predict_instant():
    user = get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401
    data = request.json or {}
    subject = str(data.get('subject') or '').strip()
    if not subject:
        return jsonify({'error': 'Choose a subject for its personalized score model.'}), 400
    conn = get_db()
    attempts = [dict(r) for r in conn.execute(
        'SELECT id, topic, created_at, score, feature_snapshot FROM quiz_attempts WHERE user_id = ? AND subject = ? AND linked_study_id IS NOT NULL AND COALESCE(is_delayed_retention, 0) = 0 ORDER BY id',
        (user['id'], subject)
    ).fetchall()]
    latest_session = conn.execute('''
        SELECT * FROM study_sessions WHERE user_id = ? AND subject = ? ORDER BY id DESC LIMIT 1
    ''', (user['id'], subject)).fetchone()
    fatigue_estimate = get_fatigue_estimate(conn, user['id'])
    events = load_academic_events(conn, user['id'])
    commute = conn.execute('SELECT deviation_min FROM commute_records WHERE user_id = ? ORDER BY id DESC LIMIT 1', (user['id'],)).fetchone()
    prior_difficulty = conn.execute('SELECT AVG(perceived_difficulty) AS value FROM quiz_attempts WHERE user_id = ? AND subject = ? AND perceived_difficulty IS NOT NULL AND COALESCE(is_delayed_retention, 0) = 0', (user['id'], subject)).fetchone()['value']
    calibration = conn.execute('''
        SELECT COUNT(*) AS n, AVG(prediction_error) AS mean_error
        FROM score_predictions WHERE user_id = ? AND subject = ? AND actual_score IS NOT NULL
    ''', (user['id'], subject)).fetchone()
    calibration_samples = int(calibration['n'] or 0)
    # prediction_error is predicted - actual; subtract its historical mean to
    # correct a consistent over- or under-estimate for this student and subject.
    calibration_bias = -float(calibration['mean_error'] or 0.0)
    conn.close()
    if not latest_session:
        return jsonify({'status': 'insufficient_data', 'score': None, 'training_samples': len(attempts),
                        'minimum_samples': 10, 'message': 'Log a study session for this subject before running a scenario.'})
    scenario = json.loads(data.get('feature_snapshot') or '{}') if isinstance(data.get('feature_snapshot'), str) else (data.get('feature_snapshot') or {})
    try:
        raw_duration = data.get('study_duration')
        duration = float(raw_duration) if raw_duration not in (None, '') else float(latest_session['duration_min']) / 60.0
        raw_difficulty = data.get('subject_difficulty')
        if raw_difficulty in (None, ''):
            raw_difficulty = latest_session['subject_difficulty']
        difficulty_value = 3.0 if raw_difficulty in (None, '') else float(raw_difficulty)
        study_hour = int(data.get('study_hour', datetime.now().hour))
    except (TypeError, ValueError):
        return jsonify({'error': 'Invalid study duration, study hour, or subject difficulty.'}), 400
    scenario.update({'study_duration_hrs': duration,
                     'study_hour': study_hour,
                     'subject_difficulty': difficulty_value})
    scenario.setdefault('sleep_hours', latest_session['sleep_hours'])
    scenario.setdefault('sleep_quality', latest_session['sleep_quality'])
    scenario.setdefault('readiness_score', (100.0 * (4 - fatigue_estimate['fatigue_code']) / 4
                                           if fatigue_estimate.get('fatigue_code') is not None else None))
    scenario.setdefault('workload_score', calculate_workload_metrics(events)['workload_score'])
    scenario.setdefault('commute_deviation', commute['deviation_min'] if commute else None)
    previous_scores = [float(a['score']) for a in attempts]
    scenario.setdefault('prior_subject_score', sum(previous_scores) / len(previous_scores) if previous_scores else None)
    scenario.setdefault('prior_perceived_difficulty', float(prior_difficulty) if prior_difficulty is not None else None)
    result = predict_subject_score(attempts, scenario, calibration_bias, calibration_samples)
    try:
        from ml_registry import record_model_run
        reg_status = 'active' if result.get('status') == 'personalized_subject_model' else 'insufficient_data'
        record_model_run(
            user_id=user['id'],
            model_type='next_quiz_score',
            subject=subject,
            model_name=result.get('model_name') or 'Ridge',
            version=result.get('model_version') or 'v1',
            feature_schema_version=result.get('feature_schema_version') or 'v1',
            training_samples=result.get('training_samples', len(attempts)),
            training_cutoff=result.get('training_cutoff'),
            metrics=result.get('evaluation_metrics'),
            baseline_metrics=result.get('baseline_metrics'),
            hyperparameters=result.get('hyperparameters'),
            status=reg_status,
            notes=result.get('message') or result.get('model_description'),
        )
    except Exception as exc:
        app.logger.debug('Skipping model_registry logging in predict_instant: %s', exc)
    prediction_id = None
    if data.get('record_prediction') and result.get('status') == 'personalized_subject_model':
        conn = get_db()
        cur = conn.execute('''
            INSERT INTO score_predictions
                (user_id, subject, predicted_score, raw_predicted_score, bias_correction,
                 training_samples, scenario_snapshot, model_name)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (user['id'], subject, result['score'], result['raw_score'], result['bias_correction'],
              result['training_samples'], json.dumps(scenario),
              result.get('model_name') or 'Ridge-per-student-subject-v1'))
        prediction_id = cur.lastrowid
        conn.commit()
        conn.close()
    return jsonify({
        **result, 'subject': subject, 'scenario': scenario,
        'model': result.get('model', 'Per-student, per-subject Ridge regression'),
        'retrain_policy': result.get('retrain_policy', 'Refit automatically on each request from all linked quiz attempts for this subject.'),
        'prediction_id': prediction_id,
        'calibration_minimum': SCORE_CALIBRATION_MIN_SAMPLES,
    })


@app.route('/api/retention-scenario', methods=['POST'])
def retention_scenario():
    """Return a transparent, overall study-retention context index for a what-if scenario.

    This composite is not a trained delayed-retention predictor. The PRD's
    delayed-retention target is an actual delayed quiz score, which this app
    does not yet collect in sufficient volume.
    """
    user = get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401
    data = request.json or {}
    try:
        study_hour = int(data.get('study_hour', datetime.now().hour))
        duration_hours = float(data.get('study_duration', 1))
        difficulty = float(data.get('subject_difficulty', 3))
        if not 0 <= study_hour <= 23 or not 0.25 <= duration_hours <= 8 or not 1 <= difficulty <= 5:
            raise ValueError()
        commute_duration = data.get('commute_duration_min')
        commute_duration = None if commute_duration in (None, '') else float(commute_duration)
        if commute_duration is not None and not 0 <= commute_duration <= 600:
            raise ValueError()
    except (TypeError, ValueError):
        return jsonify({'error': 'Use a valid study time, duration, difficulty, and commute duration.'}), 400

    raw_ref_date = data.get('reference_date')
    if raw_ref_date:
        try:
            ref_date = date.fromisoformat(str(raw_ref_date)[:10])
        except ValueError:
            return jsonify({'error': 'reference_date must use YYYY-MM-DD format.'}), 400
    else:
        ref_date = date.today()
    ref_date_iso = ref_date.isoformat()

    conn = get_db()
    events = load_academic_events(conn, user['id'])
    fatigue = get_fatigue_estimate(conn, user['id'])
    commute = conn.execute(
        'SELECT expected_duration_min, actual_duration_min FROM commute_records WHERE user_id = ? ORDER BY id DESC LIMIT 1',
        (user['id'],)
    ).fetchone()
    if commute_duration is None and commute:
        commute_duration = float(commute['actual_duration_min'])
    workload = calculate_workload_metrics(events, reference_date=ref_date, commute_duration_min=commute_duration)
    expected_commute = float(commute['expected_duration_min']) if commute else None
    commute_deviation = commute_duration - expected_commute if commute_duration is not None and expected_commute is not None else None

    # Aggregate only real, trained subject models. Do not make up a score
    # component for subjects that have fewer than the model's minimum history.
    subject_rows = conn.execute(
        'SELECT DISTINCT subject FROM quiz_attempts WHERE user_id = ? AND subject IS NOT NULL AND linked_study_id IS NOT NULL AND COALESCE(is_delayed_retention, 0) = 0',
        (user['id'],)
    ).fetchall()
    subject_forecasts = []
    readiness_score = (100.0 * (4 - fatigue['fatigue_code']) / 4
                       if fatigue.get('fatigue_code') is not None else None)
    for subject_row in subject_rows:
        subject = subject_row['subject']
        attempts = [dict(row) for row in conn.execute(
            'SELECT id, topic, created_at, score, feature_snapshot FROM quiz_attempts WHERE user_id = ? AND subject = ? AND linked_study_id IS NOT NULL AND COALESCE(is_delayed_retention, 0) = 0 ORDER BY id',
            (user['id'], subject)
        ).fetchall()]
        prior_scores = [float(row['score']) for row in attempts if row['score'] is not None]
        prior_difficulty = conn.execute(
            'SELECT AVG(perceived_difficulty) AS value FROM quiz_attempts WHERE user_id = ? AND subject = ? AND perceived_difficulty IS NOT NULL AND COALESCE(is_delayed_retention, 0) = 0',
            (user['id'], subject)
        ).fetchone()['value']
        study_session_row = conn.execute(
            'SELECT sleep_hours, sleep_quality FROM study_sessions WHERE user_id = ? AND subject = ? ORDER BY id DESC LIMIT 1',
            (user['id'], subject)
        ).fetchone()
        calibration = conn.execute('''
            SELECT COUNT(*) AS n, AVG(prediction_error) AS mean_error
            FROM score_predictions WHERE user_id = ? AND subject = ? AND actual_score IS NOT NULL
        ''', (user['id'], subject)).fetchone()
        calibration_samples = int(calibration['n'] or 0)
        calibration_bias = -float(calibration['mean_error'] or 0.0)
        scenario = {
            'study_duration_hrs': duration_hours,
            'study_hour': study_hour,
            'subject_difficulty': difficulty,
            'sleep_hours': study_session_row['sleep_hours'] if study_session_row else None,
            'sleep_quality': study_session_row['sleep_quality'] if study_session_row else None,
            'readiness_score': readiness_score,
            'workload_score': workload['workload_score'],
            'commute_deviation': commute_deviation,
            'prior_subject_score': sum(prior_scores) / len(prior_scores) if prior_scores else None,
            'prior_perceived_difficulty': float(prior_difficulty) if prior_difficulty is not None else None,
        }
        prediction = predict_subject_score(attempts, scenario, calibration_bias, calibration_samples)
        if prediction.get('status') == 'personalized_subject_model':
            subject_forecasts.append({
                'subject': subject,
                'score': prediction['score'],
                'raw_score': prediction.get('raw_score'),
                'bias_correction': prediction.get('bias_correction', 0.0),
                'calibration_applied': prediction.get('calibration_applied', False),
                'training_samples': prediction['training_samples'],
                'prediction_interval': prediction.get('prediction_interval'),
            })

    conn.close()

    # Each component stays visible so the student can see what changed.
    components = {}
    if subject_forecasts:
        components['score_model_context'] = round(sum(item['score'] for item in subject_forecasts) / len(subject_forecasts), 1)
    if readiness_score is not None:
        components['fatigue_readiness'] = round(readiness_score, 1)
    if events:
        components['timetable_availability'] = round(max(0.0, 100.0 - float(workload['workload_score'])), 1)
    available_hours = None
    if commute_duration is not None and events:
        available_hours = round(max(0.0, 16.0 - float(workload['class_hours_day']) - commute_duration / 60.0), 1)
        components['commute_time_availability'] = round(100.0 * available_hours / 16.0, 1)

    retention_index = (round(sum(components.values()) / 4.0, 1)
                       if len(components) == 4 else None)
    available_windows = recommend_study_windows(events)
    start_minute = study_hour * 60
    end_minute = start_minute + duration_hours * 60

    def _event_active_on_ref_date(ev):
        if ev.get('is_confirmed') is not None and not bool(ev.get('is_confirmed')):
            return False
        if str(ev.get('event_type') or '').lower() != 'class':
            return False
        valid_from = ev.get('valid_from')
        valid_to = ev.get('valid_to')
        if valid_from and str(valid_from)[:10] > ref_date_iso:
            return False
        if valid_to and str(valid_to)[:10] < ref_date_iso:
            return False
        event_date = ev.get('event_date')
        if event_date:
            return str(event_date)[:10] == ref_date_iso
        try:
            return int(ev.get('day_of_week')) == ref_date.weekday()
        except (TypeError, ValueError):
            return False

    conflicts = False
    for event in events:
        if not _event_active_on_ref_date(event):
            continue
        if not event.get('start_time') or not event.get('end_time'):
            continue
        try:
            ev_start = int(event['start_time'].split(':')[0]) * 60 + int(event['start_time'].split(':')[1])
            ev_end = int(event['end_time'].split(':')[0]) * 60 + int(event['end_time'].split(':')[1])
        except (TypeError, ValueError, IndexError):
            continue
        if start_minute < ev_end and end_minute > ev_start:
            conflicts = True
            break
    return jsonify({
        'status': 'scenario_index' if retention_index is not None else 'insufficient_data',
        'retention_index': retention_index,
        'index_label': 'Overall retention scenario index',
        'components': components,
        'component_count': len(components),
        'component_total': 4,
        'score_model_subjects': subject_forecasts,
        'fatigue_estimate': fatigue,
        'workload_metrics': workload,
        'commute_duration_min': commute_duration,
        'expected_commute_min': expected_commute,
        'commute_deviation_min': commute_deviation,
        'available_study_hours': available_hours,
        'study_hour': study_hour,
        'study_time_conflict': conflicts,
        'scenario': {'study_hour': study_hour, 'study_duration': duration_hours,
                     'subject_difficulty': difficulty, 'commute_duration_min': commute_duration},
        'method': 'Proposed equal-weight mean of four 0-100 components: mean eligible subject score-model forecasts, inverse wearable fatigue category, inverse recorded timetable workload, and remaining waking-hour capacity after recorded classes and scenario commute. The index is withheld unless all four components are available. These weights are a transparent design choice, not a validated retention model.',
        'warning': 'This is an experimental scenario index, not a delayed-retention score or evidence that changing commute or study time causes better retention. Actual retention prediction requires delayed quiz outcomes.',
        'message': ('All four real-data components are available.' if retention_index is not None
                    else 'The overall index appears when a trained score model, fatigue estimate, saved timetable context, and commute scenario are all available.'),
        'score_model_minimum_samples': 10,
        'recommended_window_count': len(available_windows),
    })


@app.route('/api/score-predictions', methods=['GET'])
def score_predictions_api():
    user = get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401
    subject = str(request.args.get('subject') or '').strip()
    conn = get_db()
    if subject:
        rows = conn.execute('''
            SELECT id, subject, predicted_score, raw_predicted_score, bias_correction,
                   training_samples, actual_score, prediction_error, absolute_error,
                   quiz_attempt_id, created_at, resolved_at
            FROM score_predictions WHERE user_id = ? AND subject = ? ORDER BY id DESC LIMIT 50
        ''', (user['id'], subject)).fetchall()
        metrics = conn.execute('''
            SELECT COUNT(*) AS resolved_count, AVG(absolute_error) AS mae,
                   AVG(prediction_error) AS mean_error
            FROM score_predictions WHERE user_id = ? AND subject = ? AND actual_score IS NOT NULL
        ''', (user['id'], subject)).fetchone()
    else:
        rows = conn.execute('''
            SELECT id, subject, predicted_score, raw_predicted_score, bias_correction,
                   training_samples, actual_score, prediction_error, absolute_error,
                   quiz_attempt_id, created_at, resolved_at
            FROM score_predictions WHERE user_id = ? ORDER BY id DESC LIMIT 50
        ''', (user['id'],)).fetchall()
        metrics = conn.execute('''
            SELECT COUNT(*) AS resolved_count, AVG(absolute_error) AS mae,
                   AVG(prediction_error) AS mean_error
            FROM score_predictions WHERE user_id = ? AND actual_score IS NOT NULL
        ''', (user['id'],)).fetchone()
    conn.close()
    return jsonify({
        'predictions': [dict(row) for row in rows],
        'metrics': {'resolved_count': metrics['resolved_count'] or 0,
                    'mae': round(metrics['mae'], 2) if metrics['mae'] is not None else None,
                    'mean_error': round(metrics['mean_error'], 2) if metrics['mean_error'] is not None else None},
        'calibration_minimum': SCORE_CALIBRATION_MIN_SAMPLES,
    })

# ── Syllabus & PDF Management (PRD Section 6.6) ────────────────────
@app.route('/api/upload-syllabus', methods=['POST'])
def upload_syllabus():
    user = get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401

    if 'file' not in request.files:
        return jsonify({'error': 'No file part in request'}), 400

    file = request.files['file']
    if not file or not file.filename.lower().endswith('.pdf'):
        return jsonify({'error': 'Only PDF files are supported'}), 400

    clean_name = secure_filename(file.filename)
    job_id = uuid.uuid4().hex
    staging_dir = os.path.join(app.config['UPLOAD_FOLDER'], '.staging')
    os.makedirs(staging_dir, exist_ok=True)
    temp_path = os.path.join(staging_dir, f'{job_id}.pdf')
    file.save(temp_path)
    with upload_jobs_lock:
        upload_jobs[job_id] = {'user_id': user['id'], 'status': 'processing',
                               'stage': 'Preparing PDF', 'progress': 0.04,
                               'display_name': file.filename}
        upload_subject_events[job_id] = threading.Event()
    threading.Thread(target=process_study_pdf,
                     args=(job_id, user['id'], temp_path, file.filename, clean_name), daemon=True).start()
    return jsonify({'success': True, 'job_id': job_id, 'status': 'processing',
                    'stage': 'Preparing PDF', 'message': 'PDF received. Subject classification and indexing are running.'}), 202


@app.route('/api/upload-jobs/<job_id>', methods=['GET'])
def get_upload_job(job_id):
    user = get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401
    with upload_jobs_lock:
        job = upload_jobs.get(job_id)
        if not job or job.get('user_id') != user['id']:
            return jsonify({'error': 'Upload job not found'}), 404
        snapshot = {key: value for key, value in job.items() if key != 'user_id'}
    return jsonify(snapshot)


@app.route('/api/upload-jobs/<job_id>/subject', methods=['POST'])
def confirm_upload_subject(job_id):
    user = get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401
    data = request.json or {}
    action = data.get('action', 'confirm')
    subject = str(data.get('subject') or '').strip()[:100]
    with upload_jobs_lock:
        job = upload_jobs.get(job_id)
        if not job or job.get('user_id') != user['id']:
            return jsonify({'error': 'Upload job not found'}), 404
        if job.get('status') != 'awaiting_subject':
            return jsonify({'error': 'This upload is not waiting for subject confirmation.'}), 409
        if action not in ('confirm', 'cancel'):
            return jsonify({'error': 'Choose confirm or cancel.'}), 400
        if action == 'confirm' and not subject:
            return jsonify({'error': 'Subject name is required.'}), 400
        job['subject_decision'] = subject if action == 'confirm' else 'cancel'
        event = upload_subject_events.get(job_id)
        if event:
            event.set()
    return jsonify({'success': True, 'action': action, 'subject': subject})

@app.route('/api/syllabuses', methods=['GET'])
def list_syllabuses():
    user = get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401

    conn = get_db()
    items = conn.execute(
        'SELECT filename, display_name, category, subject, subject_slug FROM syllabuses WHERE user_id = ? AND category = ? ORDER BY subject, id DESC',
        (user['id'], 'study_pdf')
    ).fetchall()
    conn.close()

    return jsonify({
        'syllabuses': [{'filename': i['filename'], 'display_name': i['display_name'], 'category': i['category'],
                        'subject': i['subject'], 'subject_slug': i['subject_slug'],
                        'folder': f"{user['id']}/{i['subject_slug']}" if i['subject_slug'] else None} for i in items]
    })

@app.route('/api/delete-single-syllabus', methods=['POST'])
def delete_single_syllabus():
    user = get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401

    data = request.json or {}
    filename = data.get('filename')
    conn = get_db()
    owned = conn.execute('SELECT filename, category FROM syllabuses WHERE user_id = ? AND filename = ?',
                         (user['id'], filename)).fetchone()
    if not owned:
        conn.close()
        return jsonify({'error': 'Study material not found'}), 404
    file_path = syllabus_path(owned['filename'])
    if os.path.exists(file_path):
        try:
            os.remove(file_path)
        except OSError as exc:
            conn.close()
            app.logger.warning('Could not remove uploaded PDF %s: %s', owned['filename'], exc)
            return jsonify({'error': 'The PDF could not be removed from disk. Close it if it is open, then try again.'}), 409

    index_warning = None
    if owned['category'] == 'study_pdf':
        try:
            delete_indexed_document(user['id'], owned['filename'])
        except Exception as exc:
            index_warning = str(exc)
            app.logger.exception('Could not remove Chroma chunks for %s', owned['filename'])

    conn.execute('DELETE FROM syllabuses WHERE user_id = ? AND filename = ?', (user['id'], filename))
    conn.commit()
    conn.close()

    message = 'PDF and its indexed chunks were removed.' if index_warning is None else 'PDF removed. Vector cleanup could not be confirmed; see the backend log.'

    return jsonify({'success': True, 'message': message, 'index_cleanup_warning': bool(index_warning)})

@app.route('/api/delete-syllabus', methods=['POST'])
def delete_all_syllabuses():
    user = get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401

    conn = get_db()
    items = conn.execute('SELECT filename, category FROM syllabuses WHERE user_id = ?', (user['id'],)).fetchall()
    conn.execute('DELETE FROM syllabuses WHERE user_id = ?', (user['id'],))
    conn.commit()
    conn.close()

    index_warnings = 0
    for item in items:
        if item['category'] == 'study_pdf':
            try:
                delete_indexed_document(user['id'], item['filename'])
            except Exception as exc:
                index_warnings += 1
                app.logger.warning('Could not remove Chroma chunks for %s: %s', item['filename'], exc)
        try:
            p = syllabus_path(item['filename'])
            if os.path.exists(p):
                os.remove(p)
        except Exception:
            pass

    return jsonify({
        'success': True,
        'message': 'All study memory cleared' if not index_warnings else 'Study files cleared. Some vector index entries could not be confirmed removed.',
        'index_cleanup_warning': bool(index_warnings),
    })

# ── Quiz Engine (PRD Section 6.6 & 6.8) ───────────────────────────
@app.route('/api/generate-quiz', methods=['POST'])
def generate_quiz():
    user = get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401

    data = request.json or {}
    topic = data.get('topic')
    subject = str(data.get('subject') or '').strip()
    if not topic:
        return jsonify({'error': 'Topic is required'}), 400
    if not subject:
        return jsonify({'error': 'Choose a subject before generating a quiz'}), 400

    try:
        quantity = max(1, min(20, int(data.get('quantity', 5))))
    except (TypeError, ValueError):
        return jsonify({'error': 'Question count must be between 1 and 20'}), 400
    difficulty = str(data.get('difficulty', 'medium'))
    selected_files = data.get('selected_files') or []
    description = str(data.get('description') or '').strip()
    if difficulty not in ('easy', 'medium', 'hard'):
        return jsonify({'error': 'Difficulty must be easy, medium, or hard'}), 400
    if not isinstance(selected_files, list):
        return jsonify({'error': 'selected_files must be a list'}), 400

    owned_files = []
    if selected_files:
        conn = get_db()
        placeholders = ','.join('?' for _ in selected_files)
        owned_files = conn.execute(
            f'SELECT filename, subject FROM syllabuses WHERE user_id = ? AND category = ? AND filename IN ({placeholders})',
            (user['id'], 'study_pdf', *selected_files)
        ).fetchall()
        conn.close()
        if len(owned_files) != len(set(selected_files)) or any((r['subject'] or 'Unclassified') != subject for r in owned_files):
            return jsonify({'error': 'Select uploaded PDFs from the chosen subject only.'}), 400
    try:
        if owned_files:
            query = 'key concepts definitions and important facts' if str(topic).strip().lower() in {'all', 'all topics', 'everything'} else topic
            passages = get_indexed_passages(user['id'], owned_files, query, max(8, min(18, quantity * 2)))
            questions = generate_quiz_questions(topic, quantity=quantity, difficulty=difficulty,
                                                retrieved_passages=passages)
        else:
            questions = generate_quiz_questions(topic, quantity=quantity, difficulty=difficulty,
                                                subject=subject, description=description)
    except GeminiConfigurationError as exc:
        return jsonify({'error': str(exc)}), 503
    except GeminiGenerationError as exc:
        return jsonify({'error': str(exc)}), 502
    if not questions:
        return jsonify({'error': 'Gemini could not create grounded questions from these passages. Try another topic or document.'}), 422
    return jsonify({'questions': questions, 'topic': topic, 'subject': subject, 'difficulty': difficulty, 'source_count': len(owned_files)})

@app.route('/api/summarize-material', methods=['POST'])
def summarize_material():
    user = get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401
    data = request.json or {}
    selected_files = data.get('selected_files', [])
    topic = str(data.get('topic', '')).strip()
    subject = str(data.get('subject') or '').strip()
    if not isinstance(selected_files, list) or not selected_files:
        return jsonify({'error': 'Select at least one uploaded study document'}), 400
    conn = get_db()
    placeholders = ','.join('?' for _ in selected_files)
    rows = conn.execute(
        f'SELECT filename, subject FROM syllabuses WHERE user_id = ? AND category = ? AND filename IN ({placeholders})',
        (user['id'], 'study_pdf', *selected_files)
    ).fetchall()
    conn.close()
    if len(rows) != len(set(selected_files)) or not subject or any((r['subject'] or 'Unclassified') != subject for r in rows):
        return jsonify({'error': 'Select uploaded PDFs from one chosen subject.'}), 400
    try:
        passages = get_indexed_passages(user['id'], rows, topic, 10)
        result = summarize_text('', topic, retrieved_passages=passages)
    except GeminiConfigurationError as exc:
        return jsonify({'error': str(exc)}), 503
    except GeminiGenerationError as exc:
        return jsonify({'error': str(exc)}), 502
    except ValueError as exc:
        return jsonify({'error': str(exc)}), 422
    result['subject'] = subject
    result['source_files'] = [r['filename'] for r in rows]
    return jsonify(result)


@app.route('/api/summaries', methods=['GET', 'POST'])
def summaries_api():
    user = get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401
    conn = get_db()
    if request.method == 'POST':
        data = request.json or {}
        title = str(data.get('title') or '').strip()[:160]
        subject = str(data.get('subject') or '').strip()[:100]
        summary = str(data.get('summary') or '').strip()
        sources = data.get('source_files') or []
        if not title or not subject or not summary:
            conn.close()
            return jsonify({'error': 'Title, subject and summary are required.'}), 400
        conn.execute('INSERT INTO saved_summaries (user_id, subject, title, topic, summary, source_files) VALUES (?, ?, ?, ?, ?, ?)',
                     (user['id'], subject, title, str(data.get('topic') or '')[:200], summary, json.dumps(sources)))
        conn.commit()
        conn.close()
        return jsonify({'success': True, 'message': 'Summary saved to your library.'})
    rows = conn.execute('SELECT id, subject, title, topic, summary, source_files, created_at FROM saved_summaries WHERE user_id = ? ORDER BY id DESC',
                        (user['id'],)).fetchall()
    conn.close()
    return jsonify({'summaries': [{**dict(r), 'source_files': json.loads(r['source_files'] or '[]')} for r in rows]})


@app.route('/api/summaries/<int:summary_id>', methods=['DELETE'])
def delete_summary(summary_id):
    user = get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401
    conn = get_db()
    cur = conn.execute('DELETE FROM saved_summaries WHERE id = ? AND user_id = ?', (summary_id, user['id']))
    conn.commit()
    conn.close()
    if cur.rowcount == 0:
        return jsonify({'error': 'Summary not found'}), 404
    return jsonify({'success': True})

@app.route('/api/submit-quiz-score', methods=['POST'])
def submit_quiz_score():
    user = get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401

    data = request.json or {}
    try:
        score = float(data.get('score'))
        total_q = int(data.get('total_questions', 0))
        if not 0 <= score <= 100 or total_q < 1:
            raise ValueError()
    except (TypeError, ValueError):
        return jsonify({'error': 'Score must be 0–100 and question count must be positive.'}), 400
    topic = str(data.get('topic') or 'Assessment')[:200]
    difficulty = str(data.get('difficulty') or 'medium')
    subject = str(data.get('subject') or '').strip()[:100]
    perceived_difficulty = data.get('perceived_difficulty')
    try:
        perceived_difficulty = (None if perceived_difficulty in (None, '')
                                else float(perceived_difficulty))
        if perceived_difficulty is not None and not 1 <= perceived_difficulty <= 5:
            raise ValueError()
    except (TypeError, ValueError):
        return jsonify({'error': 'Perceived quiz difficulty must be between 1 and 5.'}), 400
    linked_session_id = None
    feature_snapshot = None
    conn = get_db()
    try:
        session_data = data.get('study_session')
        existing_session_id = data.get('study_session_id')
        if existing_session_id:
            existing_session = conn.execute('SELECT * FROM study_sessions WHERE id = ? AND user_id = ?',
                                            (existing_session_id, user['id'])).fetchone()
            if not existing_session:
                raise ValueError('Study session not found for this account.')
            linked_session_id = existing_session['id']
            subject = existing_session['subject']
            values = dict(existing_session)
            values['duration_min'] = existing_session['duration_min']
        elif session_data:
            values = parse_study_session(session_data)
            if subject and values['subject'].casefold() != subject.casefold():
                raise ValueError('Quiz subject and study-session subject do not match.')
            subject = values['subject']
            linked_session_id = insert_study_session(conn, user['id'], values)
            fatigue_estimate = get_fatigue_estimate(conn, user['id'])
            readiness_score = (100.0 * (4 - fatigue_estimate['fatigue_code']) / 4
                               if fatigue_estimate.get('fatigue_code') is not None else None)
            events = load_academic_events(conn, user['id'])
            workload = calculate_workload_metrics(events)
            commute = conn.execute('SELECT deviation_min FROM commute_records WHERE user_id = ? ORDER BY id DESC LIMIT 1', (user['id'],)).fetchone()
            prior = conn.execute('SELECT AVG(score) AS score FROM quiz_attempts WHERE user_id = ? AND subject = ?', (user['id'], subject)).fetchone()['score']
            prior_difficulty = conn.execute('SELECT AVG(perceived_difficulty) AS value FROM quiz_attempts WHERE user_id = ? AND subject = ? AND perceived_difficulty IS NOT NULL', (user['id'], subject)).fetchone()['value']
            feature_snapshot = json.dumps({
                'study_duration_hrs': float(values['duration_min']) / 60,
                'study_hour': datetime.now().hour,
                'subject_difficulty': quiz_difficulty_level(difficulty),
                'sleep_hours': values['sleep_hours'],
                'sleep_quality': values['sleep_quality'],
                'readiness_score': readiness_score,
                'workload_score': workload['workload_score'],
                'commute_deviation': commute['deviation_min'] if commute else None,
                'prior_subject_score': float(prior) if prior is not None else None,
                'prior_perceived_difficulty': float(prior_difficulty) if prior_difficulty is not None else None,
            })
        elif subject:
            # A quiz started from Study tools still belongs to the latest confirmed
            # session for that subject when the caller did not pass an explicit link.
            prior_session = conn.execute(
                'SELECT id FROM study_sessions WHERE user_id = ? AND subject = ? ORDER BY id DESC LIMIT 1',
                (user['id'], subject)
            ).fetchone()
            if prior_session:
                linked_session_id = prior_session['id']
        if linked_session_id and feature_snapshot is None:
            session_row = conn.execute('SELECT * FROM study_sessions WHERE id = ?', (linked_session_id,)).fetchone()
            values = dict(session_row)
            events = load_academic_events(conn, user['id'])
            workload = calculate_workload_metrics(events)
            commute = conn.execute('SELECT deviation_min FROM commute_records WHERE user_id = ? ORDER BY id DESC LIMIT 1', (user['id'],)).fetchone()
            prior = conn.execute('SELECT AVG(score) AS score FROM quiz_attempts WHERE user_id = ? AND subject = ?', (user['id'], subject)).fetchone()['score']
            prior_difficulty = conn.execute('SELECT AVG(perceived_difficulty) AS value FROM quiz_attempts WHERE user_id = ? AND subject = ? AND perceived_difficulty IS NOT NULL', (user['id'], subject)).fetchone()['value']
            fatigue_estimate = get_fatigue_estimate(conn, user['id'])
            readiness_score = (100.0 * (4 - fatigue_estimate['fatigue_code']) / 4
                               if fatigue_estimate.get('fatigue_code') is not None else None)
            hour_row = conn.execute("SELECT CAST(strftime('%H', ?) AS INTEGER) AS hour", (values['start_time'],)).fetchone()
            feature_snapshot = json.dumps({
                'study_duration_hrs': float(values['duration_min']) / 60,
                'study_hour': hour_row['hour'],
                'subject_difficulty': quiz_difficulty_level(difficulty),
                'sleep_hours': values.get('sleep_hours'), 'sleep_quality': values.get('sleep_quality'),
                'readiness_score': readiness_score,
                'workload_score': workload['workload_score'],
                'commute_deviation': commute['deviation_min'] if commute else None,
                'prior_subject_score': float(prior) if prior is not None else None,
                'prior_perceived_difficulty': float(prior_difficulty) if prior_difficulty is not None else None,
            })
        prediction_row = None
        raw_prediction_id = data.get('score_prediction_id')
        if raw_prediction_id not in (None, ''):
            try:
                score_prediction_id = int(raw_prediction_id)
            except (TypeError, ValueError):
                raise ValueError('The selected score forecast is invalid.')
            prediction_row = conn.execute('''
                SELECT id, subject, predicted_score FROM score_predictions
                WHERE id = ? AND user_id = ? AND actual_score IS NULL
            ''', (score_prediction_id, user['id'])).fetchone()
            if not prediction_row:
                raise ValueError('This score forecast has already been matched or does not belong to your account.')
            if not subject or prediction_row['subject'].casefold() != subject.casefold():
                raise ValueError('The score forecast subject must match the quiz subject.')

        cur = conn.execute('''
            INSERT INTO quiz_attempts (user_id, topic, difficulty, score, total_questions, linked_study_id, subject, feature_snapshot, perceived_difficulty)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (user['id'], topic, difficulty, score, total_q, linked_session_id, subject or None, feature_snapshot, perceived_difficulty))
        quiz_attempt_id = cur.lastrowid

        saved_questions_count = 0
        questions_payload = data.get('questions')
        if isinstance(questions_payload, list):
            for item in questions_payload:
                if not isinstance(item, dict):
                    continue
                q_text = str(item.get('question') or item.get('question_text') or '').strip()
                if not q_text:
                    continue
                options = item.get('options')
                options_json = json.dumps(options) if options is not None else None
                correct_ans = item.get('answer') if item.get('answer') is not None else item.get('correct_answer')
                correct_ans = str(correct_ans).strip() if correct_ans is not None else None
                user_ans = item.get('user_answer')
                user_ans = str(user_ans).strip() if user_ans is not None else None
                raw_is_correct = item.get('is_correct')
                if raw_is_correct is not None:
                    is_correct_val = 1 if bool(raw_is_correct) else 0
                elif user_ans is not None and correct_ans is not None:
                    is_correct_val = 1 if user_ans == correct_ans else 0
                else:
                    is_correct_val = None
                explanation = item.get('explanation')
                explanation = str(explanation).strip() if explanation is not None else None
                source_passage = item.get('source') if item.get('source') is not None else item.get('source_passage')
                source_passage = str(source_passage).strip() if source_passage is not None else None
                raw_page = item.get('source_page')
                try:
                    source_page = int(raw_page) if raw_page not in (None, '') else None
                except (TypeError, ValueError):
                    source_page = None
                conn.execute('''
                    INSERT INTO quiz_questions
                        (quiz_attempt_id, user_id, subject, topic, question_text, options_json,
                         correct_answer, user_answer, is_correct, explanation, source_passage, source_page)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    quiz_attempt_id, user['id'], subject or None, topic, q_text, options_json,
                    correct_ans, user_ans, is_correct_val, explanation, source_passage, source_page,
                ))
                saved_questions_count += 1

        delayed_schedule_id = None
        delayed_scheduled_for = None
        raw_delayed_days = data.get('schedule_delayed_days')
        if raw_delayed_days in (None, '', False) and data.get('schedule_delayed') is True:
            raw_delayed_days = 3
        if raw_delayed_days not in (None, '', False):
            try:
                delay_days = 3.0 if raw_delayed_days is True else float(raw_delayed_days)
                if not 0 < delay_days <= 90:
                    raise ValueError()
            except (TypeError, ValueError):
                raise ValueError('Delayed quiz interval must be between 1 and 90 days.')
            scheduled_dt = datetime.now(timezone.utc) + timedelta(days=delay_days)
            delayed_scheduled_for = scheduled_dt.strftime('%Y-%m-%d %H:%M:%S')
            source_files = data.get('source_files') or data.get('selected_files') or []
            if not isinstance(source_files, list):
                source_files = []
            sched_cur = conn.execute('''
                INSERT INTO delayed_quiz_schedules
                    (user_id, subject, topic, source_quiz_attempt_id, source_study_session_id,
                     source_files_json, initial_score, interval_days, scheduled_for, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')
            ''', (
                user['id'], subject or 'General', topic, quiz_attempt_id, linked_session_id,
                json.dumps(source_files), score, delay_days, delayed_scheduled_for,
            ))
            delayed_schedule_id = sched_cur.lastrowid

        forecast_feedback = None
        if prediction_row:
            prediction_error = float(prediction_row['predicted_score']) - score
            absolute_error = abs(prediction_error)
            updated = conn.execute('''
                UPDATE score_predictions
                SET actual_score = ?, prediction_error = ?, absolute_error = ?,
                    quiz_attempt_id = ?, resolved_at = CURRENT_TIMESTAMP
                WHERE id = ? AND user_id = ? AND actual_score IS NULL
            ''', (score, prediction_error, absolute_error, quiz_attempt_id,
                  prediction_row['id'], user['id']))
            if updated.rowcount != 1:
                raise ValueError('This forecast was already matched to another quiz result.')
            forecast_feedback = {
                'prediction_id': prediction_row['id'],
                'predicted_score': float(prediction_row['predicted_score']),
                'actual_score': score,
                'prediction_error': round(prediction_error, 2),
                'absolute_error': round(absolute_error, 2),
            }
        conn.commit()
    except ValueError as exc:
        conn.rollback()
        conn.close()
        return jsonify({'error': str(exc) or 'Invalid quiz submission.'}), 400
    except Exception:
        conn.rollback()
        conn.close()
        raise
    conn.close()
    response_message = 'Quiz score and study session saved together.' if linked_session_id else f'Quiz score recorded: {score}%.'
    if forecast_feedback:
        direction = 'overestimated' if forecast_feedback['prediction_error'] > 0 else 'underestimated' if forecast_feedback['prediction_error'] < 0 else 'matched'
        response_message += (f" Forecast comparison: {forecast_feedback['predicted_score']:.1f}% predicted, "
                             f"{score:.1f}% actual ({direction} by {forecast_feedback['absolute_error']:.1f} points).")
    if delayed_schedule_id:
        response_message += ' A delayed retention quiz has been scheduled.'
    return jsonify({'success': True, 'quiz_attempt_id': quiz_attempt_id, 'new_score': score,
                    'linked_study_id': linked_session_id,
                    'subject': subject or None,
                    'saved_questions_count': saved_questions_count,
                    'delayed_schedule_id': delayed_schedule_id,
                    'delayed_scheduled_for': delayed_scheduled_for,
                    'forecast_feedback': forecast_feedback,
                    'message': response_message})


def _register_blueprints(flask_app):
    """Register core and modular feature blueprints cleanly."""
    from routes_profile import profile_bp
    from routes_activity import activity_bp

    flask_app.register_blueprint(profile_bp)
    flask_app.register_blueprint(activity_bp)

    for module_name, attr_name in (
        ('routes_retention', 'retention_bp'),
        ('routes_meaning', 'meaning_bp'),
        ('routes_commute', 'commute_bp'),
    ):
        try:
            mod = importlib.import_module(module_name)
            bp = getattr(mod, attr_name, None)
            if bp is not None:
                flask_app.register_blueprint(bp)
        except ModuleNotFoundError as exc:
            if exc.name == module_name:
                flask_app.logger.info('Optional blueprint module %s not present yet; skipping.', module_name)
            else:
                raise


_register_blueprints(app)


if __name__ == '__main__':
    print("CogniSync Backend Server running on http://localhost:5000")
    app.run(host='0.0.0.0', port=5000, debug=True)
