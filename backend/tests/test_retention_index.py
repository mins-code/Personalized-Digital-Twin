"""Retention scenario index: configurable weights, contributions, completeness, commute rule."""

from __future__ import annotations

import pytest

from app import INDEX_COMPONENTS, parse_index_weights

MONDAY = "2026-04-13"


def test_default_weights_are_equal_and_custom_weights_normalise():
    assert parse_index_weights(None) == {k: 0.25 for k in INDEX_COMPONENTS}
    w = parse_index_weights({"score_model_context": 2, "fatigue_readiness": 1, "timetable_availability": 1})
    assert w == {"score_model_context": 0.5, "fatigue_readiness": 0.25,
                 "timetable_availability": 0.25, "commute_time_availability": 0.0}


@pytest.mark.parametrize("bad", [{"made_up": 1}, {"fatigue_readiness": -1}, {"fatigue_readiness": 0},
                                 {"fatigue_readiness": "x"}, [1, 2], {"fatigue_readiness": float("nan")}])
def test_bad_weights_rejected(bad, auth_client):
    with pytest.raises(ValueError):
        parse_index_weights(bad)
    resp = auth_client.post("/api/retention-scenario", json={"study_hour": 9, "weights": bad})
    assert resp.status_code == 400


def test_missing_components_explained_and_commute_counted_per_trip(auth_client):
    auth_client.post("/api/academic-events", json={
        "title": "Lecture", "subject": "Algorithms", "event_type": "class",
        "day_of_week": 0, "start_time": "09:00", "end_time": "11:00"})

    def run(**extra):
        resp = auth_client.post("/api/retention-scenario", json={
            "study_hour": 14, "study_duration": 1, "subject_difficulty": 3,
            "reference_date": MONDAY, "commute_duration_min": 60, **extra})
        assert resp.status_code == 200, resp.get_json()
        return resp.get_json()

    two_way = run()
    one_way = run(commute_trips_per_day=1)
    assert two_way["commute_rule"] == {"one_way_duration_min": 60.0, "trips_per_day": 2, "daily_commute_min": 120.0}
    # 16 waking hours - 2h class - commute
    assert two_way["available_study_hours"] == 12.0 and one_way["available_study_hours"] == 13.0

    assert two_way["retention_index"] is None
    assert set(two_way["missing_components"]) >= {"score_model_context", "fatigue_readiness"}
    assert set(two_way["components"]) | set(two_way["missing_components"]) == set(INDEX_COMPONENTS)
    for key, value in two_way["components"].items():
        assert two_way["contributions"][key] == round(0.25 * value, 1)

    assert auth_client.post("/api/retention-scenario",
                            json={"study_hour": 9, "commute_trips_per_day": 7}).status_code == 400


def test_full_index_is_weighted_sum_on_demo_data(tmp_path, monkeypatch):
    import app as app_module
    import db
    import seed_demo

    demo_db = str(tmp_path / "demo.db")
    seed_demo.seed_demo_database(demo_db, quiet=True)
    monkeypatch.setenv("COGNISYNC_DB_PATH", demo_db)
    monkeypatch.setattr(db, "DB_PATH", demo_db)
    client = app_module.app.test_client()
    assert client.post("/login", json={"student_id": seed_demo.DEMO_STUDENT_ID,
                                       "password": seed_demo.DEMO_PASSWORD}).status_code == 200

    weights = {"score_model_context": 3, "fatigue_readiness": 1, "timetable_availability": 0,
               "commute_time_availability": 0}
    out = client.post("/api/retention-scenario", json={"study_hour": 10, "study_duration": 1.5,
                                                       "weights": weights}).get_json()
    if out["fatigue_estimate"]["status"] != "prediction":
        pytest.skip("fatigue model artifact not present (fatigue_model/models is gitignored)")
    assert out["missing_components"] == {}
    comps = out["components"]
    expected = 0.75 * comps["score_model_context"] + 0.25 * comps["fatigue_readiness"]
    assert out["retention_index"] == pytest.approx(expected, abs=0.06)
    assert out["contributions"]["timetable_availability"] == 0.0
