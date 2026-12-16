"""Tests for timetable bug fixes: Sunday classes, manual events CRUD, schedule conflicts, and weekday conflict checks."""

from __future__ import annotations

import db
from models import calculate_workload_metrics


def test_sunday_classes_and_manual_events_crud(auth_client):
    # Create a Sunday recurring class (day_of_week == 6)
    create = auth_client.post(
        "/api/academic-events",
        json={
            "title": "Sunday Lab Review",
            "subject": "Chemistry",
            "event_type": "class",
            "day_of_week": 6,
            "start_time": "14:00",
            "end_time": "16:00",
        },
    )
    assert create.status_code == 200
    event_id = create.get_json()["event_id"]

    # Fetch and verify Sunday class is stored with day_of_week == 6
    events = auth_client.get("/api/academic-events").get_json()["events"]
    assert len(events) == 1
    assert events[0]["day_of_week"] == 6
    assert events[0]["schedule_id"] is None

    # Workload counts Sunday class on a Sunday (2026-04-12 is Sunday), NOT on Monday (2026-04-13)
    sun_workload = calculate_workload_metrics(events, reference_date="2026-04-12")
    mon_workload = calculate_workload_metrics(events, reference_date="2026-04-13")
    assert sun_workload["class_hours_day"] == 2.0
    assert sun_workload["class_count_day"] == 1
    assert mon_workload["class_hours_day"] == 0.0

    # Update manual event via PUT
    upd = auth_client.put(
        f"/api/academic-events/{event_id}",
        json={
            "title": "Sunday Evening Review",
            "subject": "Chemistry",
            "event_type": "class",
            "day_of_week": 6,
            "start_time": "15:00",
            "end_time": "16:30",
        },
    )
    assert upd.status_code == 200
    updated_events = auth_client.get("/api/academic-events").get_json()["events"]
    assert updated_events[0]["title"] == "Sunday Evening Review"
    assert updated_events[0]["start_time"] == "15:00"

    # Delete manual event via DELETE
    dele = auth_client.delete(f"/api/academic-events/{event_id}")
    assert dele.status_code == 200
    assert auth_client.get("/api/academic-events").get_json()["events"] == []


def test_add_schedule_event_rejects_overlap_on_active_schedule(auth_client, isolated_db):
    me = auth_client.get("/api/me").get_json()
    uid = me["id"]

    conn = db.get_db(isolated_db)
    cur = conn.execute(
        """
        INSERT INTO academic_schedules (user_id, title, category, filename, is_active)
        VALUES (?, 'Active Timetable', 'timetable', 'tt.pdf', 1)
        """,
        (uid,),
    )
    schedule_id = cur.lastrowid
    conn.execute(
        """
        INSERT INTO academic_events
            (user_id, title, subject, event_type, day_of_week, start_time, end_time,
             is_confirmed, source_doc, schedule_id, schedule_variant)
        VALUES (?, 'Algorithms', 'Algorithms', 'class', 0, '09:00', '10:30', 1, 'tt.pdf', ?, 'Section A')
        """,
        (uid, schedule_id),
    )
    conn.commit()
    conn.close()

    # Adding an overlapping Monday period to the active schedule variant must fail with 400
    overlap = auth_client.post(
        f"/api/academic-schedules/{schedule_id}/events",
        json={
            "title": "Conflicting Physics",
            "subject": "Physics",
            "event_type": "class",
            "day_of_week": 0,
            "start_time": "10:00",
            "end_time": "11:00",
            "variant": "Section A",
        },
    )
    assert overlap.status_code == 400
    assert overlap.get_json().get("issues")

    # Non-overlapping Monday period succeeds
    ok = auth_client.post(
        f"/api/academic-schedules/{schedule_id}/events",
        json={
            "title": "Non-overlapping Physics",
            "subject": "Physics",
            "event_type": "class",
            "day_of_week": 0,
            "start_time": "11:00",
            "end_time": "12:00",
            "variant": "Section A",
        },
    )
    assert ok.status_code == 200
    assert ok.get_json()["success"] is True


def test_retention_scenario_weekday_and_date_conflict_filtering(auth_client, isolated_db):
    # Add a Monday-only class (day_of_week = 0, 09:00-11:00)
    resp = auth_client.post(
        "/api/academic-events",
        json={
            "title": "Monday Morning Lecture",
            "subject": "Algorithms",
            "event_type": "class",
            "day_of_week": 0,
            "start_time": "09:00",
            "end_time": "11:00",
        },
    )
    assert resp.status_code == 200

    # 2026-04-13 is a Monday -> 09:00 study MUST conflict
    mon = auth_client.post(
        "/api/retention-scenario",
        json={"study_hour": 9, "study_duration": 1.0, "subject_difficulty": 3, "reference_date": "2026-04-13"},
    )
    assert mon.status_code == 200
    assert mon.get_json()["study_time_conflict"] is True

    # 2026-04-14 is a Tuesday -> Monday class must NOT conflict on Tuesday!
    tue = auth_client.post(
        "/api/retention-scenario",
        json={"study_hour": 9, "study_duration": 1.0, "subject_difficulty": 3, "reference_date": "2026-04-14"},
    )
    assert tue.status_code == 200
    assert tue.get_json()["study_time_conflict"] is False

    # Same Monday at 14:00 (outside 09:00-11:00) -> no conflict
    mon_afternoon = auth_client.post(
        "/api/retention-scenario",
        json={"study_hour": 14, "study_duration": 1.0, "subject_difficulty": 3, "reference_date": "2026-04-13"},
    )
    assert mon_afternoon.status_code == 200
    assert mon_afternoon.get_json()["study_time_conflict"] is False

    # Schedule valid_from / valid_to check: schedule active only in May should not conflict in April
    me = auth_client.get("/api/me").get_json()
    conn = db.get_db(isolated_db)
    cur = conn.execute(
        """
        INSERT INTO academic_schedules (user_id, title, category, filename, effective_from, effective_to, is_active)
        VALUES (?, 'May Schedule', 'timetable', 'may.pdf', '2026-05-01', '2026-05-31', 1)
        """,
        (me["id"],),
    )
    sched_id = cur.lastrowid
    conn.execute(
        """
        INSERT INTO academic_events
            (user_id, title, subject, event_type, day_of_week, start_time, end_time,
             is_confirmed, source_doc, schedule_id, schedule_variant)
        VALUES (?, 'May Tuesday Class', 'OS', 'class', 1, '13:00', '14:00', 1, 'may.pdf', ?, 'default')
        """,
        (me["id"], sched_id),
    )
    conn.commit()
    conn.close()

    # April Tuesday (2026-04-14) is outside May effective range -> False
    apr_tue = auth_client.post(
        "/api/retention-scenario",
        json={"study_hour": 13, "study_duration": 1.0, "subject_difficulty": 3, "reference_date": "2026-04-14"},
    )
    assert apr_tue.status_code == 200
    assert apr_tue.get_json()["study_time_conflict"] is False

    # May Tuesday (2026-05-05) is inside May effective range -> True
    may_tue = auth_client.post(
        "/api/retention-scenario",
        json={"study_hour": 13, "study_duration": 1.0, "subject_difficulty": 3, "reference_date": "2026-05-05"},
    )
    assert may_tue.status_code == 200
    assert may_tue.get_json()["study_time_conflict"] is True
