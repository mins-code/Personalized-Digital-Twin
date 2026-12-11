"""Shared pytest fixtures for CogniSync backend tests."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Callable

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import db  # noqa: E402
import app as app_module  # noqa: E402
import routing_provider  # noqa: E402


@pytest.fixture()
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    """Point CogniSync at an isolated temporary SQLite DB and uploads dir."""
    db_file = tmp_path / "test_cognisync.db"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("COGNISYNC_DB_PATH", str(db_file))
    monkeypatch.setattr(db, "DB_PATH", str(db_file))
    monkeypatch.setattr(app_module.app, "config", {
        **app_module.app.config,
        "TESTING": True,
        "UPLOAD_FOLDER": str(upload_dir),
    })
    monkeypatch.delenv("TOMTOM_API_KEY", raising=False)
    routing_provider.reset_quota_guard()

    db.init_db(str(db_file))
    return str(db_file)


@pytest.fixture()
def flask_app(isolated_db: str):
    app_module.app.config["TESTING"] = True
    return app_module.app


@pytest.fixture()
def client(flask_app):
    return flask_app.test_client()


@pytest.fixture()
def make_client(flask_app) -> Callable[[], object]:
    """Factory creating independent Flask test clients with separate cookie jars."""
    def _factory():
        return flask_app.test_client()
    return _factory


@pytest.fixture()
def auth_client(client):
    resp = client.post(
        "/register",
        json={"student_id": "test_student", "password": "TestPassword123!"},
    )
    assert resp.status_code == 200, resp.get_json()
    return client
