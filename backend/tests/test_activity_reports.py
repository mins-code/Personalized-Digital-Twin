"""Tests for in-app study_events logging, candidate_sessions workflow, and content_reports CRUD."""

from __future__ import annotations


def test_study_events_and_candidate_session_grouping(auth_client):
    # Unsupported event type rejected
    bad = auth_client.post("/api/study-events", json={"event_type": "invalid_event"})
    assert bad.status_code == 400

    # First event creates a new pending candidate session
    r1 = auth_client.post(
        "/api/study-events",
        json={
            "event_type": "pdf_view",
            "subject": "Algorithms",
            "topic": "Graphs",
            "timestamp": "2026-04-10T10:00:00Z",
            "active_seconds": 300,
        },
    )
    assert r1.status_code == 200
    d1 = r1.get_json()
    assert d1["created_new_candidate"] is True
    cid1 = d1["candidate_session"]["id"]
    assert d1["candidate_session"]["event_count"] == 1
    assert d1["candidate_session"]["active_duration_min"] == 5.0

    # Second event 10 minutes later (<= 20 min gap, same subject) merges into same candidate
    r2 = auth_client.post(
        "/api/study-events",
        json={
            "event_type": "study_ping",
            "subject": "Algorithms",
            "topic": "Graphs",
            "timestamp": "2026-04-10T10:10:00Z",
            "active_seconds": 600,
            "idle_seconds": 60,
        },
    )
    assert r2.status_code == 200
    d2 = r2.get_json()
    assert d2["created_new_candidate"] is False
    assert d2["candidate_session"]["id"] == cid1
    assert d2["candidate_session"]["event_count"] == 2
    assert d2["candidate_session"]["active_duration_min"] == 15.0
    assert d2["candidate_session"]["idle_duration_min"] == 1.0

    # Third event > 20 minutes later creates a brand new candidate session
    r3 = auth_client.post(
        "/api/study-events",
        json={
            "event_type": "summary_request",
            "subject": "Algorithms",
            "topic": "Dynamic Programming",
            "timestamp": "2026-04-10T10:45:00Z",
            "active_seconds": 480,
        },
    )
    assert r3.status_code == 200
    d3 = r3.get_json()
    assert d3["created_new_candidate"] is True
    cid2 = d3["candidate_session"]["id"]
    assert cid2 != cid1

    # List pending candidates
    listed = auth_client.get("/api/candidate-sessions").get_json()
    assert len(listed["candidate_sessions"]) == 2

    # Confirm candidate 1 with edited duration and sleep_hours
    conf = auth_client.post(
        f"/api/candidate-sessions/{cid1}/confirm",
        json={"subject": "Algorithms", "topic": "BFS/DFS", "duration_min": 25, "sleep_hours": 7.5},
    )
    assert conf.status_code == 200
    conf_data = conf.get_json()
    assert conf_data["success"] is True
    assert conf_data["duration_min"] == 25.0

    # Double-confirm rejected with 409
    assert auth_client.post(f"/api/candidate-sessions/{cid1}/confirm", json={"subject": "Algorithms"}).status_code == 409

    # Confirmed study session appears in study-sessions list
    sessions = auth_client.get("/api/study-sessions").get_json()["sessions"]
    assert any(s["id"] == conf_data["session_id"] and s["topic"] == "BFS/DFS" for s in sessions)

    # Dismiss candidate 2
    dism = auth_client.post(f"/api/candidate-sessions/{cid2}/dismiss")
    assert dism.status_code == 200

    # Pending list is now empty
    assert auth_client.get("/api/candidate-sessions").get_json()["candidate_sessions"] == []


def test_content_reports_create_and_list(auth_client):
    # Validation checks
    assert auth_client.post("/api/content-reports", json={"content_type": "bad_type", "reason": "Wrong"}).status_code == 400
    assert auth_client.post("/api/content-reports", json={"content_type": "summary", "reason": ""}).status_code == 400

    # Create summary report and quiz_question report
    r1 = auth_client.post(
        "/api/content-reports",
        json={
            "content_type": "summary",
            "subject": "Biology",
            "topic": "Mitosis",
            "reference_id": "sum-1",
            "content_excerpt": "Mitosis produces 4 haploid cells.",
            "reason": "Factually incorrect",
            "details": "Mitosis produces 2 diploid daughter cells, not 4 haploid cells.",
        },
    )
    assert r1.status_code == 200
    assert r1.get_json()["report"]["content_type"] == "summary"

    r2 = auth_client.post(
        "/api/content-reports",
        json={
            "content_type": "quiz_question",
            "subject": "Algorithms",
            "topic": "Sorting",
            "reference_id": "q-42",
            "reason": "Ambiguous answer choices",
        },
    )
    assert r2.status_code == 200

    listed = auth_client.get("/api/content-reports")
    assert listed.status_code == 200
    reports = listed.get_json()["reports"]
    assert len(reports) == 2
    assert {r["content_type"] for r in reports} == {"summary", "quiz_question"}
