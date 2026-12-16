"""Wearable health connection and sync lifecycle (PRD §6.2) using the mock provider."""

from __future__ import annotations

import sqlite3

import pytest

import app as app_module
import db


@pytest.fixture()
def mock_on(monkeypatch):
    monkeypatch.setenv("COGNISYNC_HEALTH_MOCK", "1")


def _rows(db_path, *where):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute("SELECT * FROM health_records " + (where[0] if where else ""), where[1:]).fetchall()
    finally:
        conn.close()


def test_mock_disabled_by_default_and_google_not_implemented(auth_client, monkeypatch):
    monkeypatch.delenv("COGNISYNC_HEALTH_MOCK", raising=False)
    assert auth_client.post("/api/health/connect", json={"provider": "mock"}).status_code == 403
    assert auth_client.post("/api/health/connect", json={"provider": "google"}).status_code == 501
    assert auth_client.post("/api/health/connect", json={"provider": "fitbit"}).status_code == 400
    assert auth_client.post("/api/health/sync", json={}).status_code == 409
    status = auth_client.get("/api/health/status").get_json()
    assert status["connected"] is False and status["providers"]["mock"]["available"] is False


def test_requires_login(client):
    assert client.get("/api/health/status").status_code == 401
    assert client.post("/api/health/sync", json={}).status_code == 401


def test_sync_is_idempotent_keeps_missing_as_null_and_feeds_fatigue(auth_client, isolated_db, mock_on):
    assert auth_client.post("/api/health/connect", json={"provider": "mock"}).status_code == 200

    first = auth_client.post("/api/health/sync", json={"days": 15}).get_json()
    # every 5th day has no record: 15 days -> 12 records
    assert first["records_returned"] == 12 and first["inserted"] == 12 and first["updated"] == 0
    second = auth_client.post("/api/health/sync", json={"days": 15}).get_json()
    assert second["inserted"] == 0 and second["updated"] == 12
    rows = _rows(isolated_db)
    assert len(rows) == 12 and {r["source"] for r in rows} == {"mock"}
    # days without heart-rate data store NULL, never 0
    no_hr = [r for r in rows if r["resting_hr_bpm"] is None]
    assert no_hr and all(r["sleep_duration_min"] is not None for r in no_hr)
    assert not any(r["resting_hr_bpm"] == 0 for r in rows)

    status = auth_client.get("/api/health/status").get_json()
    assert status["connected"] and status["is_mock"] and status["record_count"] == 12
    assert status["last_sync_status"] == "ok" and status["last_sync_at"]

    with app_module.app.app_context():
        conn = db.get_db()
        user_id = conn.execute("SELECT id FROM users WHERE student_id = 'test_student'").fetchone()[0]
        fatigue = app_module.get_fatigue_estimate(conn, user_id)
        conn.close()
    assert fatigue["feature_sources"] == ["mock"]
    assert fatigue["features_available"] >= 10


def test_sync_rejects_bad_days(auth_client, mock_on):
    auth_client.post("/api/health/connect", json={"provider": "mock"})
    assert auth_client.post("/api/health/sync", json={"days": 0}).status_code == 400
    assert auth_client.post("/api/health/sync", json={"days": 91}).status_code == 400
    assert auth_client.post("/api/health/sync", json={"days": "x"}).status_code == 400


def test_disconnect_deletes_only_imported_rows_and_users_are_isolated(auth_client, make_client, isolated_db, mock_on):
    other = make_client()
    other.post("/register", json={"student_id": "other_student", "password": "OtherPassword123!"})
    for c in (auth_client, other):
        c.post("/api/health/connect", json={"provider": "mock"})
        c.post("/api/health/sync", json={"days": 10})  # always exactly 2 gap days -> 8 records

    conn = sqlite3.connect(isolated_db)
    uid = conn.execute("SELECT id FROM users WHERE student_id = 'test_student'").fetchone()[0]
    conn.execute("INSERT INTO health_records (user_id, record_date, sleep_duration_min) VALUES (?, '2020-01-01', 420)", (uid,))
    conn.commit()
    conn.close()

    out = auth_client.post("/api/health/disconnect", json={}).get_json()
    assert out["deleted_records"] == 8 and out["connected"] is False
    remaining = _rows(isolated_db, "WHERE user_id = ?", uid)
    assert [r["source"] for r in remaining] == ["wearable"]  # legacy/manual row kept
    assert other.get("/api/health/status").get_json()["record_count"] == 8


def test_profile_update_cannot_fake_connection(auth_client):
    auth_client.put("/api/profile", json={"google_health_connected": True})
    assert auth_client.get("/api/profile").get_json()["google_health_connected"] is False
