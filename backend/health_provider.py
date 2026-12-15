"""Health data providers for wearable sync (PRD §6.2).

Only a deterministic mock provider exists today. It lets the connect -> sync ->
fatigue -> disconnect lifecycle be exercised without a Google account. The live
Google Health provider is deliberately not implemented until the API/scope
proof of concept in HANDOFF.md §3 is done.
"""

from __future__ import annotations

import os
import random
from datetime import date, timedelta
from typing import Any, Dict, List

from models import FATIGUE_FEATURES

HR_FEATURES = ("resting_hr_bpm", "hr_mean_bpm", "hr_range_bpm", "hr_elevation_ratio",
               "hr_high_intensity_frac", "hr_temporal_consistency")

# Plausible daily ranges in the units of health_records / FATIGUE_FEATURES.
_MOCK_RANGES = {
    "sleep_duration_min": (330, 500), "sleep_efficiency_pct": (78, 96),
    "sleep_fragmentation_index": (0.05, 0.35), "sleep_onset_latency_min": (5, 35),
    "total_steps": (2500, 13000), "active_minutes": (20, 140), "mvpa_minutes": (5, 70),
    "sedentary_minutes": (480, 820), "peak_activity_intensity": (2.0, 9.0),
    "resting_hr_bpm": (52, 72), "hr_mean_bpm": (62, 88), "hr_range_bpm": (35, 95),
    "hr_elevation_ratio": (1.0, 1.6), "hr_high_intensity_frac": (0.0, 0.12),
    "hr_temporal_consistency": (0.45, 0.92), "fitbit_wear_fraction": (0.6, 1.0),
}
assert set(_MOCK_RANGES) == set(FATIGUE_FEATURES)


class HealthProviderError(Exception):
    """Provider could not be used (not configured, not implemented, or failed)."""

    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


def mock_enabled() -> bool:
    # Mock data must stay out of real accounts unless a developer turns it on.
    return os.environ.get("COGNISYNC_HEALTH_MOCK", "").strip().lower() in ("1", "true", "yes")


def provider_info() -> Dict[str, Dict[str, Any]]:
    return {
        "mock": {"available": mock_enabled(),
                 "label": "Demo wearable (generated data)",
                 "note": "Deterministic sample data for development. Set COGNISYNC_HEALTH_MOCK=1 to enable."},
        "health_connect": {"available": True, "push": True,
                           "label": "Android Health Connect (via the CogniSync phone app)",
                           "note": "The phone app reads Health Connect and sends each day to /api/health/push; "
                                   "the server computes the fatigue inputs. Works with any band whose app writes to Health Connect."},
        "google": {"available": False,
                   "label": "Google Health",
                   "note": "Not implemented yet: needs the Google Health API proof of concept, OAuth client and scope review."},
    }


def check_available(provider: str) -> None:
    info = provider_info().get(provider)
    if info is None:
        raise HealthProviderError(f"Unknown health provider '{provider}'.", 400)
    if provider == "google":
        raise HealthProviderError(info["note"], 501)
    if not info["available"]:
        raise HealthProviderError(info["note"], 403)


def fetch_daily_records(provider: str, user_id: int, start: date, end: date) -> List[Dict[str, Any]]:
    """Return one dict per day the provider has data for, oldest first.

    Missing measurements are None, never zero, and a day without data is absent.
    """
    check_available(provider)
    if provider_info()[provider].get("push"):
        raise HealthProviderError("This source is sent from the phone app; there is nothing for the server to fetch.", 409)
    records = []
    day = start
    while day <= end:
        rng = random.Random(f"{user_id}:{day.isoformat()}")
        if day.toordinal() % 5 != 0:  # every 5th day: device not worn, no record
            values = {name: round(rng.uniform(lo, hi), 3) for name, (lo, hi) in _MOCK_RANGES.items()}
            if day.toordinal() % 3 == 0:  # some days: no heart-rate data returned
                values.update({name: None for name in HR_FEATURES})
            records.append({"record_date": day.isoformat(),
                            "provider_record_id": f"mock-{user_id}-{day.isoformat()}",
                            **values})
        day += timedelta(days=1)
    return records
