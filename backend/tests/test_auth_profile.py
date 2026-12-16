"""Tests for authentication, password migration, user isolation, profile, export, account deletion, and DB migration."""

from __future__ import annotations

import hashlib
import os
import sqlite3
from pathlib import Path

import app as app_module
import db
import routes_profile


def test_register_login_uses_werkzeug_hash(client, isolated_db):
    reg = client.post(
        "/register",
        json={"student_id": "alice", "password": "StrongPassword99!"},
    )
    assert reg.status_code == 200
    assert reg.get_json()["success"] is True

    conn = db.get_db(isolated_db)
    row = conn.execute("SELECT password_hash FROM users WHERE student_id = ?", ("alice",)).fetchone()
    conn.close()
    assert row is not None
    stored_hash = row["password_hash"]
    assert not db.is_legacy_password_hash(stored_hash)
    assert ":" in stored_hash  # werkzeug scrypt/pbkdf2 format
    assert db.check_password("StrongPassword99!", stored_hash)
    assert not db.check_password("WrongPassword!", stored_hash)

    # Logout and login again
    assert client.post("/logout").status_code == 200
    assert client.get("/api/me").get_json()["authenticated"] is False

    bad_login = client.post("/login", json={"student_id": "alice", "password": "wrong"})
    assert bad_login.status_code == 401

    good_login = client.post("/login", json={"student_id": "alice", "password": "StrongPassword99!"})
    assert good_login.status_code == 200
    assert client.get("/api/me").get_json()["authenticated"] is True


def test_legacy_sha256_password_verified_and_upgraded_on_login(client, isolated_db):
    legacy_pw = "OldLegacyPass42"
    legacy_hash = hashlib.sha256(legacy_pw.encode("utf-8")).hexdigest()
    assert db.is_legacy_password_hash(legacy_hash)

    conn = db.get_db(isolated_db)
    conn.execute(
        "INSERT INTO users (student_id, password_hash) VALUES (?, ?)",
        ("legacy_user", legacy_hash),
    )
    conn.commit()
    conn.close()

    # Wrong password rejected
    assert client.post("/login", json={"student_id": "legacy_user", "password": "nope"}).status_code == 401

    # Correct password succeeds and upgrades hash transparently to werkzeug format
    resp = client.post("/login", json={"student_id": "legacy_user", "password": legacy_pw})
    assert resp.status_code == 200

    conn = db.get_db(isolated_db)
    upgraded = conn.execute(
        "SELECT password_hash FROM users WHERE student_id = ?", ("legacy_user",)
    ).fetchone()["password_hash"]
    conn.close()

    assert not db.is_legacy_password_hash(upgraded)
    assert db.check_password(legacy_pw, upgraded)


def test_user_isolation_across_accounts(make_client):
    # Unauthenticated requests get 401
    anon = make_client()
    for path in ("/api/profile", "/api/export-data", "/api/study-sessions", "/api/academic-events", "/api/delayed-quizzes"):
        assert anon.get(path).status_code == 401

    client_a = make_client()
    client_b = make_client()
    assert client_a.post("/register", json={"student_id": "user_a", "password": "PassA123!"}).status_code == 200
    assert client_b.post("/register", json={"student_id": "user_b", "password": "PassB123!"}).status_code == 200

    # User A creates an academic event, a summary, a commute record, a candidate session, and a delayed quiz
    ev_resp = client_a.post(
        "/api/academic-events",
        json={"title": "A Private Class", "event_type": "class", "day_of_week": 1, "start_time": "09:00", "end_time": "10:00"},
    )
    assert ev_resp.status_code == 200
    event_id = ev_resp.get_json()["event_id"]

    sum_resp = client_a.post(
        "/api/summaries",
        json={"title": "A Notes", "subject": "Math", "summary": "Secret math summary"},
    )
    assert sum_resp.status_code == 200
    sum_id = client_a.get("/api/summaries").get_json()["summaries"][0]["id"]

    comm_resp = client_a.post(
        "/api/commute",
        json={"direction": "home_to_college", "expected_duration_min": 20, "actual_duration_min": 25},
    )
    assert comm_resp.status_code == 200
    comm_id = client_a.get("/api/commute").get_json()["records"][0]["id"]

    cand_resp = client_a.post(
        "/api/study-events",
        json={"event_type": "study_ping", "subject": "Math", "active_seconds": 120},
    )
    assert cand_resp.status_code == 200
    cand_id = cand_resp.get_json()["candidate_session"]["id"]

    dq_resp = client_a.post(
        "/api/delayed-quizzes",
        json={"subject": "Math", "topic": "Eigenvalues", "interval_days": 3},
    )
    assert dq_resp.status_code == 201
    dq_id = dq_resp.get_json()["schedule"]["id"]

    # User B cannot view, modify, or delete any of User A's records
    assert client_b.get("/api/academic-events").get_json()["events"] == []
    assert client_b.delete(f"/api/academic-events/{event_id}").status_code == 404
    assert client_b.delete(f"/api/summaries/{sum_id}").status_code == 404
    assert client_b.put(f"/api/commute/{comm_id}", json={"actual_duration_min": 10}).status_code == 404
    assert client_b.delete(f"/api/commute/{comm_id}").status_code == 404
    assert client_b.post(f"/api/candidate-sessions/{cand_id}/confirm", json={"subject": "Math"}).status_code == 404
    assert client_b.post(f"/api/candidate-sessions/{cand_id}/dismiss").status_code == 404
    assert client_b.post(f"/api/delayed-quizzes/{dq_id}/dismiss").status_code == 404


def test_profile_update_export_and_account_deletion(make_client, isolated_db, tmp_path, monkeypatch):
    # Prevent ChromaDB invocation during account deletion test
    monkeypatch.setattr(routes_profile, "delete_indexed_document", lambda uid, fn: None)

    client_a = make_client()
    client_b = make_client()
    client_a.post("/register", json={"student_id": "export_user", "password": "PassExport123!"})
    client_b.post("/register", json={"student_id": "survivor_user", "password": "PassSurvivor123!"})

    # Update profile
    upd = client_a.put(
        "/api/profile",
        json={
            "timezone": "Asia/Kolkata",
            "institution": "Test Institute",
            "semester": "Fall 2026",
            "home_location": "Hostel A",
            "college_location": "Main Block",
            "home_lat": 12.9716,
            "home_lng": 77.5946,
            "college_lat": 12.9800,
            "college_lng": 77.6000,
            "commute_tracking_opt_in": True,
            "commute_paused": False,
        },
    )
    assert upd.status_code == 200
    body = upd.get_json()
    assert body["timezone"] == "Asia/Kolkata"
    assert body["institution"] == "Test Institute"
    assert body["commute_tracking_opt_in"] is True

    # Invalid coordinates rejected
    bad_coord = client_a.put("/api/profile", json={"home_lat": 120.0})
    assert bad_coord.status_code == 400

    # Add a study session and content report for export verification
    client_a.post("/api/study-sessions", json={"subject": "Physics", "topic": "Optics", "duration_min": 45})
    client_a.post("/api/content-reports", json={"content_type": "summary", "reason": "Typo", "subject": "Physics"})
    client_b.post("/api/study-sessions", json={"subject": "Biology", "topic": "Cells", "duration_min": 30})

    # Create a fake uploaded PDF for user A to verify file removal on account deletion
    conn = db.get_db(isolated_db)
    uid_a = conn.execute("SELECT id FROM users WHERE student_id = ?", ("export_user",)).fetchone()["id"]
    rel_file = f"{uid_a}/physics/test.pdf"
    full_file = Path(tmp_path) / "uploads" / rel_file
    full_file.parent.mkdir(parents=True, exist_ok=True)
    full_file.write_bytes(b"%PDF-1.4 fake")
    conn.execute(
        "INSERT INTO syllabuses (user_id, filename, display_name, category, subject) VALUES (?, ?, ?, 'study_pdf', 'Physics')",
        (uid_a, rel_file, "test.pdf"),
    )
    conn.commit()
    conn.close()

    # Export data
    exp = client_a.get("/api/export-data")
    assert exp.status_code == 200
    exported = exp.get_json()
    assert "password_hash" not in exported["profile"]
    assert exported["profile"]["student_id"] == "export_user"
    assert len(exported["study_sessions"]) == 1
    assert exported["study_sessions"][0]["subject"] == "Physics"
    assert len(exported["content_reports"]) == 1

    # Delete account
    del_resp = client_a.delete("/api/account")
    assert del_resp.status_code == 200
    assert del_resp.get_json()["success"] is True

    # Session cleared & file removed
    assert client_a.get("/api/profile").status_code == 401
    assert not full_file.exists()

    # DB rows for user A gone; survivor user B untouched
    conn = db.get_db(isolated_db)
    assert conn.execute("SELECT COUNT(*) FROM users WHERE id = ?", (uid_a,)).fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM study_sessions WHERE user_id = ?", (uid_a,)).fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM users WHERE student_id = ?", ("survivor_user",)).fetchone()[0] == 1
    conn.close()


def test_old_sqlite_schema_in_place_migration(tmp_path):
    legacy_db = tmp_path / "legacy_v1.db"
    conn = sqlite3.connect(str(legacy_db))
    conn.executescript(
        """
        CREATE TABLE users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE study_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            subject TEXT NOT NULL,
            topic TEXT,
            start_time TIMESTAMP NOT NULL,
            duration_min REAL NOT NULL
        );
        CREATE TABLE health_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            record_date TEXT NOT NULL,
            sleep_duration_min REAL
        );
        CREATE TABLE academic_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            event_type TEXT NOT NULL
        );
        CREATE TABLE commute_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            trip_date TEXT NOT NULL,
            direction TEXT NOT NULL,
            expected_duration_min REAL NOT NULL,
            actual_duration_min REAL NOT NULL,
            deviation_min REAL NOT NULL
        );
        CREATE TABLE quiz_attempts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            topic TEXT NOT NULL,
            difficulty TEXT NOT NULL,
            score REAL NOT NULL,
            total_questions INTEGER NOT NULL
        );
        CREATE TABLE syllabuses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            filename TEXT NOT NULL,
            display_name TEXT NOT NULL
        );
        INSERT INTO users (student_id, password_hash) VALUES ('old_student', 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa');
        """
    )
    conn.commit()
    conn.close()

    # Run in-place migration
    db.init_db(str(legacy_db))

    conn = db.get_db(str(legacy_db))
    tables = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for expected_table in (
        "study_events",
        "candidate_sessions",
        "quiz_questions",
        "content_reports",
        "delayed_quiz_schedules",
        "model_registry",
    ):
        assert expected_table in tables

    user_cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)")}
    for col in ("timezone", "institution", "semester", "home_lat", "home_lng", "college_lat", "college_lng", "commute_paused"):
        assert col in user_cols

    commute_cols = {r["name"] for r in conn.execute("PRAGMA table_info(commute_records)")}
    for col in ("departure_time", "arrival_time", "provider", "confidence", "idempotency_key", "route_metadata"):
        assert col in commute_cols

    quiz_cols = {r["name"] for r in conn.execute("PRAGMA table_info(quiz_attempts)")}
    for col in ("delayed_schedule_id", "delay_interval_days", "initial_score"):
        assert col in quiz_cols

    preserved = conn.execute("SELECT student_id, timezone FROM users WHERE student_id = 'old_student'").fetchone()
    conn.close()
    assert preserved is not None
    assert preserved["timezone"] == "UTC"


def test_delete_all_syllabuses_handles_vector_cleanup_error_gracefully(auth_client, isolated_db, monkeypatch):
    me = auth_client.get("/api/me").get_json()
    conn = db.get_db(isolated_db)
    conn.execute(
        "INSERT INTO syllabuses (user_id, filename, display_name, category, subject) VALUES (?, ?, ?, 'study_pdf', 'Math')",
        (me["id"], f"{me['id']}/math/ch1.pdf", "ch1.pdf"),
    )
    conn.commit()
    conn.close()

    def _boom(uid, filename):
        raise RuntimeError("ChromaDB unavailable")

    monkeypatch.setattr(app_module, "delete_indexed_document", _boom)
    resp = auth_client.post("/api/delete-syllabus")
    assert resp.status_code == 200
    assert resp.get_json()["success"] is True
