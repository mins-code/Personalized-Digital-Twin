"""Flask blueprint for wearable health connection and sync (PRD §6.2)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from flask import Blueprint, jsonify, request, session

from db import get_db
from health_provider import HealthProviderError, check_available, fetch_daily_records, provider_info
from models import FATIGUE_FEATURES

health_bp = Blueprint("health", __name__)

MAX_SYNC_DAYS = 90


def _get_current_user(conn):
    user_id = session.get("user_id")
    if not user_id:
        return None
    return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _status_payload(conn, user):
    provider = user["health_provider"]
    latest = None
    count = 0
    if provider:
        count = conn.execute("SELECT COUNT(*) FROM health_records WHERE user_id = ? AND source = ?",
                             (user["id"], provider)).fetchone()[0]
        latest = conn.execute(
            f"SELECT record_date, {', '.join(FATIGUE_FEATURES)} FROM health_records "
            "WHERE user_id = ? AND source = ? ORDER BY record_date DESC LIMIT 1",
            (user["id"], provider)).fetchone()
    available = [name for name in FATIGUE_FEATURES if latest and latest[name] is not None]
    return {
        "connected": bool(provider),
        "provider": provider,
        "is_mock": provider == "mock",
        "connected_at": user["health_connected_at"],
        "last_sync_at": user["health_last_sync_at"],
        "last_sync_status": user["health_last_sync_status"],
        "record_count": count,
        "latest_record_date": latest["record_date"] if latest else None,
        "latest_features_available": available,
        "latest_features_missing": [name for name in FATIGUE_FEATURES if name not in available] if latest else [],
        "providers": provider_info(),
    }


@health_bp.route("/api/health/status", methods=["GET"])
def health_status():
    conn = get_db()
    try:
        user = _get_current_user(conn)
        if not user:
            return jsonify({"error": "Unauthorized"}), 401
        return jsonify(_status_payload(conn, user))
    finally:
        conn.close()


@health_bp.route("/api/health/connect", methods=["POST"])
def health_connect():
    data = request.get_json(silent=True) or {}
    provider = str(data.get("provider") or "").strip().lower()
    conn = get_db()
    try:
        user = _get_current_user(conn)
        if not user:
            return jsonify({"error": "Unauthorized"}), 401
        try:
            check_available(provider)
        except HealthProviderError as exc:
            return jsonify({"error": str(exc)}), exc.status_code
        if user["health_provider"] and user["health_provider"] != provider:
            return jsonify({"error": f"Disconnect {user['health_provider']} before connecting another provider."}), 409
        conn.execute(
            "UPDATE users SET health_provider = ?, health_connected_at = COALESCE(health_connected_at, ?), "
            "google_health_connected = 1 WHERE id = ?",
            (provider, _now(), user["id"]))
        conn.commit()
        user = _get_current_user(conn)
        return jsonify({"success": True, **_status_payload(conn, user)})
    finally:
        conn.close()


@health_bp.route("/api/health/sync", methods=["POST"])
def health_sync():
    data = request.get_json(silent=True) or {}
    try:
        days = int(data.get("days", 14))
    except (TypeError, ValueError):
        return jsonify({"error": "days must be a whole number."}), 400
    if not 1 <= days <= MAX_SYNC_DAYS:
        return jsonify({"error": f"days must be between 1 and {MAX_SYNC_DAYS}."}), 400

    conn = get_db()
    try:
        user = _get_current_user(conn)
        if not user:
            return jsonify({"error": "Unauthorized"}), 401
        provider = user["health_provider"]
        if not provider:
            return jsonify({"error": "No health provider connected."}), 409

        end = date.today()
        start = end - timedelta(days=days - 1)
        synced_at = _now()
        try:
            records = fetch_daily_records(provider, user["id"], start, end)
        except HealthProviderError as exc:
            conn.execute("UPDATE users SET health_last_sync_status = ? WHERE id = ?",
                         (f"error: {exc}", user["id"]))
            conn.commit()
            return jsonify({"error": str(exc)}), exc.status_code

        columns = ("record_date",) + FATIGUE_FEATURES
        inserted = updated = 0
        for rec in records:
            exists = conn.execute(
                "SELECT 1 FROM health_records WHERE user_id = ? AND source = ? AND provider_record_id = ?",
                (user["id"], provider, rec["provider_record_id"])).fetchone()
            conn.execute(
                f"INSERT INTO health_records (user_id, source, provider_record_id, synced_at, {', '.join(columns)}) "
                f"VALUES (?, ?, ?, ?, {', '.join('?' for _ in columns)}) "
                "ON CONFLICT(user_id, source, provider_record_id) DO UPDATE SET synced_at = excluded.synced_at, "
                + ", ".join(f"{c} = excluded.{c}" for c in columns),
                (user["id"], provider, rec["provider_record_id"], synced_at, *(rec.get(c) for c in columns)))
            if exists:
                updated += 1
            else:
                inserted += 1
        conn.execute("UPDATE users SET health_last_sync_at = ?, health_last_sync_status = 'ok' WHERE id = ?",
                     (synced_at, user["id"]))
        conn.commit()
        user = _get_current_user(conn)
        return jsonify({"success": True, "days_requested": days, "records_returned": len(records),
                        "inserted": inserted, "updated": updated, **_status_payload(conn, user)})
    finally:
        conn.close()


@health_bp.route("/api/health/disconnect", methods=["POST"])
def health_disconnect():
    data = request.get_json(silent=True) or {}
    delete_imported = data.get("delete_imported", True) is not False
    conn = get_db()
    try:
        user = _get_current_user(conn)
        if not user:
            return jsonify({"error": "Unauthorized"}), 401
        provider = user["health_provider"]
        deleted = 0
        if provider and delete_imported:
            deleted = conn.execute("DELETE FROM health_records WHERE user_id = ? AND source = ?",
                                   (user["id"], provider)).rowcount
        conn.execute(
            "UPDATE users SET health_provider = NULL, health_connected_at = NULL, health_last_sync_at = NULL, "
            "health_last_sync_status = NULL, google_health_connected = 0 WHERE id = ?", (user["id"],))
        conn.commit()
        user = _get_current_user(conn)
        return jsonify({"success": True, "deleted_records": deleted, **_status_payload(conn, user)})
    finally:
        conn.close()
