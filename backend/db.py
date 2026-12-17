import os
import re
import hmac
import sqlite3
import hashlib
from werkzeug.security import generate_password_hash, check_password_hash

DEFAULT_DB_PATH = os.path.join(os.path.dirname(__file__), 'cognisync.db')
_INITIAL_DB_PATH = os.environ.get('COGNISYNC_DB_PATH') or DEFAULT_DB_PATH
DB_PATH = _INITIAL_DB_PATH

_LEGACY_SHA256_RE = re.compile(r'^[0-9a-fA-F]{64}$')


def get_db_path() -> str:
    """Resolve the active SQLite path, supporting both env override and DB_PATH monkeypatching."""
    if DB_PATH != _INITIAL_DB_PATH:
        return DB_PATH
    return os.environ.get('COGNISYNC_DB_PATH') or DB_PATH


def get_db(db_path: str = None):
    path = db_path or get_db_path()
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def is_legacy_password_hash(hashed: str) -> bool:
    return isinstance(hashed, str) and bool(_LEGACY_SHA256_RE.match(hashed))


def hash_password(password: str) -> str:
    return generate_password_hash(password)


def check_password(password: str, hashed: str) -> bool:
    if not password or not hashed:
        return False
    if is_legacy_password_hash(hashed):
        legacy_digest = hashlib.sha256(password.encode('utf-8')).hexdigest()
        return hmac.compare_digest(legacy_digest, hashed.lower())
    try:
        return check_password_hash(hashed, password)
    except ValueError:
        return False


def init_db(db_path: str = None):
    conn = get_db(db_path)
    cursor = conn.cursor()

    # 1. Users table (pseudonymous student ID per PRD FR-AUTH-02)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        timezone TEXT DEFAULT 'UTC',
        institution TEXT,
        semester TEXT,
        home_location TEXT,
        college_location TEXT,
        home_lat REAL,
        home_lng REAL,
        college_lat REAL,
        college_lng REAL,
        commute_tracking_opt_in INTEGER DEFAULT 0,
        commute_paused INTEGER DEFAULT 0,
        google_health_connected INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # 2. Study Sessions / In-app Activity & Confirmed Sessions (PRD Section 6.7)
    # Strictly NO mood, NO stress.
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS study_sessions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        subject TEXT NOT NULL,
        topic TEXT,
        start_time TIMESTAMP NOT NULL,
        duration_min REAL NOT NULL,
        is_confirmed INTEGER DEFAULT 1,
        source TEXT DEFAULT 'in_app', -- 'in_app_observed', 'student_confirmed'
        sleep_hours REAL,
        sleep_quality INTEGER,
        rested_rating INTEGER,
        subject_difficulty REAL,
        sleep_efficiency_pct REAL,
        sleep_fragmentation_index REAL,
        sleep_onset_latency_min REAL,
        total_steps REAL,
        active_minutes REAL,
        mvpa_minutes REAL,
        sedentary_minutes REAL,
        fatigue_label_code INTEGER,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id)
    )
    ''')

    # 3. Google Health API Ingestion (PRD Section 6.2)
    # Stores consented sleep and physical activity records (NO mood, NO stress)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS health_records (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        record_date TEXT NOT NULL, -- YYYY-MM-DD
        sleep_duration_min REAL,
        sleep_efficiency_pct REAL,
        sleep_onset_latency_min REAL,
        sleep_fragmentation_index REAL,
        total_steps REAL,
        active_minutes REAL,
        mvpa_minutes REAL,
        sedentary_minutes REAL,
        peak_activity_intensity REAL,
        resting_hr_bpm REAL,
        hr_mean_bpm REAL,
        hr_range_bpm REAL,
        hr_elevation_ratio REAL,
        hr_high_intensity_frac REAL,
        hr_temporal_consistency REAL,
        fitbit_wear_fraction REAL,
        source TEXT DEFAULT 'wearable', -- provider key ('mock', 'google') or legacy 'wearable'
        provider_record_id TEXT, -- provider's id, used to deduplicate re-syncs
        synced_at TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id)
    )
    ''')

    # Imported timetable/calendar documents and their review/activation state.
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS academic_schedules (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        title TEXT NOT NULL,
        category TEXT NOT NULL DEFAULT 'timetable',
        filename TEXT NOT NULL,
        effective_from TEXT,
        effective_to TEXT,
        is_active INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id)
    )
    ''')

    # 4. Academic Timetable & Calendar Events (PRD Section 6.3 & 6.4)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS academic_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        title TEXT NOT NULL,
        subject TEXT,
        event_type TEXT NOT NULL, -- class, exam, deadline, holiday, project
        day_of_week INTEGER,      -- 0=Monday, 6=Sunday for recurring classes
        start_time TEXT,          -- HH:MM
        end_time TEXT,            -- HH:MM
        event_date TEXT,          -- YYYY-MM-DD for one-off exams/deadlines
        is_confirmed INTEGER DEFAULT 1,
        source_doc TEXT,
        schedule_id INTEGER,
        schedule_variant TEXT,
        source_page INTEGER,
        extraction_confidence REAL,
        extraction_notes TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id)
    )
    ''')

    # 5. Commute Tracking Records (PRD Section 6.5)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS commute_records (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        trip_date TEXT NOT NULL,
        direction TEXT NOT NULL, -- home_to_college, college_to_home
        expected_duration_min REAL NOT NULL,
        actual_duration_min REAL NOT NULL,
        deviation_min REAL NOT NULL,
        is_confirmed INTEGER DEFAULT 1,
        departure_time TEXT,
        arrival_time TEXT,
        provider TEXT DEFAULT 'manual',
        confidence REAL,
        idempotency_key TEXT,
        route_metadata TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id)
    )
    ''')

    # 6. Quizzes & Retention Assessments (PRD Section 6.6, 6.8 & 6.9)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS quiz_attempts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        topic TEXT NOT NULL,
        difficulty TEXT NOT NULL,
        score REAL NOT NULL,
        total_questions INTEGER NOT NULL,
        is_delayed_retention INTEGER DEFAULT 0,
        linked_study_id INTEGER,
        subject TEXT,
        feature_snapshot TEXT,
        perceived_difficulty REAL,
        delayed_schedule_id INTEGER,
        delay_interval_days REAL,
        initial_score REAL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id)
    )
    ''')

    # 6b. Explicit next-quiz predictions and their eventual observed outcomes.
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS score_predictions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        subject TEXT NOT NULL,
        predicted_score REAL NOT NULL,
        raw_predicted_score REAL NOT NULL,
        bias_correction REAL NOT NULL DEFAULT 0,
        training_samples INTEGER NOT NULL,
        scenario_snapshot TEXT NOT NULL,
        model_name TEXT NOT NULL,
        actual_score REAL,
        prediction_error REAL,
        absolute_error REAL,
        quiz_attempt_id INTEGER UNIQUE,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        resolved_at TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id),
        FOREIGN KEY (quiz_attempt_id) REFERENCES quiz_attempts(id)
    )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_score_predictions_user_subject ON score_predictions(user_id, subject, id)')

    # 7. Syllabuses / PDF Study Material (PRD Section 6.6)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS syllabuses (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        filename TEXT NOT NULL,
        display_name TEXT NOT NULL,
        category TEXT DEFAULT 'syllabus', -- 'timetable', 'calendar', 'study_pdf'
        subject TEXT,
        subject_slug TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id)
    )
    ''')

    cursor.execute('''
    CREATE TABLE IF NOT EXISTS saved_summaries (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        subject TEXT NOT NULL,
        title TEXT NOT NULL,
        topic TEXT,
        summary TEXT NOT NULL,
        source_files TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id)
    )
    ''')

    # 8. In-app Study Activity Events (PRD Section 6.7)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS study_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        event_type TEXT NOT NULL,
        subject TEXT,
        topic TEXT,
        document_filename TEXT,
        metadata_json TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id)
    )
    ''')

    # 9. Auto-captured Candidate Study Sessions awaiting confirmation
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS candidate_sessions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        subject TEXT,
        topic TEXT,
        start_time TIMESTAMP NOT NULL,
        end_time TIMESTAMP NOT NULL,
        active_duration_min REAL NOT NULL DEFAULT 0,
        idle_duration_min REAL NOT NULL DEFAULT 0,
        event_count INTEGER NOT NULL DEFAULT 1,
        status TEXT DEFAULT 'pending',
        confirmed_session_id INTEGER,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id),
        FOREIGN KEY (confirmed_session_id) REFERENCES study_sessions(id)
    )
    ''')

    # 10. Per-question Quiz Records (PRD Section 6.8)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS quiz_questions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        quiz_attempt_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        subject TEXT,
        topic TEXT,
        question_text TEXT NOT NULL,
        options_json TEXT,
        correct_answer TEXT,
        user_answer TEXT,
        is_correct INTEGER,
        explanation TEXT,
        source_passage TEXT,
        source_page INTEGER,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (quiz_attempt_id) REFERENCES quiz_attempts(id),
        FOREIGN KEY (user_id) REFERENCES users(id)
    )
    ''')

    # 11. Student Content Accuracy Reports (summaries / quiz questions)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS content_reports (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        content_type TEXT NOT NULL,
        subject TEXT,
        topic TEXT,
        reference_id TEXT,
        content_excerpt TEXT,
        reason TEXT NOT NULL,
        details TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id)
    )
    ''')

    # 12. Delayed Retention Quiz Schedules (PRD Section 6.9)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS delayed_quiz_schedules (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        subject TEXT NOT NULL,
        topic TEXT NOT NULL,
        source_quiz_attempt_id INTEGER,
        source_study_session_id INTEGER,
        source_files_json TEXT,
        initial_score REAL,
        interval_days REAL NOT NULL,
        scheduled_for TIMESTAMP NOT NULL,
        status TEXT DEFAULT 'pending',
        completed_attempt_id INTEGER,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        completed_at TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id),
        FOREIGN KEY (source_quiz_attempt_id) REFERENCES quiz_attempts(id),
        FOREIGN KEY (source_study_session_id) REFERENCES study_sessions(id),
        FOREIGN KEY (completed_attempt_id) REFERENCES quiz_attempts(id)
    )
    ''')

    # 13. Model Registry & Evaluation Audit Log (PRD Section 6.10 & 6.12)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS model_registry (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        model_type TEXT NOT NULL,
        subject TEXT,
        model_name TEXT NOT NULL,
        version TEXT NOT NULL,
        feature_schema_version TEXT,
        training_samples INTEGER,
        training_cutoff TIMESTAMP,
        metrics_json TEXT,
        baseline_metrics_json TEXT,
        hyperparameters_json TEXT,
        status TEXT NOT NULL,
        notes TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id)
    )
    ''')

    # 14. Student-supplied Pending Tasks & Effort Estimates (PRD Section 6.4)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS pending_tasks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        title TEXT NOT NULL,
        subject TEXT,
        due_date TEXT,
        estimated_effort_hours REAL,
        status TEXT NOT NULL DEFAULT 'pending',
        completed_at TIMESTAMP,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id)
    )
    ''')

    # Upgrade databases created by earlier CogniSync versions in place.
    # CREATE TABLE IF NOT EXISTS does not add columns to an existing table.
    required_columns = {
        'users': {
            'timezone': "TEXT DEFAULT 'UTC'",
            'institution': 'TEXT',
            'semester': 'TEXT',
            'home_location': 'TEXT',
            'college_location': 'TEXT',
            'home_lat': 'REAL',
            'home_lng': 'REAL',
            'college_lat': 'REAL',
            'college_lng': 'REAL',
            'commute_tracking_opt_in': 'INTEGER DEFAULT 0',
            'commute_paused': 'INTEGER DEFAULT 0',
            'google_health_connected': 'INTEGER DEFAULT 0',
            'health_provider': 'TEXT',
            'health_connected_at': 'TEXT',
            'health_last_sync_at': 'TEXT',
            'health_last_sync_status': 'TEXT',
        },
        'academic_events': {
            'subject': 'TEXT',
            'is_confirmed': 'INTEGER DEFAULT 1',
            'source_doc': 'TEXT',
            'schedule_id': 'INTEGER',
            'schedule_variant': "TEXT DEFAULT 'default'",
            'source_page': 'INTEGER',
            'extraction_confidence': 'REAL',
            'extraction_notes': 'TEXT',
        },
        'commute_records': {
            'departure_time': 'TEXT',
            'arrival_time': 'TEXT',
            'provider': "TEXT DEFAULT 'manual'",
            'confidence': 'REAL',
            'idempotency_key': 'TEXT',
            'route_metadata': 'TEXT',
        },
        'quiz_attempts': {
            'is_delayed_retention': 'INTEGER DEFAULT 0',
            'linked_study_id': 'INTEGER',
            'subject': 'TEXT',
            'feature_snapshot': 'TEXT',
            'perceived_difficulty': 'REAL',
            'delayed_schedule_id': 'INTEGER',
            'delay_interval_days': 'REAL',
            'initial_score': 'REAL',
        },
        'syllabuses': {
            'category': "TEXT DEFAULT 'syllabus'",
            'subject': 'TEXT',
            'subject_slug': 'TEXT',
        },
        'study_sessions': {
            'sleep_hours': 'REAL',
            'sleep_quality': 'INTEGER',
            'rested_rating': 'INTEGER',
            'subject_difficulty': 'REAL',
            'sleep_efficiency_pct': 'REAL',
            'sleep_fragmentation_index': 'REAL',
            'sleep_onset_latency_min': 'REAL',
            'total_steps': 'REAL',
            'active_minutes': 'REAL',
            'mvpa_minutes': 'REAL',
            'sedentary_minutes': 'REAL',
            'fatigue_label_code': 'INTEGER',
        },
        'health_records': {
            'sleep_fragmentation_index': 'REAL',
            'mvpa_minutes': 'REAL',
            'sedentary_minutes': 'REAL',
            'peak_activity_intensity': 'REAL',
            'hr_range_bpm': 'REAL',
            'hr_elevation_ratio': 'REAL',
            'hr_high_intensity_frac': 'REAL',
            'hr_temporal_consistency': 'REAL',
            'fitbit_wear_fraction': 'REAL',
            'source': "TEXT DEFAULT 'wearable'",
            'provider_record_id': 'TEXT',
            'synced_at': 'TEXT',
        },
    }
    for table, columns in required_columns.items():
        existing = {row['name'] for row in conn.execute(f'PRAGMA table_info({table})')}
        for column, definition in columns.items():
            if column not in existing:
                cursor.execute(f'ALTER TABLE {table} ADD COLUMN {column} {definition}')

    # Indexes (created after in-place column migrations)
    cursor.execute(
        'CREATE UNIQUE INDEX IF NOT EXISTS idx_commute_user_idempotency '
        'ON commute_records(user_id, idempotency_key) WHERE idempotency_key IS NOT NULL'
    )
    # NULL provider ids (legacy/manual rows) never collide in a SQLite unique index.
    cursor.execute(
        'CREATE UNIQUE INDEX IF NOT EXISTS idx_health_records_provider '
        'ON health_records(user_id, source, provider_record_id)'
    )
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_study_events_user_created ON study_events(user_id, created_at)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_candidate_sessions_user_status ON candidate_sessions(user_id, status, end_time)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_quiz_questions_user_subject_topic ON quiz_questions(user_id, subject, topic)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_quiz_questions_attempt ON quiz_questions(quiz_attempt_id)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_content_reports_user ON content_reports(user_id, created_at)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_delayed_quiz_schedules_user_status ON delayed_quiz_schedules(user_id, status, scheduled_for)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_model_registry_user_type_subject ON model_registry(user_id, model_type, subject, id)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_pending_tasks_user_status ON pending_tasks(user_id, status)')

    conn.commit()
    conn.close()


if __name__ == '__main__':
    init_db()
    print("Database schema successfully upgraded and verified for PRD v1.2 specifications.")
