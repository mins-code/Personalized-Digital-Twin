"""Compute the 16 fatigue-model inputs from one day of raw Health Connect records.

Definitions follow fatigue_model/docs/engineered_feature.md (the training
features), so a phone sends raw records and the server derives every feature
the same way for every student. A feature that the day's data cannot support
is None (missing), never 0 or a guess.

Payload for one day (all timestamps ISO 8601 with offset; minutes are bucketed
in the timezone of each timestamp, so the phone should send local times):
    {"record_date": "2026-12-14",
     "steps": [{"start": ..., "end": ..., "count": 120}, ...],          # StepsRecord
     "heart_rate": [{"time": ..., "bpm": 72}, ...],                       # HeartRateRecord samples
     "resting_heart_rate": 61,                                            # RestingHeartRateRecord
     "sleep_sessions": [{"start": ..., "end": ...,                         # SleepSessionRecord
                         "stages": [{"start": ..., "end": ..., "stage": "deep"}, ...]}]}
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, List, Optional

import numpy as np

from models import FATIGUE_FEATURES

MINUTES_PER_DAY = 1440
ASLEEP_STAGES = {"light", "deep", "rem", "sleeping"}
AWAKE_STAGES = {"awake", "awake_in_bed"}
SLEEP_STAGES = ASLEEP_STAGES | AWAKE_STAGES | {"out_of_bed", "unknown"}
MAX_STEP_INTERVAL_MIN = 5    # coarser step records cannot give per-minute intensity
MIN_HR_MINUTES = 60          # fewer heart-rate minutes than this: HR features missing
SEDENTARY_MAX_SPM, LIGHT_MAX_SPM = 50, 100  # steps/min bands from the training data


class PayloadError(ValueError):
    pass


def _ts(value: Any, field: str) -> datetime:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        raise PayloadError(f"{field} must be an ISO 8601 timestamp.")


def _num(value: Any, field: str, low: float, high: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise PayloadError(f"{field} must be a number.")
    if not low <= number <= high:
        raise PayloadError(f"{field} must be between {low} and {high}.")
    return number


def _minute_of_day(ts: datetime, day: date) -> Optional[int]:
    if ts.date() != day:
        return None
    return ts.hour * 60 + ts.minute


def _steps_features(steps: List[Dict[str, Any]], day: date, worn: np.ndarray) -> Dict[str, Any]:
    out = dict.fromkeys(("total_steps", "active_minutes", "mvpa_minutes", "sedentary_minutes",
                         "peak_activity_intensity"))
    if not steps:
        return out
    per_minute = np.zeros(MINUTES_PER_DAY)
    fine_grained = True
    total = 0.0
    for i, rec in enumerate(steps):
        start, end = _ts(rec.get("start"), f"steps[{i}].start"), _ts(rec.get("end"), f"steps[{i}].end")
        count = _num(rec.get("count"), f"steps[{i}].count", 0, 100000)
        if end <= start:
            raise PayloadError(f"steps[{i}] must end after it starts.")
        if start.date() != day:
            continue
        total += count
        length = max(1, round((end - start).total_seconds() / 60))
        fine_grained &= length <= MAX_STEP_INTERVAL_MIN
        first = _minute_of_day(start, day)
        last = min(MINUTES_PER_DAY, first + length)
        per_minute[first:last] += count / length  # shortcut: spread evenly within a short interval
        worn[first:last] = True
    out["total_steps"] = total
    if fine_grained:
        light = (per_minute >= SEDENTARY_MAX_SPM) & (per_minute <= LIGHT_MAX_SPM)
        mvpa = per_minute > LIGHT_MAX_SPM
        out["mvpa_minutes"] = float(mvpa.sum())
        out["active_minutes"] = float((light | mvpa).sum())
        out["sedentary_minutes"] = float((worn & (per_minute < SEDENTARY_MAX_SPM)).sum())
        out["peak_activity_intensity"] = float(np.convolve(per_minute, np.ones(30), "valid").max())
    return out


def _hr_features(samples: List[Dict[str, Any]], resting: Optional[float], day: date):
    """Return (features, minutes-with-HR mask)."""
    out = dict.fromkeys(("resting_hr_bpm", "hr_mean_bpm", "hr_range_bpm", "hr_elevation_ratio",
                         "hr_high_intensity_frac", "hr_temporal_consistency"))
    out["resting_hr_bpm"] = resting
    sums, counts = np.zeros(MINUTES_PER_DAY), np.zeros(MINUTES_PER_DAY)
    for i, rec in enumerate(samples):
        minute = _minute_of_day(_ts(rec.get("time"), f"heart_rate[{i}].time"), day)
        bpm = _num(rec.get("bpm"), f"heart_rate[{i}].bpm", 25, 250)
        if minute is not None:
            sums[minute] += bpm
            counts[minute] += 1
    has_hr = counts > 0
    if has_hr.sum() < MIN_HR_MINUTES:
        return out, has_hr
    minute_hr = np.where(has_hr, sums / np.maximum(counts, 1), np.nan)
    values = minute_hr[has_hr]
    out["hr_mean_bpm"] = round(float(values.mean()), 2)
    out["hr_range_bpm"] = round(float(np.percentile(values, 95) - np.percentile(values, 5)), 2)
    if resting:
        out["hr_elevation_ratio"] = round(out["hr_mean_bpm"] / resting, 4)
        out["hr_high_intensity_frac"] = round(float((values > 1.5 * resting).mean()), 4)
    # shortcut: Pearson lag-10-minute autocorrelation over minutes with HR at both ends;
    # the training column came from Evidation's own implementation, which is not published.
    a, b = minute_hr[:-10], minute_hr[10:]
    both = ~np.isnan(a) & ~np.isnan(b)
    if both.sum() >= MIN_HR_MINUTES and np.std(a[both]) > 0 and np.std(b[both]) > 0:
        out["hr_temporal_consistency"] = round(float(np.corrcoef(a[both], b[both])[0, 1]), 4)
    return out, has_hr


def _sleep_features(sessions: List[Dict[str, Any]]) -> Dict[str, Any]:
    out = dict.fromkeys(("sleep_duration_min", "sleep_efficiency_pct", "sleep_fragmentation_index",
                         "sleep_onset_latency_min"))
    if not sessions:
        return out
    parsed = []
    for i, sess in enumerate(sessions):
        start, end = _ts(sess.get("start"), f"sleep_sessions[{i}].start"), _ts(sess.get("end"), f"sleep_sessions[{i}].end")
        if end <= start:
            raise PayloadError(f"sleep_sessions[{i}] must end after it starts.")
        stages = []
        for j, st in enumerate(sess.get("stages") or []):
            kind = str(st.get("stage") or "").lower()
            if kind not in SLEEP_STAGES:
                raise PayloadError(f"sleep_sessions[{i}].stages[{j}].stage must be one of {sorted(SLEEP_STAGES)}.")
            s0 = _ts(st.get("start"), f"sleep_sessions[{i}].stages[{j}].start")
            s1 = _ts(st.get("end"), f"sleep_sessions[{i}].stages[{j}].end")
            stages.append((s0, (s1 - s0).total_seconds() / 60, kind))
        parsed.append((start, (end - start).total_seconds() / 60, sorted(stages)))

    if not all(stages for _, _, stages in parsed):
        # Without stages only the time asleep can be taken (whole session counted as asleep).
        out["sleep_duration_min"] = round(sum(length for _, length, _ in parsed), 1)
        return out
    asleep = sum(m for _, _, stages in parsed for _, m, k in stages if k in ASLEEP_STAGES)
    awake = sum(m for _, _, stages in parsed for _, m, k in stages if k in AWAKE_STAGES)
    out["sleep_duration_min"] = round(asleep, 1)
    if asleep + awake > 0:
        out["sleep_fragmentation_index"] = round(awake / (asleep + awake), 4)
    start, length, stages = max(parsed, key=lambda p: p[1])  # main sleep = longest session
    in_bed = length - sum(m for _, m, k in stages if k == "out_of_bed")
    main_asleep = sum(m for _, m, k in stages if k in ASLEEP_STAGES)
    if in_bed > 0:
        out["sleep_efficiency_pct"] = round(100 * main_asleep / in_bed, 1)
    first_sleep = next((s for s, _, k in stages if k in ASLEEP_STAGES), None)
    if first_sleep is not None:
        out["sleep_onset_latency_min"] = round(max(0.0, (first_sleep - start).total_seconds() / 60), 1)
    return out


def compute_daily_features(day_payload: Dict[str, Any]) -> Dict[str, Any]:
    """Return {"record_date", "provider_record_id", <16 fatigue features>} for one day."""
    if not isinstance(day_payload, dict):
        raise PayloadError("Each day must be an object.")
    try:
        day = date.fromisoformat(str(day_payload.get("record_date")))
    except ValueError:
        raise PayloadError("record_date must be YYYY-MM-DD.")
    for key in ("steps", "heart_rate", "sleep_sessions"):
        if not isinstance(day_payload.get(key, []), list):
            raise PayloadError(f"{key} must be a list.")
    resting = day_payload.get("resting_heart_rate")
    resting = None if resting in (None, "") else _num(resting, "resting_heart_rate", 25, 150)

    hr, worn = _hr_features(day_payload.get("heart_rate", []), resting, day)
    # Steps also mark worn minutes; sedentary time counts only minutes the device recorded.
    steps = _steps_features(day_payload.get("steps", []), day, worn)
    features = {**_sleep_features(day_payload.get("sleep_sessions", [])), **steps, **hr,
                # proxy for Fitbit's worn-minutes count: minutes with any HR or step record
                "fitbit_wear_fraction": round(float(worn.sum()) / MINUTES_PER_DAY, 4) if worn.any() else None}
    assert set(features) == set(FATIGUE_FEATURES)
    return {"record_date": day.isoformat(), "provider_record_id": f"hc-{day.isoformat()}", **features}
