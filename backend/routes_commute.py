"""Flask blueprint for Commute Geocoding, Routing ETA, Webhook, and Record Management (PRD §6.5)."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple

from flask import Blueprint, jsonify, request, session

from db import get_db
from routing_provider import (
    RoutingProviderError,
    RoutingQuotaError,
    estimate_route,
    geocode_place,
    get_provider_info,
)

commute_bp = Blueprint("commute", __name__)

VALID_DIRECTIONS = {"home_to_college", "college_to_home"}


def _get_current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    conn = get_db()
    try:
        return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    finally:
        conn.close()


def _parse_optional_coord(data: Dict[str, Any], key: str, low: float, high: float) -> Tuple[bool, Optional[float]]:
    if key not in data:
        return False, None
    raw = data.get(key)
    if raw in (None, ""):
        return True, None
    try:
        val = float(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{key} must be a valid number.") from exc
    if not (low <= val <= high):
        raise ValueError(f"{key} must be between {low} and {high}.")
    return True, round(val, 6)


def _parse_iso_datetime(value: Any) -> Optional[datetime]:
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"Invalid ISO timestamp: {value}") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _serialize_record(row) -> Dict[str, Any]:
    record = dict(row)
    raw_meta = record.get("route_metadata")
    if isinstance(raw_meta, str) and raw_meta.strip():
        try:
            record["route_metadata"] = json.loads(raw_meta)
        except ValueError:
            pass
    record["is_confirmed"] = bool(record.get("is_confirmed", 1))
    return record


def _serialize_locations(user) -> Dict[str, Any]:
    return {
        "home_location": user["home_location"],
        "home_lat": user["home_lat"],
        "home_lng": user["home_lng"],
        "college_location": user["college_location"],
        "college_lat": user["college_lat"],
        "college_lng": user["college_lng"],
        "commute_tracking_opt_in": bool(user["commute_tracking_opt_in"]),
        "commute_paused": bool(user["commute_paused"]) if "commute_paused" in user.keys() else False,
        "provider_info": get_provider_info(),
    }


def _resolve_direction_coords(user, direction: str) -> Tuple[Optional[float], Optional[float], Optional[float], Optional[float]]:
    home_lat, home_lng = user["home_lat"], user["home_lng"]
    college_lat, college_lng = user["college_lat"], user["college_lng"]
    if None in (home_lat, home_lng, college_lat, college_lng):
        return None, None, None, None
    if direction == "college_to_home":
        return float(college_lat), float(college_lng), float(home_lat), float(home_lng)
    return float(home_lat), float(home_lng), float(college_lat), float(college_lng)


@commute_bp.route("/api/commute/geocode", methods=["GET"])
def geocode_commute_location():
    user = _get_current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401

    query = str(request.args.get("q") or "").strip()
    if len(query) < 2:
        return jsonify({"error": "Query parameter 'q' must be at least 2 characters."}), 400
    try:
        limit = int(request.args.get("limit", 5))
    except (TypeError, ValueError):
        limit = 5

    try:
        results = geocode_place(query, limit=limit)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except RoutingQuotaError as exc:
        return jsonify({"error": str(exc)}), 429
    except RoutingProviderError as exc:
        return jsonify({"error": str(exc)}), 502

    return jsonify({
        "query": query,
        "results": results,
        "provider_info": get_provider_info(),
    }), 200


@commute_bp.route("/api/commute/locations", methods=["GET", "POST"])
def commute_locations():
    user = _get_current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401

    if request.method == "GET":
        return jsonify(_serialize_locations(user)), 200

    data = request.get_json(silent=True) or {}
    updates: Dict[str, Any] = {}

    try:
        if "home_location" in data:
            val = str(data.get("home_location") or "").strip()[:200]
            updates["home_location"] = val or None
        if "college_location" in data:
            val = str(data.get("college_location") or "").strip()[:200]
            updates["college_location"] = val or None

        for key, low, high in (
            ("home_lat", -90.0, 90.0),
            ("home_lng", -180.0, 180.0),
            ("college_lat", -90.0, 90.0),
            ("college_lng", -180.0, 180.0),
        ):
            present, coord = _parse_optional_coord(data, key, low, high)
            if present:
                updates[key] = coord

        if "commute_tracking_opt_in" in data:
            updates["commute_tracking_opt_in"] = 1 if bool(data.get("commute_tracking_opt_in")) else 0
        if "commute_paused" in data:
            updates["commute_paused"] = 1 if bool(data.get("commute_paused")) else 0
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    conn = get_db()
    try:
        if updates:
            set_clause = ", ".join(f"{col} = ?" for col in updates.keys())
            conn.execute(
                f"UPDATE users SET {set_clause} WHERE id = ?",
                (*updates.values(), user["id"]),
            )
            conn.commit()
        refreshed = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
    finally:
        conn.close()

    return jsonify({"success": True, **_serialize_locations(refreshed)}), 200


@commute_bp.route("/api/commute/weekday-summary", methods=["GET"])
def commute_weekday_summary():
    """Return active timetable return-home times and observed weekday commute averages."""
    user = _get_current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401

    conn = get_db()
    try:
        today = datetime.now(timezone.utc).date().isoformat()
        class_rows = conn.execute(
            """
            SELECT e.day_of_week, MAX(e.end_time) AS last_class_end
            FROM academic_events e
            LEFT JOIN academic_schedules s ON s.id = e.schedule_id
            WHERE e.user_id = ? AND e.is_confirmed = 1 AND lower(e.event_type) = 'class'
              AND e.day_of_week BETWEEN 0 AND 4
              AND (e.schedule_id IS NULL OR s.is_active = 1)
              AND (s.effective_from IS NULL OR s.effective_from = '' OR s.effective_from <= ?)
              AND (s.effective_to IS NULL OR s.effective_to = '' OR s.effective_to >= ?)
              AND e.end_time IS NOT NULL
            GROUP BY e.day_of_week
            """,
            (user["id"], today, today),
        ).fetchall()
        class_ends = {int(row["day_of_week"]): row["last_class_end"] for row in class_rows}

        commute_rows = conn.execute(
            """
            SELECT CAST(strftime('%w', trip_date) AS INTEGER) AS sqlite_weekday,
                   COUNT(*) AS trip_count,
                   AVG(actual_duration_min) AS average_actual_min,
                   AVG(expected_duration_min) AS average_expected_min
            FROM commute_records
            WHERE user_id = ? AND direction = 'college_to_home' AND is_confirmed = 1
              AND trip_date IS NOT NULL
            GROUP BY sqlite_weekday
            """,
            (user["id"],),
        ).fetchall()
    finally:
        conn.close()

    # Python weekday: Monday=0. SQLite %w: Sunday=0.
    commute_by_day = {
        (int(row["sqlite_weekday"]) - 1) % 7: {
            "trip_count": int(row["trip_count"] or 0),
            "average_actual_min": round(float(row["average_actual_min"]), 1) if row["average_actual_min"] is not None else None,
            "average_expected_min": round(float(row["average_expected_min"]), 1) if row["average_expected_min"] is not None else None,
        }
        for row in commute_rows
    }
    weekdays = []
    for day in range(5):
        stats = commute_by_day.get(day, {})
        weekdays.append({
            "day_of_week": day,
            "day_name": ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday")[day],
            "last_class_end": class_ends.get(day),
            "trip_count": stats.get("trip_count", 0),
            "average_actual_min": stats.get("average_actual_min"),
            "average_expected_min": stats.get("average_expected_min"),
        })
    return jsonify({"weekdays": weekdays}), 200


@commute_bp.route("/api/commute/estimate", methods=["POST"])
def estimate_commute():
    user = _get_current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401

    data = request.get_json(silent=True) or {}
    direction = str(data.get("direction") or "home_to_college").strip()
    if direction not in VALID_DIRECTIONS:
        return jsonify({"error": "direction must be 'home_to_college' or 'college_to_home'."}), 400

    origin = data.get("origin") if isinstance(data.get("origin"), dict) else {}
    destination = data.get("destination") if isinstance(data.get("destination"), dict) else {}

    origin_lat = data.get("origin_lat", origin.get("lat"))
    origin_lng = data.get("origin_lng", origin.get("lng"))
    dest_lat = data.get("dest_lat", destination.get("lat"))
    dest_lng = data.get("dest_lng", destination.get("lng"))

    if None in (origin_lat, origin_lng, dest_lat, dest_lng):
        origin_lat, origin_lng, dest_lat, dest_lng = _resolve_direction_coords(user, direction)
        if None in (origin_lat, origin_lng, dest_lat, dest_lng):
            return jsonify({
                "error": "Save your Home and College coordinates first, or pass origin and destination coordinates."
            }), 400

    depart_at = data.get("depart_at") or None

    try:
        result = estimate_route(origin_lat, origin_lng, dest_lat, dest_lng, depart_at=depart_at)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except RoutingQuotaError as exc:
        return jsonify({"error": str(exc)}), 429
    except RoutingProviderError as exc:
        return jsonify({"error": str(exc)}), 502

    return jsonify({"direction": direction, **result}), 200


@commute_bp.route("/api/commute/event", methods=["POST"])
def receive_commute_event():
    """Authenticated webhook for Android companion / MacroDroid / OwnTracks derived trip events.

    Enforces opt-in and pause state, deduplicates by idempotency_key, and NEVER stores raw GPS traces.
    """
    user = _get_current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401

    if not bool(user["commute_tracking_opt_in"]):
        return jsonify({
            "error": "Commute tracking is disabled. Enable opt-in in Commute settings first.",
            "code": "tracking_disabled",
        }), 403

    if "commute_paused" in user.keys() and bool(user["commute_paused"]):
        return jsonify({
            "error": "Commute tracking is currently paused. Resume tracking to record automatic trips.",
            "code": "tracking_paused",
        }), 403

    data = request.get_json(silent=True) or {}
    direction = str(data.get("direction") or "").strip()
    if direction not in VALID_DIRECTIONS:
        return jsonify({"error": "direction must be 'home_to_college' or 'college_to_home'."}), 400

    idempotency_key = str(data.get("idempotency_key") or "").strip()[:160] or None

    conn = get_db()
    try:
        if idempotency_key:
            existing = conn.execute(
                "SELECT * FROM commute_records WHERE user_id = ? AND idempotency_key = ?",
                (user["id"], idempotency_key),
            ).fetchone()
            if existing:
                return jsonify({
                    "success": True,
                    "duplicate": True,
                    "record": _serialize_record(existing),
                    "deviation_min": existing["deviation_min"],
                }), 200

        try:
            dep_dt = _parse_iso_datetime(data.get("departure_time"))
            arr_dt = _parse_iso_datetime(data.get("arrival_time"))
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        raw_actual = data.get("actual_duration_min")
        if raw_actual not in (None, ""):
            try:
                actual_min = round(float(raw_actual), 1)
            except (TypeError, ValueError):
                return jsonify({"error": "actual_duration_min must be a positive number."}), 400
        elif dep_dt and arr_dt:
            actual_min = round((arr_dt - dep_dt).total_seconds() / 60.0, 1)
        else:
            return jsonify({
                "error": "Provide actual_duration_min or both departure_time and arrival_time."
            }), 400

        if not (0 < actual_min <= 480):
            return jsonify({"error": "Derived commute duration must be between 0 and 480 minutes."}), 400

        confidence = None
        if data.get("confidence") not in (None, ""):
            try:
                confidence = float(data.get("confidence"))
                if not (0.0 <= confidence <= 1.0):
                    raise ValueError()
                confidence = round(confidence, 3)
            except (TypeError, ValueError):
                return jsonify({"error": "confidence must be a number between 0.0 and 1.0."}), 400

        departure_str = str(data.get("departure_time")).strip() if data.get("departure_time") else None
        arrival_str = str(data.get("arrival_time")).strip() if data.get("arrival_time") else None

        trip_date = str(data.get("trip_date") or "").strip()[:10]
        if trip_date:
            try:
                datetime.strptime(trip_date, "%Y-%m-%d")
            except ValueError:
                return jsonify({"error": "trip_date must use YYYY-MM-DD format."}), 400
        elif dep_dt:
            trip_date = dep_dt.date().isoformat()
        else:
            trip_date = datetime.now(timezone.utc).date().isoformat()

        # Resolve expected duration: explicit value or live/free routing_provider estimate
        route_metadata: Dict[str, Any] = {
            "source": "android_webhook",
            "raw_gps_stored": False,
        }
        provider = str(data.get("provider") or "android_webhook").strip()[:60] or "android_webhook"

        raw_expected = data.get("expected_duration_min")
        if raw_expected not in (None, ""):
            try:
                expected_min = round(float(raw_expected), 1)
                if not (0 < expected_min <= 480):
                    raise ValueError()
            except (TypeError, ValueError):
                return jsonify({"error": "expected_duration_min must be a positive number (<= 480)."}), 400
        else:
            o_lat, o_lng, d_lat, d_lng = _resolve_direction_coords(user, direction)
            if None in (o_lat, o_lng, d_lat, d_lng):
                return jsonify({
                    "error": "Provide expected_duration_min or save your Home and College coordinates first."
                }), 400
            try:
                route_est = estimate_route(o_lat, o_lng, d_lat, d_lng, depart_at=departure_str)
            except RoutingQuotaError as exc:
                return jsonify({"error": str(exc)}), 429
            except RoutingProviderError as exc:
                return jsonify({"error": str(exc)}), 502
            expected_min = float(route_est["expected_duration_min"])
            provider = str(route_est["provider"])
            route_metadata = {
                **route_est.get("route_metadata", {}),
                "source": "android_webhook",
                "raw_gps_stored": False,
            }

        deviation_min = round(actual_min - expected_min, 1)
        if "is_confirmed" in data:
            is_confirmed = 1 if bool(data.get("is_confirmed")) else 0
        else:
            is_confirmed = 1 if (confidence is None or confidence >= 0.5) else 0

        try:
            cur = conn.execute(
                """
                INSERT INTO commute_records (
                    user_id, trip_date, direction, expected_duration_min, actual_duration_min,
                    deviation_min, is_confirmed, departure_time, arrival_time, provider,
                    confidence, idempotency_key, route_metadata
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user["id"],
                    trip_date,
                    direction,
                    expected_min,
                    actual_min,
                    deviation_min,
                    is_confirmed,
                    departure_str,
                    arrival_str,
                    provider,
                    confidence,
                    idempotency_key,
                    json.dumps(route_metadata),
                ),
            )
            conn.commit()
            created = conn.execute(
                "SELECT * FROM commute_records WHERE id = ?",
                (cur.lastrowid,),
            ).fetchone()
        except sqlite3.IntegrityError:
            if idempotency_key:
                existing = conn.execute(
                    "SELECT * FROM commute_records WHERE user_id = ? AND idempotency_key = ?",
                    (user["id"], idempotency_key),
                ).fetchone()
                if existing:
                    return jsonify({
                        "success": True,
                        "duplicate": True,
                        "record": _serialize_record(existing),
                        "deviation_min": existing["deviation_min"],
                    }), 200
            raise

        return jsonify({
            "success": True,
            "duplicate": False,
            "record": _serialize_record(created),
            "deviation_min": deviation_min,
        }), 201
    finally:
        conn.close()


@commute_bp.route("/api/commute/<int:record_id>", methods=["PUT", "DELETE"])
def commute_record_detail(record_id: int):
    user = _get_current_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401

    conn = get_db()
    try:
        existing = conn.execute(
            "SELECT * FROM commute_records WHERE id = ? AND user_id = ?",
            (record_id, user["id"]),
        ).fetchone()
        if not existing:
            return jsonify({"error": "Commute record not found."}), 404

        if request.method == "DELETE":
            conn.execute(
                "DELETE FROM commute_records WHERE id = ? AND user_id = ?",
                (record_id, user["id"]),
            )
            conn.commit()
            return jsonify({"success": True, "deleted_id": record_id}), 200

        data = request.get_json(silent=True) or {}
        direction = str(data.get("direction", existing["direction"]) or "").strip()
        if direction not in VALID_DIRECTIONS:
            return jsonify({"error": "direction must be 'home_to_college' or 'college_to_home'."}), 400

        trip_date = str(data.get("trip_date", existing["trip_date"]) or "").strip()[:10]
        try:
            datetime.strptime(trip_date, "%Y-%m-%d")
        except ValueError:
            return jsonify({"error": "trip_date must use YYYY-MM-DD format."}), 400

        try:
            expected_min = round(float(data.get("expected_duration_min", existing["expected_duration_min"])), 1)
            actual_min = round(float(data.get("actual_duration_min", existing["actual_duration_min"])), 1)
            if not (0 < expected_min <= 480 and 0 < actual_min <= 480):
                raise ValueError()
        except (TypeError, ValueError):
            return jsonify({"error": "Expected and actual durations must be positive numbers (<= 480 min)."}), 400

        departure_time = data.get("departure_time", existing["departure_time"])
        arrival_time = data.get("arrival_time", existing["arrival_time"])
        is_confirmed = 1 if bool(data.get("is_confirmed", existing["is_confirmed"])) else 0
        deviation_min = round(actual_min - expected_min, 1)

        conn.execute(
            """
            UPDATE commute_records
            SET trip_date = ?, direction = ?, expected_duration_min = ?, actual_duration_min = ?,
                deviation_min = ?, is_confirmed = ?, departure_time = ?, arrival_time = ?
            WHERE id = ? AND user_id = ?
            """,
            (
                trip_date,
                direction,
                expected_min,
                actual_min,
                deviation_min,
                is_confirmed,
                departure_time,
                arrival_time,
                record_id,
                user["id"],
            ),
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM commute_records WHERE id = ? AND user_id = ?",
            (record_id, user["id"]),
        ).fetchone()
        return jsonify({
            "success": True,
            "record": _serialize_record(updated),
            "deviation_min": deviation_min,
        }), 200
    finally:
        conn.close()
