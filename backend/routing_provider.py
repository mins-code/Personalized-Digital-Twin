"""Zero-key OpenStreetMap/Photon/OSRM + optional TomTom live-traffic routing provider (PRD §6.5).

Default zero-key stack:
  - Geocoding: Photon (photon.komoot.io) with Nominatim (nominatim.openstreetmap.org) fallback.
  - Routing ETA: OSRM public routing API (router.project-osrm.org).

Optional live-traffic adapter:
  - If TOMTOM_API_KEY is configured in the backend environment, uses TomTom Search &
    TomTom Routing API (traffic=true, optional departAt). API keys are never exposed
    to clients or embedded in error messages / route_metadata.
"""

from __future__ import annotations

import os
import re
import threading
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any, Deque, Dict, List, Optional
from urllib.parse import quote

import requests

USER_AGENT = os.environ.get(
    "ROUTING_USER_AGENT",
    "CogniSync-Student-Twin/1.2 (educational-commute-context; non-commercial)",
)
DEFAULT_TIMEOUT_SEC = float(os.environ.get("ROUTING_TIMEOUT_SEC", "8.0"))

PHOTON_URL = "https://photon.komoot.io/api/"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
OSRM_BASE_URL = "https://router.project-osrm.org/route/v1/driving"
TOMTOM_SEARCH_BASE = "https://api.tomtom.com/search/2/search"
TOMTOM_ROUTING_BASE = "https://api.tomtom.com/routing/1/calculateRoute"

_KEY_REDACT_RE = re.compile(r"([?&]key=)[^&\s]+", flags=re.IGNORECASE)


class RoutingProviderError(RuntimeError):
    """Raised when an upstream geocoding or routing provider fails."""


class RoutingQuotaError(RoutingProviderError):
    """Raised when the local in-memory rate limit or daily quota cap is exceeded."""


class _QuotaGuard:
    """Thread-safe in-memory sliding-window rate limiter and daily request cap."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._minute_window: Deque[float] = deque()
        self._day_key: str = ""
        self._day_count: int = 0

    def check_and_record(self) -> None:
        per_min = max(1, int(os.environ.get("ROUTING_RATE_LIMIT_PER_MIN", "30")))
        daily_cap = max(1, int(os.environ.get("ROUTING_DAILY_CAP", "500")))
        now = time.monotonic()
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with self._lock:
            while self._minute_window and now - self._minute_window[0] >= 60.0:
                self._minute_window.popleft()
            if self._day_key != today:
                self._day_key = today
                self._day_count = 0
            if len(self._minute_window) >= per_min:
                raise RoutingQuotaError("Routing/geocoding rate limit reached. Please wait a minute and retry.")
            if self._day_count >= daily_cap:
                raise RoutingQuotaError("Daily routing/geocoding request quota cap reached.")
            self._minute_window.append(now)
            self._day_count += 1

    def snapshot(self) -> Dict[str, Any]:
        per_min = max(1, int(os.environ.get("ROUTING_RATE_LIMIT_PER_MIN", "30")))
        daily_cap = max(1, int(os.environ.get("ROUTING_DAILY_CAP", "500")))
        now = time.monotonic()
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with self._lock:
            while self._minute_window and now - self._minute_window[0] >= 60.0:
                self._minute_window.popleft()
            day_count = self._day_count if self._day_key == today else 0
            return {
                "requests_last_minute": len(self._minute_window),
                "rate_limit_per_min": per_min,
                "requests_today": day_count,
                "daily_cap": daily_cap,
            }

    def reset(self) -> None:
        with self._lock:
            self._minute_window.clear()
            self._day_key = ""
            self._day_count = 0


_QUOTA_GUARD = _QuotaGuard()


def reset_quota_guard() -> None:
    """Reset in-memory quota counters (intended for test isolation)."""
    _QUOTA_GUARD.reset()


def _redact_secrets(text: str) -> str:
    redacted = _KEY_REDACT_RE.sub(r"\1REDACTED", str(text or ""))
    key = os.environ.get("TOMTOM_API_KEY", "").strip()
    if key:
        redacted = redacted.replace(key, "REDACTED")
    return redacted


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _tomtom_key() -> str:
    return os.environ.get("TOMTOM_API_KEY", "").strip()


def get_provider_info() -> Dict[str, Any]:
    """Return active provider capabilities without ever exposing API secrets."""
    has_tomtom = bool(_tomtom_key())
    return {
        "provider": "tomtom" if has_tomtom else "osrm",
        "geocoder": "tomtom" if has_tomtom else "photon+nominatim",
        "traffic_aware": has_tomtom,
        "zero_key_mode": not has_tomtom,
        "disclaimer": (
            "Live/predicted traffic route estimates via TomTom. Route estimates are not guaranteed travel times."
            if has_tomtom
            else "Zero-key OpenStreetMap/OSRM free-flow driving estimates (not live-traffic aware). Route estimates are not guaranteed travel times."
        ),
        "quota": _QUOTA_GUARD.snapshot(),
    }


def _validate_coords(lat: float, lng: float, label: str = "coordinate") -> None:
    try:
        lat_f = float(lat)
        lng_f = float(lng)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid {label} latitude/longitude.") from exc
    if not (-90.0 <= lat_f <= 90.0 and -180.0 <= lng_f <= 180.0):
        raise ValueError(f"{label.capitalize()} coordinates out of range (lat -90..90, lng -180..180).")


def _format_photon_label(props: Dict[str, Any]) -> str:
    parts = [
        props.get("name"),
        props.get("street"),
        props.get("city") or props.get("town") or props.get("village"),
        props.get("state"),
        props.get("country"),
    ]
    deduped: List[str] = []
    for part in parts:
        text = str(part or "").strip()
        if text and text not in deduped:
            deduped.append(text)
    return ", ".join(deduped) or "Selected location"


def _geocode_tomtom(query: str, limit: int, timeout: float) -> List[Dict[str, Any]]:
    key = _tomtom_key()
    url = f"{TOMTOM_SEARCH_BASE}/{quote(query, safe='')}.json"
    resp = requests.get(
        url,
        params={"key": key, "limit": limit},
        headers={"User-Agent": USER_AGENT},
        timeout=timeout,
    )
    resp.raise_for_status()
    payload = resp.json() or {}
    results: List[Dict[str, Any]] = []
    for item in payload.get("results") or []:
        pos = item.get("position") or {}
        lat = pos.get("lat")
        lng = pos.get("lon")
        if lat is None or lng is None:
            continue
        poi_name = (item.get("poi") or {}).get("name")
        address = (item.get("address") or {}).get("freeformAddress")
        label = f"{poi_name}, {address}" if poi_name and address and poi_name not in address else (address or poi_name or query)
        results.append({
            "label": str(label).strip(),
            "lat": round(float(lat), 6),
            "lng": round(float(lng), 6),
            "provider": "tomtom",
        })
    return results


def _geocode_photon(query: str, limit: int, timeout: float) -> List[Dict[str, Any]]:
    resp = requests.get(
        PHOTON_URL,
        params={"q": query, "limit": limit},
        headers={"User-Agent": USER_AGENT},
        timeout=timeout,
    )
    resp.raise_for_status()
    payload = resp.json() or {}
    results: List[Dict[str, Any]] = []
    for feat in payload.get("features") or []:
        coords = (feat.get("geometry") or {}).get("coordinates") or []
        if len(coords) < 2:
            continue
        lng, lat = coords[0], coords[1]
        props = feat.get("properties") or {}
        results.append({
            "label": _format_photon_label(props),
            "lat": round(float(lat), 6),
            "lng": round(float(lng), 6),
            "provider": "photon",
        })
    return results


def _geocode_nominatim(query: str, limit: int, timeout: float) -> List[Dict[str, Any]]:
    resp = requests.get(
        NOMINATIM_URL,
        params={"q": query, "format": "json", "limit": limit},
        headers={"User-Agent": USER_AGENT},
        timeout=timeout,
    )
    resp.raise_for_status()
    payload = resp.json() or []
    results: List[Dict[str, Any]] = []
    for item in payload:
        lat = item.get("lat")
        lng = item.get("lon")
        if lat is None or lng is None:
            continue
        results.append({
            "label": str(item.get("display_name") or query).strip(),
            "lat": round(float(lat), 6),
            "lng": round(float(lng), 6),
            "provider": "nominatim",
        })
    return results


def geocode_place(query: str, limit: int = 5, timeout: Optional[float] = None) -> List[Dict[str, Any]]:
    """Geocode a place name into [{label, lat, lng, provider}]."""
    clean_query = str(query or "").strip()
    if len(clean_query) < 2:
        raise ValueError("Enter at least 2 characters to search for a location.")
    bounded_limit = max(1, min(10, int(limit)))
    req_timeout = float(timeout if timeout is not None else DEFAULT_TIMEOUT_SEC)

    _QUOTA_GUARD.check_and_record()

    errors: List[str] = []
    if _tomtom_key():
        try:
            tomtom_results = _geocode_tomtom(clean_query, bounded_limit, req_timeout)
            if tomtom_results:
                return tomtom_results
        except Exception as exc:
            errors.append(f"TomTom search failed: {_redact_secrets(str(exc))}")

    try:
        photon_results = _geocode_photon(clean_query, bounded_limit, req_timeout)
        if photon_results:
            return photon_results
    except Exception as exc:
        errors.append(f"Photon geocoder failed: {_redact_secrets(str(exc))}")

    try:
        return _geocode_nominatim(clean_query, bounded_limit, req_timeout)
    except Exception as exc:
        errors.append(f"Nominatim geocoder failed: {_redact_secrets(str(exc))}")

    raise RoutingProviderError("Location search failed across providers. " + "; ".join(errors))


def _estimate_tomtom(
    origin_lat: float,
    origin_lng: float,
    dest_lat: float,
    dest_lng: float,
    depart_at: Optional[str],
    timeout: float,
) -> Dict[str, Any]:
    key = _tomtom_key()
    url = f"{TOMTOM_ROUTING_BASE}/{origin_lat},{origin_lng}:{dest_lat},{dest_lng}/json"
    params: Dict[str, Any] = {
        "key": key,
        "traffic": "true",
        "travelMode": "car",
    }
    if depart_at:
        params["departAt"] = str(depart_at)
    resp = requests.get(
        url,
        params=params,
        headers={"User-Agent": USER_AGENT},
        timeout=timeout,
    )
    resp.raise_for_status()
    payload = resp.json() or {}
    routes = payload.get("routes") or []
    if not routes:
        raise RoutingProviderError("TomTom returned no route between the selected locations.")
    summary = routes[0].get("summary") or {}
    travel_sec = summary.get("travelTimeInSeconds")
    length_m = summary.get("lengthInMeters")
    if travel_sec is None or length_m is None:
        raise RoutingProviderError("TomTom route response was missing travel time or distance.")

    expected_min = round(max(0.1, float(travel_sec) / 60.0), 1)
    distance_km = round(max(0.0, float(length_m) / 1000.0), 2)
    traffic_delay_sec = float(summary.get("trafficDelayInSeconds") or 0.0)
    traffic_delay_min = round(traffic_delay_sec / 60.0, 1)
    fetched_at = _utc_now_iso()

    return {
        "expected_duration_min": expected_min,
        "distance_km": distance_km,
        "provider": "tomtom",
        "traffic_aware": True,
        "traffic_delay_min": traffic_delay_min,
        "fetched_at": fetched_at,
        "disclaimer": (
            "Estimated travel time with live/predicted traffic from TomTom Routing API. "
            "Route estimate only — not a guaranteed travel time."
        ),
        "route_metadata": {
            "provider": "tomtom",
            "travel_mode": "car",
            "traffic_aware": True,
            "traffic_delay_min": traffic_delay_min,
            "distance_km": distance_km,
            "depart_at": depart_at,
            "fetched_at": fetched_at,
        },
    }


def _estimate_osrm(
    origin_lat: float,
    origin_lng: float,
    dest_lat: float,
    dest_lng: float,
    timeout: float,
) -> Dict[str, Any]:
    # OSRM expects longitude,latitude order!
    url = f"{OSRM_BASE_URL}/{origin_lng},{origin_lat};{dest_lng},{dest_lat}"
    resp = requests.get(
        url,
        params={"overview": "false"},
        headers={"User-Agent": USER_AGENT},
        timeout=timeout,
    )
    resp.raise_for_status()
    payload = resp.json() or {}
    if payload.get("code") and payload.get("code") != "Ok":
        raise RoutingProviderError(f"OSRM could not compute a route ({payload.get('code')}).")
    routes = payload.get("routes") or []
    if not routes:
        raise RoutingProviderError("OSRM returned no driving route between the selected locations.")
    route = routes[0]
    duration_sec = route.get("duration")
    distance_m = route.get("distance")
    if duration_sec is None or distance_m is None:
        raise RoutingProviderError("OSRM response was missing duration or distance.")

    expected_min = round(max(0.1, float(duration_sec) / 60.0), 1)
    distance_km = round(max(0.0, float(distance_m) / 1000.0), 2)
    fetched_at = _utc_now_iso()

    return {
        "expected_duration_min": expected_min,
        "distance_km": distance_km,
        "provider": "osrm",
        "traffic_aware": False,
        "fetched_at": fetched_at,
        "disclaimer": (
            "Estimated free-flow driving time from OSRM (OpenStreetMap). "
            "Does not account for live traffic; route estimate only, not a guaranteed travel time."
        ),
        "route_metadata": {
            "provider": "osrm",
            "profile": "driving",
            "traffic_aware": False,
            "distance_km": distance_km,
            "fetched_at": fetched_at,
        },
    }


def estimate_route(
    origin_lat: float,
    origin_lng: float,
    dest_lat: float,
    dest_lng: float,
    depart_at: Optional[str] = None,
    timeout: Optional[float] = None,
) -> Dict[str, Any]:
    """Compute expected route duration & distance using TomTom (if configured) or OSRM."""
    _validate_coords(origin_lat, origin_lng, "origin")
    _validate_coords(dest_lat, dest_lng, "destination")
    req_timeout = float(timeout if timeout is not None else DEFAULT_TIMEOUT_SEC)

    _QUOTA_GUARD.check_and_record()

    o_lat, o_lng = float(origin_lat), float(origin_lng)
    d_lat, d_lng = float(dest_lat), float(dest_lng)

    if _tomtom_key():
        try:
            return _estimate_tomtom(o_lat, o_lng, d_lat, d_lng, depart_at, req_timeout)
        except RoutingProviderError:
            raise
        except Exception as exc:
            raise RoutingProviderError(
                f"TomTom routing request failed: {_redact_secrets(str(exc))}"
            ) from exc

    try:
        return _estimate_osrm(o_lat, o_lng, d_lat, d_lng, req_timeout)
    except RoutingProviderError:
        raise
    except Exception as exc:
        raise RoutingProviderError(
            f"OSRM routing request failed: {_redact_secrets(str(exc))}"
        ) from exc
