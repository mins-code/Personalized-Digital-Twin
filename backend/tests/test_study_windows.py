"""Study-window recommendations: planning horizon, commute blocks, weekday handling."""

from __future__ import annotations

from models import recommend_study_windows

MONDAY = "2026-04-13"
EVENTS = [
    {"event_type": "class", "day_of_week": 0, "start_time": "09:00", "end_time": "11:00"},  # Mondays
    {"event_type": "lab", "day_of_week": 1, "start_time": "14:00", "end_time": "16:00"},    # Tuesdays
    {"event_type": "exam", "event_date": "2026-04-15", "start_time": "10:00", "end_time": "12:00"},
]


def _starts(windows, day):
    return [w["start_time"] for w in windows if w["date"] == day]


def test_commute_blocks_time_around_classes():
    without = _starts(recommend_study_windows(EVENTS, MONDAY), MONDAY)
    with_commute = _starts(recommend_study_windows(EVENTS, MONDAY, commute_one_way_min=30), MONDAY)
    assert "11:00" in without and "11:00" not in with_commute  # 11:00-11:30 is the trip home
    assert "12:00" in with_commute and "08:00" not in with_commute
    assert "commute" in recommend_study_windows(EVENTS, MONDAY, commute_one_way_min=30)[0]["reason"]


def test_horizon_and_events_only_block_their_own_day():
    windows = recommend_study_windows(EVENTS, MONDAY, days=3, commute_one_way_min=30)
    assert sorted({w["date"] for w in windows}) == ["2026-04-13", "2026-04-14", "2026-04-15"]
    tuesday = _starts(windows, "2026-04-14")
    assert "13:00" not in tuesday and "16:00" in tuesday and "09:00" in tuesday  # lab only; no class, no commute
    wednesday = _starts(windows, "2026-04-15")
    assert "10:00" not in wednesday and "12:00" in wednesday
    assert len(_starts(recommend_study_windows(EVENTS, "2026-04-16"), "2026-04-16")) == 14  # free Thursday


def test_dashboard_window_days_param(auth_client):
    one = auth_client.get("/api/dashboard-meta").get_json()
    week = auth_client.get("/api/dashboard-meta?window_days=7").get_json()
    clamped = auth_client.get("/api/dashboard-meta?window_days=99").get_json()
    assert one["window_days"] == 1 and len({w["date"] for w in one["recommended_windows"]}) == 1
    assert week["window_days"] == 7 and len({w["date"] for w in week["recommended_windows"]}) == 7
    assert clamped["window_days"] == 7


def test_dashboard_future_date_view(auth_client):
    from datetime import date, timedelta
    auth_client.post("/api/academic-events", json={
        "title": "Lecture", "subject": "Algorithms", "event_type": "class",
        "day_of_week": (date.today() + timedelta(days=1)).weekday(), "start_time": "09:00", "end_time": "11:00"})
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    today_view = auth_client.get("/api/dashboard-meta").get_json()
    tomorrow_view = auth_client.get(f"/api/dashboard-meta?date={tomorrow}").get_json()
    assert tomorrow_view["view_date"] == tomorrow
    assert tomorrow_view["workload_metrics"]["class_hours_day"] == 2.0
    assert today_view["workload_metrics"]["class_hours_day"] == 0
    assert {w["date"] for w in tomorrow_view["recommended_windows"]} == {tomorrow}
    assert auth_client.get("/api/dashboard-meta?date=2000-01-01").status_code == 400
    assert auth_client.get("/api/dashboard-meta?date=soon").status_code == 400


def test_manual_class_overlap_is_rejected(auth_client):
    base = {'title': 'OS lecture', 'event_type': 'class', 'day_of_week': 0, 'start_time': '09:00', 'end_time': '12:00'}
    assert auth_client.post('/api/academic-events', json=base).status_code == 200
    clash = auth_client.post('/api/academic-events', json={**base, 'title': 'Lab', 'start_time': '10:00', 'end_time': '11:00'})
    assert clash.status_code == 400 and clash.get_json()['issues'][0]['type'] == 'overlap'
    later = auth_client.post('/api/academic-events', json={**base, 'title': 'Lab', 'start_time': '12:00', 'end_time': '13:00'})
    assert later.status_code == 200
