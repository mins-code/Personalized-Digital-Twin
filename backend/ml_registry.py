"""Model registry helpers for CogniSync ML lifecycle tracking.

Records and queries model runs (next-quiz score, delayed retention, wearable
fatigue) in the SQLite ``model_registry`` table so students and diagnostics can
inspect active models, training cutoffs, sample counts, evaluation metrics, and
baseline comparisons.
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from db import get_db

MODEL_TYPES = ("next_quiz_score", "delayed_retention", "fatigue")
VALID_STATUSES = ("active", "insufficient_data", "pretrained_shared", "failed")

STATUS_LABELS = {
    "active": "personal model active",
    "insufficient_data": "not enough labeled data",
    "pretrained_shared": "using shared pretrained model",
    "failed": "model unavailable",
    "unavailable": "model unavailable",
}


def _sanitize_json(value: Any) -> Any:
    """Recursively coerce numpy scalars and non-finite floats into JSON-safe values."""
    if value is None or isinstance(value, (bool, str, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(k): _sanitize_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_json(item) for item in value]
    # Handle numpy scalar / array types without hard-requiring numpy here
    if hasattr(value, "item") and callable(value.item):
        try:
            return _sanitize_json(value.item())
        except Exception:
            pass
    if hasattr(value, "tolist") and callable(value.tolist):
        try:
            return _sanitize_json(value.tolist())
        except Exception:
            pass
    return str(value)


def _dumps_json(value: Optional[Dict[str, Any]]) -> Optional[str]:
    if value is None:
        return None
    return json.dumps(_sanitize_json(value), sort_keys=True)


def _loads_json(raw: Optional[str]) -> Optional[Dict[str, Any]]:
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {"value": parsed}
    except (TypeError, ValueError):
        return None


def status_label_for(status: Optional[str]) -> str:
    return STATUS_LABELS.get(str(status or "").strip().lower(), "model unavailable")


def _row_to_dict(row) -> Dict[str, Any]:
    data = dict(row)
    status = data.get("status")
    return {
        "id": data.get("id"),
        "user_id": data.get("user_id"),
        "model_type": data.get("model_type"),
        "subject": data.get("subject"),
        "model_name": data.get("model_name"),
        "version": data.get("version"),
        "feature_schema_version": data.get("feature_schema_version"),
        "training_samples": data.get("training_samples"),
        "training_cutoff": data.get("training_cutoff"),
        "metrics": _loads_json(data.get("metrics_json")),
        "baseline_metrics": _loads_json(data.get("baseline_metrics_json")),
        "hyperparameters": _loads_json(data.get("hyperparameters_json")),
        "status": status,
        "status_label": status_label_for(status),
        "notes": data.get("notes"),
        "created_at": data.get("created_at"),
    }


def record_model_run(
    user_id: int,
    model_type: str,
    model_name: str,
    version: str = "v1",
    feature_schema_version: str = "v1",
    training_samples: int = 0,
    training_cutoff: Optional[str] = None,
    metrics: Optional[Dict[str, Any]] = None,
    baseline_metrics: Optional[Dict[str, Any]] = None,
    hyperparameters: Optional[Dict[str, Any]] = None,
    status: str = "active",
    notes: Optional[str] = None,
    subject: Optional[str] = None,
    conn=None,
) -> int:
    """Insert a model training/evaluation run into ``model_registry``.

    Parameters
    ----------
    user_id : int
        Owner account ID.
    model_type : str
        One of ``'next_quiz_score'``, ``'delayed_retention'``, or ``'fatigue'``.
    model_name : str
        Algorithm or artifact identifier (e.g. ``'Ridge'``, ``'RandomForestRegressor'``).
    status : str
        One of ``'active'``, ``'insufficient_data'``, ``'pretrained_shared'``, or ``'failed'``.
    conn : sqlite3.Connection, optional
        Existing database connection. When omitted, opens and commits its own connection.
    """
    normalized_type = str(model_type or "").strip()
    if normalized_type not in MODEL_TYPES:
        raise ValueError(f"Unsupported model_type '{model_type}'. Expected one of {MODEL_TYPES}.")
    normalized_status = str(status or "active").strip()
    if normalized_status not in VALID_STATUSES:
        raise ValueError(f"Unsupported status '{status}'. Expected one of {VALID_STATUSES}.")

    cutoff = training_cutoff or datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    owns_conn = conn is None
    active_conn = get_db() if owns_conn else conn
    try:
        cur = active_conn.execute(
            """
            INSERT INTO model_registry (
                user_id, model_type, subject, model_name, version,
                feature_schema_version, training_samples, training_cutoff,
                metrics_json, baseline_metrics_json, hyperparameters_json,
                status, notes
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(user_id),
                normalized_type,
                (str(subject).strip() if subject else None),
                str(model_name or "unknown"),
                str(version or "v1"),
                str(feature_schema_version or "v1"),
                int(training_samples or 0),
                cutoff,
                _dumps_json(metrics),
                _dumps_json(baseline_metrics),
                _dumps_json(hyperparameters),
                normalized_status,
                notes,
            ),
        )
        run_id = int(cur.lastrowid)
        if owns_conn:
            active_conn.commit()
        return run_id
    finally:
        if owns_conn:
            active_conn.close()


def get_latest_model_status(
    user_id: int,
    model_type: Optional[str] = None,
    subject: Optional[str] = None,
    conn=None,
) -> Any:
    """Fetch the latest ``model_registry`` entry for a user.

    When ``model_type`` is provided, returns a single parsed dict (or ``None``).
    When ``model_type`` is ``None``, returns a dict mapping each model type in
    ``MODEL_TYPES`` to its latest parsed entry (or ``None``).
    """
    owns_conn = conn is None
    active_conn = get_db() if owns_conn else conn
    try:
        if model_type is None:
            return {
                mt: get_latest_model_status(user_id, model_type=mt, subject=subject, conn=active_conn)
                for mt in MODEL_TYPES
            }
        params: List[Any] = [int(user_id), str(model_type)]
        query = "SELECT * FROM model_registry WHERE user_id = ? AND model_type = ?"
        if subject is not None:
            query += " AND subject = ?"
            params.append(str(subject))
        query += " ORDER BY id DESC LIMIT 1"
        row = active_conn.execute(query, params).fetchone()
        return _row_to_dict(row) if row else None
    finally:
        if owns_conn:
            active_conn.close()


def list_model_versions(
    user_id: int,
    model_type: Optional[str] = None,
    subject: Optional[str] = None,
    limit: int = 50,
    conn=None,
) -> List[Dict[str, Any]]:
    """Return historical ``model_registry`` runs for a user, newest first."""
    safe_limit = max(1, min(200, int(limit or 50)))
    owns_conn = conn is None
    active_conn = get_db() if owns_conn else conn
    try:
        params: List[Any] = [int(user_id)]
        query = "SELECT * FROM model_registry WHERE user_id = ?"
        if model_type:
            query += " AND model_type = ?"
            params.append(str(model_type))
        if subject:
            query += " AND subject = ?"
            params.append(str(subject))
        query += " ORDER BY id DESC LIMIT ?"
        params.append(safe_limit)
        rows = active_conn.execute(query, params).fetchall()
        return [_row_to_dict(row) for row in rows]
    finally:
        if owns_conn:
            active_conn.close()
