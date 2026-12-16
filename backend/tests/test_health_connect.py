"""Health Connect push: server-side feature computation and the /api/health/push lifecycle."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from health_features import PayloadError, compute_daily_features
from models import FATIGUE_FEATURES

DAY = "2026-12-14"


def _t(day, hh, mm=0):
    return f"{day}T{hh:02d}:{mm:02d}:00"


def _full_day(day=DAY):
    base = datetime.fromisoformat(f"{day}T00:00:00")
    steps = [{"start": (base + timedelta(hours=8, minutes=m)).isoformat(),
              "end": (base + timedelta(hours=8, minutes=m + 1)).isoformat(), "count": 120} for m in range(30)]
    steps += [{"start": (base + timedelta(hours=12, minutes=m)).isoformat(),
               "end": (base + timedelta(hours=12, minutes=m + 1)).isoformat(), "count": 70} for m in range(60)]
    heart = [{"time": (base + timedelta(hours=6, minutes=m)).isoformat(),
              "bpm": 120 if 120 <= m < 240 else 70} for m in range(960)]  # 06:00-22:00, 08:00-10:00 high
    prev = (date.fromisoformat(day) - timedelta(days=1)).isoformat()
    sleep = [{"start": _t(prev, 23), "end": _t(day, 7), "stages": [
        {"start": _t(prev, 23), "end": _t(prev, 23, 20), "stage": "awake_in_bed"},
        {"start": _t(prev, 23, 20), "end": _t(day, 3), "stage": "light"},
        {"start": _t(day, 3), "end": _t(day, 3, 10), "stage": "awake"},
        {"start": _t(day, 3, 10), "end": _t(day, 7), "stage": "deep"}]}]
    return {"record_date": day, "steps": steps, "heart_rate": heart,
            "resting_heart_rate": 60, "sleep_sessions": sleep}


def test_full_day_matches_training_definitions():
    f = compute_daily_features(_full_day())
    assert f["provider_record_id"] == f"hc-{DAY}"
    assert f["total_steps"] == 7800 and f["mvpa_minutes"] == 30 and f["active_minutes"] == 90
    assert f["peak_activity_intensity"] == 3600            # best 30-minute window
    assert f["sedentary_minutes"] == 960 - 90              # worn minutes below 50 steps/min
    assert f["fitbit_wear_fraction"] == pytest.approx(960 / 1440, abs=1e-4)
    assert f["sleep_duration_min"] == 450 and f["sleep_onset_latency_min"] == 20
    assert f["sleep_efficiency_pct"] == pytest.approx(93.75, abs=0.06)
    assert f["sleep_fragmentation_index"] == pytest.approx(30 / 480, abs=1e-4)
    assert f["resting_hr_bpm"] == 60 and f["hr_mean_bpm"] == pytest.approx(76.25, abs=0.01)
    assert f["hr_range_bpm"] == 50                          # p95 120, p5 70
    assert f["hr_elevation_ratio"] == pytest.approx(76.25 / 60, abs=1e-3)
    assert f["hr_high_intensity_frac"] == pytest.approx(120 / 960, abs=1e-3)
    assert 0.5 < f["hr_temporal_consistency"] <= 1
    assert all(f[k] is not None for k in FATIGUE_FEATURES)


def test_missing_detail_stays_missing():
    coarse = compute_daily_features({
        "record_date": DAY, "steps": [{"start": _t(DAY, 0), "end": _t(DAY, 23, 59), "count": 9000}],
        "heart_rate": [{"time": _t(DAY, 9), "bpm": 80}],
        "sleep_sessions": [{"start": _t(DAY, 0), "end": _t(DAY, 7)}]})
    assert coarse["total_steps"] == 9000 and coarse["mvpa_minutes"] is None  # one daily total: no intensity
    assert coarse["hr_mean_bpm"] is None and coarse["resting_hr_bpm"] is None  # too few HR minutes
    assert coarse["sleep_duration_min"] == 420 and coarse["sleep_efficiency_pct"] is None  # no stages
    empty = compute_daily_features({"record_date": DAY})
    assert all(empty[k] is None for k in FATIGUE_FEATURES)


@pytest.mark.parametrize("bad", [
    {"record_date": "14-12-2026"},
    {"record_date": DAY, "heart_rate": [{"time": _t(DAY, 9), "bpm": 400}]},
    {"record_date": DAY, "steps": [{"start": _t(DAY, 9), "end": _t(DAY, 8), "count": 5}]},
    {"record_date": DAY, "sleep_sessions": [{"start": _t(DAY, 0), "end": _t(DAY, 7),
                                             "stages": [{"start": _t(DAY, 0), "end": _t(DAY, 1), "stage": "dreaming"}]}]},
    {"record_date": DAY, "steps": "lots"},
])
def test_bad_payloads_rejected(bad):
    with pytest.raises(PayloadError):
        compute_daily_features(bad)


def test_push_lifecycle(auth_client, monkeypatch):
    today = date.today()
    days = [_full_day((today - timedelta(days=d)).isoformat()) for d in (1, 2)]

    assert auth_client.post("/api/health/push", json={"days": days}).status_code == 409  # not connected
    assert auth_client.post("/api/health/connect", json={"provider": "health_connect"}).status_code == 200

    first = auth_client.post("/api/health/push", json={"days": days}).get_json()
    assert first["inserted"] == 2 and first["updated"] == 0 and first["record_count"] == 2
    assert len(first["features_computed"][days[0]["record_date"]]) == 16
    again = auth_client.post("/api/health/push", json={"days": days}).get_json()
    assert again["inserted"] == 0 and again["updated"] == 2

    sync = auth_client.post("/api/health/sync", json={})
    assert sync.status_code == 409
    assert auth_client.get("/api/health/status").get_json()["last_sync_status"] == "ok"

    assert auth_client.post("/api/health/push", json={"days": [days[0], days[0]]}).status_code == 400
    assert auth_client.post("/api/health/push", json={"days": [_full_day("2020-01-01")]}).status_code == 400
    assert auth_client.post("/api/health/push", json={"days": [days[0]] * 32}).status_code == 400
    assert auth_client.post("/api/health/push", json={"days": []}).status_code == 400

    meta = auth_client.get("/api/dashboard-meta").get_json()
    assert meta["fatigue_estimate"]["feature_sources"] == ["health_connect"]

    out = auth_client.post("/api/health/disconnect", json={}).get_json()
    assert out["deleted_records"] == 2


def test_push_refused_for_server_pull_provider(auth_client, monkeypatch):
    monkeypatch.setenv("COGNISYNC_HEALTH_MOCK", "1")
    auth_client.post("/api/health/connect", json={"provider": "mock"})
    assert auth_client.post("/api/health/push", json={"days": [_full_day()]}).status_code == 409
