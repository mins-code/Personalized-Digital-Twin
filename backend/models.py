import json
import math
import threading
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

try:
    from xgboost import XGBRegressor
except Exception:
    XGBRegressor = None

try:
    import shap
except Exception:
    shap = None

# Subject score model thresholds, schema versions, and wearable fatigue model contract.
SCORE_MIN_SAMPLES = 10
SCORE_CALIBRATION_MIN_SAMPLES = 5
SCORE_XGB_MIN_SAMPLES = 15
SCORE_FEATURE_SCHEMA_VERSION = "score_v2"
SCORE_MODEL_VERSION = "score-model-v2"

# Note: legacy dead `sleep_quality` has been removed from SCORE_FEATURES;
# older JSON snapshots containing `sleep_quality` remain readable because only
# keys in SCORE_FEATURES are extracted.
SCORE_FEATURES = (
    "study_duration_hrs",
    "study_hour",
    "subject_difficulty",
    "sleep_hours",
    "readiness_score",
    "workload_score",
    "commute_deviation",
    "prior_subject_score",
    "prior_perceived_difficulty",
)

SCORE_FEATURE_LABELS = {
    "study_duration_hrs": "Study duration (hrs)",
    "study_hour": "Study hour of day",
    "subject_difficulty": "Quiz / subject difficulty",
    "sleep_hours": "Sleep duration (hrs)",
    "readiness_score": "Fatigue readiness score",
    "workload_score": "Academic workload score",
    "commute_deviation": "Commute deviation (min)",
    "prior_subject_score": "Prior subject average score",
    "prior_perceived_difficulty": "Prior perceived difficulty",
}

DELAYED_RETENTION_MIN_SAMPLES = 6
DELAYED_FEATURE_SCHEMA_VERSION = "delayed_v1"
DELAYED_MODEL_VERSION = "delayed-retention-v1"
DELAYED_RETENTION_FEATURES = (
    "initial_score",
    "delay_interval_days",
    "study_duration_hrs",
    "subject_difficulty",
    "workload_score",
    "readiness_score",
)
DELAYED_FEATURE_LABELS = {
    "initial_score": "Initial immediate quiz score",
    "delay_interval_days": "Delay interval (days)",
    "study_duration_hrs": "Study duration (hrs)",
    "subject_difficulty": "Quiz / subject difficulty",
    "workload_score": "Academic workload score",
    "readiness_score": "Fatigue readiness score",
}

EXPLAINABILITY_NOTE = (
    "Feature attributions show how the model weighted inputs for this forecast based on "
    "historical associations in your data; they explain model behavior and are not causal proof."
)

FATIGUE_FEATURES = (
    "sleep_duration_min", "sleep_efficiency_pct", "sleep_fragmentation_index",
    "sleep_onset_latency_min", "total_steps", "active_minutes", "mvpa_minutes",
    "sedentary_minutes", "peak_activity_intensity", "resting_hr_bpm", "hr_mean_bpm",
    "hr_range_bpm", "hr_elevation_ratio", "hr_high_intensity_frac",
    "hr_temporal_consistency", "fitbit_wear_fraction",
)
FATIGUE_LABELS = ("Not at all", "A little bit", "Somewhat", "Quite a bit", "Very much")
FATIGUE_MODEL_PATH = Path(__file__).resolve().parents[1] / "fatigue_model" / "models" / "random_forest_model.joblib"
_FATIGUE_MODEL = None
_FATIGUE_MODEL_ERROR = None
_FATIGUE_MODEL_LOCK = threading.Lock()


def _load_fatigue_model():
    global _FATIGUE_MODEL, _FATIGUE_MODEL_ERROR
    if _FATIGUE_MODEL is not None or _FATIGUE_MODEL_ERROR is not None:
        return _FATIGUE_MODEL
    with _FATIGUE_MODEL_LOCK:
        if _FATIGUE_MODEL is not None or _FATIGUE_MODEL_ERROR is not None:
            return _FATIGUE_MODEL
        try:
            if not FATIGUE_MODEL_PATH.is_file():
                raise FileNotFoundError(f"Trained fatigue model not found at {FATIGUE_MODEL_PATH}")
            _FATIGUE_MODEL = joblib.load(FATIGUE_MODEL_PATH)
        except Exception as exc:
            _FATIGUE_MODEL_ERROR = str(exc)
    return _FATIGUE_MODEL


def predict_wearable_fatigue(features: Dict[str, Any], feature_sources: Dict[str, str] = None,
                             record_date: str = None) -> Dict[str, Any]:
    """Run the existing wearable-trained 16-feature fatigue classifier.

    Missing wearable features use the median imputer inside the fitted pipeline.
    Coverage is returned explicitly so manual-only predictions are not presented
    as if all wearable measurements were available.
    """
    values = {name: features.get(name) for name in FATIGUE_FEATURES}
    available = [name for name, value in values.items() if value is not None]
    source_map = feature_sources or {}
    base = {
        "model_used": "Pretrained Random Forest from the wearable fatigue dataset",
        "target": "Self-reported tired yesterday category (5 levels)",
        "features_available": len(available),
        "features_total": len(FATIGUE_FEATURES),
        "coverage_percent": round(100 * len(available) / len(FATIGUE_FEATURES), 1),
        "available_features": available,
        "feature_sources": sorted(set(source_map.get(name, "wearable") for name in available)),
        "record_date": record_date,
        "experimental": True,
    }
    if not available:
        return {"status": "insufficient_data", "fatigue_label": None, "confidence": None,
                **base, "message": "Connect a wearable or enter sleep duration manually to provide a trained model input."}
    model = _load_fatigue_model()
    if model is None:
        return {"status": "model_unavailable", "fatigue_label": None, "confidence": None,
                **base, "message": f"The trained fatigue model could not be loaded: {_FATIGUE_MODEL_ERROR}"}
    try:
        frame = pd.DataFrame([values], columns=list(FATIGUE_FEATURES))
        probabilities = model.predict_proba(frame)[0]
        classes = [int(value) for value in model.named_steps["clf"].classes_]
        class_probabilities = {FATIGUE_LABELS[code]: round(float(prob), 4)
                               for code, prob in zip(classes, probabilities)}
        predicted_code = int(model.predict(frame)[0])
    except Exception as exc:
        return {"status": "model_error", "fatigue_label": None, "confidence": None,
                **base, "message": f"The trained fatigue model could not process these features: {exc}"}
    return {"status": "prediction", "fatigue_label": FATIGUE_LABELS[predicted_code],
            "fatigue_code": predicted_code,
            "confidence": round(float(probabilities[classes.index(predicted_code)]) * 100, 1),
            "class_probabilities": class_probabilities,
            **base,
            "message": "Experimental estimate from the trained wearable-feature model. Missing inputs were median-imputed by its training pipeline."}


MANUAL_FATIGUE_FEATURES = (
    "sleep_duration_min",
    "total_steps",
    "sedentary_minutes",
)
PERSONAL_FATIGUE_MIN_SAMPLES = 10


def predict_personal_fatigue(observations: List[Dict[str, Any]], current_features: Dict[str, Any]):
    """Refit a per-user classifier from labeled observations with 3 manual features.

    Returns None until there are at least ten complete, self-labeled rows and a
    complete current feature vector. This is experimental user-level calibration,
    separate from the shared wearable model.
    """
    eligible = []
    for row in observations or []:
        try:
            label = int(row.get("fatigue_label_code"))
            vals = [float(row.get(name)) for name in MANUAL_FATIGUE_FEATURES]
            if label in range(5) and all(math.isfinite(v) for v in vals):
                eligible.append((vals, label))
        except (TypeError, ValueError):
            continue
    if len(eligible) < PERSONAL_FATIGUE_MIN_SAMPLES:
        return None
    try:
        current = [float(current_features.get(name)) for name in MANUAL_FATIGUE_FEATURES]
        if not all(math.isfinite(v) for v in current):
            return None
        X = np.asarray([row[0] for row in eligible], dtype=float)
        y = np.asarray([row[1] for row in eligible], dtype=int)
        model = make_pipeline(
            SimpleImputer(strategy="median"),
            RandomForestClassifier(n_estimators=250, min_samples_leaf=2, class_weight="balanced", random_state=42),
        )
        model.fit(X, y)
        probabilities = model.predict_proba(np.asarray([current], dtype=float))[0]
        classes = [int(value) for value in model.named_steps["randomforestclassifier"].classes_]
        predicted = int(model.predict(np.asarray([current], dtype=float))[0])
        return {
            "status": "prediction",
            "fatigue_label": FATIGUE_LABELS[predicted],
            "fatigue_code": predicted,
            "confidence": round(float(probabilities[classes.index(predicted)]) * 100, 1),
            "class_probabilities": {FATIGUE_LABELS[c]: round(float(p), 4) for c, p in zip(classes, probabilities)},
            "model_used": "Per-student Random Forest refit from self-reported fatigue and 3 manual features",
            "target": "Student self-reported tiredness category (5 levels)",
            "training_samples": len(eligible),
            "minimum_samples": PERSONAL_FATIGUE_MIN_SAMPLES,
            "features_available": len(MANUAL_FATIGUE_FEATURES),
            "features_total": len(FATIGUE_FEATURES),
            "coverage_percent": 50.0,
            "available_features": list(MANUAL_FATIGUE_FEATURES),
            "feature_sources": ["manual study-log inputs"],
            "experimental": True,
            "personalized": True,
            "message": "Experimental per-student model refit from your labeled study-log observations; not a clinical assessment.",
        }
    except Exception:
        return None


# --------------------------------------------------------------------------- #
# Internal ML Evaluation, Interval, and Attribution Helpers
# --------------------------------------------------------------------------- #

def _to_float_or_nan(value: Any) -> float:
    if value is None or value == "":
        return float("nan")
    try:
        fval = float(value)
        return fval if math.isfinite(fval) else float("nan")
    except (TypeError, ValueError):
        return float("nan")


def _parse_snapshot(raw: Any) -> Dict[str, Any]:
    if isinstance(raw, dict):
        return dict(raw)
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {}
        except (TypeError, ValueError):
            return {}
    return {}


def _order_chronologically(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Ensure records are ordered chronologically without disrupting pre-ordered inputs."""
    if not records:
        return records
    if all(r.get("created_at") for r in records):
        return sorted(records, key=lambda r: (str(r["created_at"]), int(r.get("id") or r["_idx"]), r["_idx"]))
    if all(r.get("id") is not None for r in records):
        return sorted(records, key=lambda r: (int(r["id"]), r["_idx"]))
    return records


def _regression_error_metrics(y_true: Sequence[float], y_pred: Sequence[float]) -> Dict[str, Any]:
    if not y_true:
        return {"mae": None, "rmse": None, "n": 0}
    yt = np.asarray(y_true, dtype=float)
    yp = np.asarray(y_pred, dtype=float)
    err = yp - yt
    return {
        "mae": round(float(np.mean(np.abs(err))), 2),
        "rmse": round(float(np.sqrt(np.mean(err ** 2))), 2),
        "n": int(len(yt)),
    }


def _conformal_prediction_interval(
    point_prediction: float,
    abs_residuals: Sequence[float],
    coverage: float = 0.80,
) -> Dict[str, Any]:
    """Compute a clipped split-conformal prediction interval from chronological residuals."""
    arr = np.asarray([abs(float(r)) for r in abs_residuals if r is not None and math.isfinite(float(r))], dtype=float)
    n = len(arr)
    if n == 0:
        half_width = 0.0
    else:
        q = min(1.0, float(np.ceil((n + 1) * coverage)) / n)
        half_width = float(np.quantile(arr, q, method="higher"))
    low = max(0.0, point_prediction - half_width)
    high = min(100.0, point_prediction + half_width)
    return {
        "low": round(low, 1),
        "high": round(high, 1),
        "coverage": round(float(coverage), 2),
        "half_width": round(half_width, 1),
        "method": "chronological_conformal_residuals",
        "calibration_residuals": n,
    }


def _make_imputer() -> SimpleImputer:
    try:
        return SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)
    except TypeError:
        return SimpleImputer(strategy="median", add_indicator=True)


def _build_candidate_pipeline(model_name: str) -> Tuple[Any, Dict[str, Any]]:
    if model_name == "Ridge":
        params = {"alpha": 1.0}
        return make_pipeline(_make_imputer(), StandardScaler(), Ridge(**params)), params
    if model_name == "RandomForestRegressor":
        params = {"n_estimators": 40, "max_depth": 4, "min_samples_leaf": 2, "random_state": 42}
        return make_pipeline(_make_imputer(), RandomForestRegressor(**params)), params
    if model_name == "XGBRegressor" and XGBRegressor is not None:
        params = {
            "n_estimators": 40,
            "max_depth": 3,
            "learning_rate": 0.08,
            "subsample": 0.8,
            "random_state": 42,
            "verbosity": 0,
            "n_jobs": 1,
        }
        return make_pipeline(_make_imputer(), XGBRegressor(**params)), params
    raise ValueError(f"Unsupported candidate model: {model_name}")


def _transform_before_estimator(pipeline, X: np.ndarray) -> np.ndarray:
    out = X
    for _, step in pipeline.steps[:-1]:
        out = step.transform(out)
    return np.asarray(out, dtype=float)


def _compute_feature_attributions(
    pipeline,
    X_train: np.ndarray,
    x_query: np.ndarray,
    feature_names: Sequence[str],
    feature_labels: Dict[str, str],
    scenario: Dict[str, Any],
) -> Tuple[List[Dict[str, Any]], str]:
    """Compute per-feature attributions via SHAP with fast deterministic fallback."""
    X_train_t = _transform_before_estimator(pipeline, X_train)
    x_query_t = _transform_before_estimator(pipeline, x_query)
    estimator = pipeline.steps[-1][1]
    imputer = pipeline.steps[0][1]

    raw_contrib: Optional[np.ndarray] = None
    method = "linear_standardized_fallback"

    if isinstance(estimator, Ridge):
        if shap is not None:
            try:
                explainer = shap.LinearExplainer(estimator, X_train_t)
                sv = explainer.shap_values(x_query_t)
                arr = np.asarray(sv, dtype=float).reshape(-1)
                if arr.shape[0] == X_train_t.shape[1] and np.all(np.isfinite(arr)):
                    raw_contrib = arr
                    method = "shap_linear"
            except Exception:
                raw_contrib = None
        if raw_contrib is None:
            mean_t = np.mean(X_train_t, axis=0)
            coef = np.asarray(estimator.coef_, dtype=float).reshape(-1)
            raw_contrib = coef * (x_query_t[0] - mean_t)
            method = "linear_standardized_fallback"
    else:
        if shap is not None:
            try:
                explainer = shap.TreeExplainer(estimator)
                sv = explainer.shap_values(x_query_t)
                arr = np.asarray(sv, dtype=float).reshape(-1)
                if arr.shape[0] == X_train_t.shape[1] and np.all(np.isfinite(arr)):
                    raw_contrib = arr
                    method = "shap_tree"
            except Exception:
                raw_contrib = None
        if raw_contrib is None:
            # Deterministic interventional marginal attribution fallback:
            # f(x) - E_{X_j}[f(x_{-j}, X_j)] over up to 64 evenly spaced training rows.
            q_pred = float(estimator.predict(x_query_t)[0])
            n_bg = X_train_t.shape[0]
            if n_bg > 64:
                bg_idx = np.linspace(0, n_bg - 1, 64, dtype=int)
                bg = X_train_t[bg_idx]
            else:
                bg = X_train_t
            deltas = np.zeros(X_train_t.shape[1], dtype=float)
            for j in range(X_train_t.shape[1]):
                col_vals = bg[:, j]
                if np.all(np.abs(col_vals - x_query_t[0, j]) < 1e-12):
                    continue
                batch = np.repeat(x_query_t, bg.shape[0], axis=0)
                batch[:, j] = col_vals
                deltas[j] = q_pred - float(np.mean(estimator.predict(batch)))
            raw_contrib = deltas
            method = "marginal_baseline_fallback"

    p = len(feature_names)
    agg = np.zeros(p, dtype=float)

    # Map base imputed columns + optional missingness indicator columns back to original features.
    stats = getattr(imputer, "statistics_", None)
    keep_empty = bool(getattr(imputer, "keep_empty_features", False))
    if stats is not None and not keep_empty:
        kept_indices = [int(i) for i, val in enumerate(stats) if not (isinstance(val, float) and math.isnan(val))]
    else:
        kept_indices = list(range(p))

    for pos, orig_idx in enumerate(kept_indices):
        if pos < len(raw_contrib) and 0 <= orig_idx < p:
            agg[orig_idx] += float(raw_contrib[pos])

    indicator = getattr(imputer, "indicator_", None)
    if indicator is not None and getattr(indicator, "features_", None) is not None:
        offset = len(kept_indices)
        for k, orig_idx in enumerate(indicator.features_):
            col = offset + k
            if col < len(raw_contrib) and 0 <= int(orig_idx) < p:
                agg[int(orig_idx)] += float(raw_contrib[col])

    attributions: List[Dict[str, Any]] = []
    for idx, feat in enumerate(feature_names):
        raw_val = scenario.get(feat)
        clean_val = None
        if raw_val not in (None, ""):
            try:
                fval = float(raw_val)
                clean_val = round(fval, 3) if math.isfinite(fval) else None
            except (TypeError, ValueError):
                clean_val = None
        contrib = float(agg[idx]) if math.isfinite(agg[idx]) else 0.0
        attributions.append({
            "feature": feat,
            "label": feature_labels.get(feat, feat.replace("_", " ").capitalize()),
            "contribution": round(contrib, 2),
            "value": clean_val,
        })
    attributions.sort(key=lambda item: abs(item["contribution"]), reverse=True)
    return attributions, method


def _extract_valid_score_records(attempts: Optional[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    valid_records: List[Dict[str, Any]] = []
    for idx, attempt in enumerate(attempts or []):
        try:
            snapshot = _parse_snapshot(attempt.get("feature_snapshot"))
            if (
                attempt.get("score") is not None
                and all(snapshot.get(k) is not None for k in SCORE_FEATURES[:3])
                and snapshot.get("study_duration_hrs") is not None
                and snapshot.get("subject_difficulty") is not None
            ):
                valid_records.append({
                    "_idx": idx,
                    "id": attempt.get("id"),
                    "created_at": attempt.get("created_at"),
                    "topic": str(attempt.get("topic") or "").strip(),
                    "snapshot": snapshot,
                    "score": float(attempt["score"]),
                })
        except (ValueError, TypeError):
            continue
    return _order_chronologically(valid_records)


def _fit_score_model(valid_records: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Chronologically evaluate Ridge / RF / XGB candidates and fit the winner on all rows."""
    n = len(valid_records)
    X = np.asarray(
        [[_to_float_or_nan(rec["snapshot"].get(k)) for k in SCORE_FEATURES] for rec in valid_records],
        dtype=float,
    )
    y = np.asarray([rec["score"] for rec in valid_records], dtype=float)
    topics = [rec["topic"].casefold() for rec in valid_records]

    candidate_names = ["Ridge", "RandomForestRegressor"]
    if XGBRegressor is not None and n >= SCORE_XGB_MIN_SAMPLES:
        candidate_names.append("XGBRegressor")

    # Strictly chronological expanding-window evaluation (no future leakage).
    eval_start = max(5, n - 40)
    if eval_start >= n:
        eval_start = max(1, n - 3)
    eval_indices = list(range(eval_start, n))

    y_eval: List[float] = []
    last_score_preds: List[float] = []
    topic_mean_preds: List[float] = []
    subject_mean_preds: List[float] = []
    candidate_preds: Dict[str, List[float]] = {name: [] for name in candidate_names}

    for t in eval_indices:
        y_hist = y[:t]
        y_eval.append(float(y[t]))
        last_score_preds.append(float(y_hist[-1]))
        subj_mean = float(np.mean(y_hist))
        subject_mean_preds.append(subj_mean)

        topic_t = topics[t]
        if topic_t:
            same_topic_scores = [float(y[i]) for i in range(t) if topics[i] == topic_t]
            topic_mean_preds.append(
                float(np.mean(same_topic_scores)) if same_topic_scores else subj_mean
            )
        else:
            topic_mean_preds.append(subj_mean)

        X_tr, y_tr = X[:t], y[:t]
        X_te = X[t:t + 1]
        for name in candidate_names:
            try:
                pipe, _ = _build_candidate_pipeline(name)
                pipe.fit(X_tr, y_tr)
                pred_t = float(np.clip(pipe.predict(X_te)[0], 0.0, 100.0))
            except Exception:
                pred_t = subj_mean
            candidate_preds[name].append(pred_t)

    baseline_metrics = {
        "last_score": _regression_error_metrics(y_eval, last_score_preds),
        "topic_mean": _regression_error_metrics(y_eval, topic_mean_preds),
        "subject_mean": _regression_error_metrics(y_eval, subject_mean_preds),
    }

    candidate_metrics: Dict[str, Dict[str, Any]] = {
        name: _regression_error_metrics(y_eval, candidate_preds[name]) for name in candidate_names
    }

    # Select best candidate by chronological MAE (tie-break on RMSE; prefer Ridge on ties).
    best_name = "Ridge"
    best_mae = candidate_metrics["Ridge"]["mae"]
    best_rmse = candidate_metrics["Ridge"]["rmse"]
    for name in candidate_names:
        if name == "Ridge":
            continue
        c_mae = candidate_metrics[name]["mae"]
        c_rmse = candidate_metrics[name]["rmse"]
        if c_mae is None:
            continue
        if best_mae is None or c_mae < best_mae - 1e-6 or (
            abs(c_mae - best_mae) <= 1e-6 and c_rmse is not None and best_rmse is not None and c_rmse < best_rmse - 1e-6
        ):
            best_name = name
            best_mae = c_mae
            best_rmse = c_rmse

    model, best_hyperparams = _build_candidate_pipeline(best_name)
    model.fit(X, y)
    abs_residuals = [abs(yt - yp) for yt, yp in zip(y_eval, candidate_preds[best_name])]
    evaluation_metrics = {
        "mae": candidate_metrics[best_name]["mae"],
        "rmse": candidate_metrics[best_name]["rmse"],
        "eval_samples": len(eval_indices),
        "candidates": candidate_metrics,
    }
    return {
        "model": model,
        "best_name": best_name,
        "best_hyperparams": best_hyperparams,
        "X": X,
        "y": y,
        "abs_residuals": abs_residuals,
        "baseline_metrics": baseline_metrics,
        "evaluation_metrics": evaluation_metrics,
    }


def predict_subject_score(
    attempts: List[Dict[str, Any]],
    scenario: Dict[str, Any],
    calibration_bias: float = 0.0,
    calibration_samples: int = 0,
) -> Dict[str, Any]:
    """Fit a chronological student-and-subject score model from linked quiz outcome rows.

    Compares Ridge vs RandomForestRegressor (and XGBRegressor when installed and
    n >= 15) via strictly chronological expanding-window evaluation alongside
    last-score and subject/topic-mean baselines, computes an 80% conformal
    prediction interval from out-of-sample chronological residuals, and returns
    SHAP / exact linear feature attributions with a non-causal disclaimer.
    """
    model_info = {
        "model": "Per-student, per-subject chronological score model",
        "training_features": list(SCORE_FEATURES),
        "required_features": list(SCORE_FEATURES[:3]),
        "target": "observed quiz score (0-100)",
        "retrain_policy": "Refit on each prediction request using all eligible linked attempts for this student and subject.",
        "calibration_samples": calibration_samples,
        "calibration_minimum": SCORE_CALIBRATION_MIN_SAMPLES,
        "model_version": SCORE_MODEL_VERSION,
        "feature_schema_version": SCORE_FEATURE_SCHEMA_VERSION,
        "explainability_note": EXPLAINABILITY_NOTE,
    }
    valid_records = _extract_valid_score_records(attempts)
    n = len(valid_records)
    if n < SCORE_MIN_SAMPLES:
        return {
            "status": "insufficient_data",
            "score": None,
            "training_samples": n,
            "minimum_samples": SCORE_MIN_SAMPLES,
            "samples_remaining": SCORE_MIN_SAMPLES - n,
            "model_name": None,
            **model_info,
            "message": f"This subject needs {SCORE_MIN_SAMPLES - n} more linked quiz attempts before its model can train.",
        }

    x_scenario = np.asarray([[_to_float_or_nan(scenario.get(k)) for k in SCORE_FEATURES]], dtype=float)
    try:
        fitted = _fit_score_model(valid_records)
        model = fitted["model"]
        best_name = fitted["best_name"]
        best_hyperparams = fitted["best_hyperparams"]
        X = fitted["X"]
        abs_residuals = fitted["abs_residuals"]
        baseline_metrics = fitted["baseline_metrics"]
        evaluation_metrics = fitted["evaluation_metrics"]
        raw_score = max(0.0, min(100.0, float(model.predict(x_scenario)[0])))
    except Exception as exc:
        # Nothing is persisted between requests, so a failed fit leaves no broken model behind;
        # the caller records the failure and the next request refits from scratch.
        return {
            "status": "model_error",
            "score": None,
            "training_samples": n,
            "minimum_samples": SCORE_MIN_SAMPLES,
            **model_info,
            "model_name": "Ridge",
            "baseline_metrics": {},
            "message": f"The score model could not be trained on this history: {exc}",
        }
    applied_bias = float(calibration_bias) if calibration_samples >= SCORE_CALIBRATION_MIN_SAMPLES else 0.0
    score = max(0.0, min(100.0, raw_score + applied_bias))

    # 80% conformal prediction interval from chronological out-of-sample residuals.
    prediction_interval = _conformal_prediction_interval(score, abs_residuals, coverage=0.80)

    # Feature attributions (SHAP when available, deterministic fallback otherwise).
    feature_attributions, attribution_method = _compute_feature_attributions(
        model, X, x_scenario, SCORE_FEATURES, SCORE_FEATURE_LABELS, scenario
    )

    hours = list(range(8, 23))
    sweep_rows = []
    for hour in hours:
        candidate_scenario = dict(scenario)
        candidate_scenario["study_hour"] = hour
        sweep_rows.append([_to_float_or_nan(candidate_scenario.get(k)) for k in SCORE_FEATURES])
    sweep_array = np.asarray(sweep_rows, dtype=float)
    sweep_scores = [round(max(0.0, min(100.0, float(v) + applied_bias)), 1) for v in model.predict(sweep_array)]

    training_cutoff = (
        str(valid_records[-1]["created_at"])
        if valid_records[-1].get("created_at")
        else datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    )

    return {
        "status": "personalized_subject_model",
        "score": round(score, 1),
        "raw_score": round(raw_score, 1),
        "bias_correction": round(applied_bias, 2),
        "calibration_applied": calibration_samples >= SCORE_CALIBRATION_MIN_SAMPLES,
        "training_samples": n,
        "minimum_samples": SCORE_MIN_SAMPLES,
        **model_info,
        "model": f"Per-student, per-subject {best_name} (selected chronologically)",
        "model_name": best_name,
        "hyperparameters": best_hyperparams,
        "training_cutoff": training_cutoff,
        "evaluation_metrics": evaluation_metrics,
        "baseline_metrics": baseline_metrics,
        "prediction_interval": prediction_interval,
        "feature_attributions": feature_attributions,
        "attribution_method": attribution_method,
        "sweep_labels": [f"{h:02d}:00" for h in hours],
        "sweep_scores": sweep_scores,
        "model_description": (
            f"{best_name} selected by chronological expanding-window evaluation "
            f"(MAE {evaluation_metrics['mae']}, RMSE {evaluation_metrics['rmse']})."
        ),
    }


def predict_delayed_retention(
    attempts: List[Dict[str, Any]],
    scenario: Dict[str, Any],
) -> Dict[str, Any]:
    """Train a separate delayed-retention Ridge model exclusively on delayed quiz attempts.

    Only rows with ``is_delayed_retention == 1`` and valid ``initial_score``,
    ``delay_interval_days``, and observed delayed ``score`` are eligible.
    """
    valid_records: List[Dict[str, Any]] = []
    for idx, attempt in enumerate(attempts or []):
        try:
            if not bool(attempt.get("is_delayed_retention")):
                continue
            if attempt.get("score") is None:
                continue
            snapshot = _parse_snapshot(attempt.get("feature_snapshot"))
            merged = dict(snapshot)
            if attempt.get("initial_score") is not None:
                merged["initial_score"] = attempt.get("initial_score")
            if attempt.get("delay_interval_days") is not None:
                merged["delay_interval_days"] = attempt.get("delay_interval_days")
            if merged.get("initial_score") is None or merged.get("delay_interval_days") is None:
                continue
            init_score = float(merged["initial_score"])
            delay_days = float(merged["delay_interval_days"])
            score_val = float(attempt["score"])
            if not (math.isfinite(init_score) and math.isfinite(delay_days) and math.isfinite(score_val)):
                continue
            merged["initial_score"] = init_score
            merged["delay_interval_days"] = delay_days
            valid_records.append({
                "_idx": idx,
                "id": attempt.get("id"),
                "created_at": attempt.get("created_at"),
                "features": merged,
                "score": score_val,
            })
        except (TypeError, ValueError):
            continue

    valid_records = _order_chronologically(valid_records)
    n = len(valid_records)
    base_info = {
        "model": "Per-student delayed-retention Ridge regression",
        "model_name": "Ridge",
        "model_version": DELAYED_MODEL_VERSION,
        "feature_schema_version": DELAYED_FEATURE_SCHEMA_VERSION,
        "training_features": list(DELAYED_RETENTION_FEATURES),
        "required_features": ["initial_score", "delay_interval_days"],
        "target": "observed delayed retention quiz score (0-100)",
        "minimum_samples": DELAYED_RETENTION_MIN_SAMPLES,
        "explainability_note": EXPLAINABILITY_NOTE,
    }

    if n < DELAYED_RETENTION_MIN_SAMPLES:
        remaining = DELAYED_RETENTION_MIN_SAMPLES - n
        return {
            "status": "insufficient_data",
            "score": None,
            "predicted_retention_score": None,
            "training_samples": n,
            "samples_remaining": remaining,
            **base_info,
            "message": (
                f"Delayed retention forecasting needs {remaining} more completed delayed "
                f"retention quiz attempts (minimum {DELAYED_RETENTION_MIN_SAMPLES}) before training."
            ),
        }

    X = np.asarray(
        [[_to_float_or_nan(rec["features"].get(k)) for k in DELAYED_RETENTION_FEATURES] for rec in valid_records],
        dtype=float,
    )
    y = np.asarray([rec["score"] for rec in valid_records], dtype=float)
    initial_scores = np.asarray([rec["features"]["initial_score"] for rec in valid_records], dtype=float)

    # Strictly chronological expanding-window evaluation.
    eval_start = max(3, n - 40)
    if eval_start >= n:
        eval_start = max(1, n - 2)
    eval_indices = list(range(eval_start, n))

    y_eval: List[float] = []
    model_preds: List[float] = []
    immediate_preds: List[float] = []
    delayed_mean_preds: List[float] = []

    for t in eval_indices:
        y_hist = y[:t]
        y_eval.append(float(y[t]))
        immediate_preds.append(float(np.clip(initial_scores[t], 0.0, 100.0)))
        hist_mean = float(np.mean(y_hist))
        delayed_mean_preds.append(hist_mean)

        try:
            pipe, _ = _build_candidate_pipeline("Ridge")
            pipe.fit(X[:t], y[:t])
            pred_t = float(np.clip(pipe.predict(X[t:t + 1])[0], 0.0, 100.0))
        except Exception:
            pred_t = hist_mean
        model_preds.append(pred_t)

    evaluation_metrics = _regression_error_metrics(y_eval, model_preds)
    evaluation_metrics["eval_samples"] = len(eval_indices)
    baseline_metrics = {
        "immediate_score": _regression_error_metrics(y_eval, immediate_preds),
        "delayed_mean": _regression_error_metrics(y_eval, delayed_mean_preds),
    }

    model, hyperparams = _build_candidate_pipeline("Ridge")
    model.fit(X, y)

    x_scenario = np.asarray(
        [[_to_float_or_nan(scenario.get(k)) for k in DELAYED_RETENTION_FEATURES]],
        dtype=float,
    )
    score = max(0.0, min(100.0, float(model.predict(x_scenario)[0])))
    abs_residuals = [abs(yt - yp) for yt, yp in zip(y_eval, model_preds)]
    prediction_interval = _conformal_prediction_interval(score, abs_residuals, coverage=0.80)
    feature_attributions, attribution_method = _compute_feature_attributions(
        model, X, x_scenario, DELAYED_RETENTION_FEATURES, DELAYED_FEATURE_LABELS, scenario
    )

    interval_curve = []
    for days in (1, 3, 7, 14):
        cand = dict(scenario)
        cand["delay_interval_days"] = float(days)
        x_cand = np.asarray(
            [[_to_float_or_nan(cand.get(k)) for k in DELAYED_RETENTION_FEATURES]],
            dtype=float,
        )
        pred_days = max(0.0, min(100.0, float(model.predict(x_cand)[0])))
        interval_curve.append({
            "interval_days": days,
            "predicted_score": round(pred_days, 1),
        })

    init_val = scenario.get("initial_score")
    expected_drop = None
    if init_val is not None:
        try:
            expected_drop = round(float(init_val) - score, 1)
        except (TypeError, ValueError):
            expected_drop = None

    training_cutoff = (
        str(valid_records[-1]["created_at"])
        if valid_records[-1].get("created_at")
        else datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    )

    return {
        "status": "delayed_retention_model",
        "score": round(score, 1),
        "predicted_retention_score": round(score, 1),
        "expected_retention_drop": expected_drop,
        "training_samples": n,
        "samples_remaining": 0,
        **base_info,
        "hyperparameters": hyperparams,
        "training_cutoff": training_cutoff,
        "evaluation_metrics": evaluation_metrics,
        "baseline_metrics": baseline_metrics,
        "prediction_interval": prediction_interval,
        "feature_attributions": feature_attributions,
        "attribution_method": attribution_method,
        "interval_curve": interval_curve,
        "model_description": (
            f"Delayed-retention Ridge regression fit on {n} completed delayed quizzes "
            f"(chronological MAE {evaluation_metrics['mae']}, RMSE {evaluation_metrics['rmse']})."
        ),
    }


def calculate_workload_metrics(
    events: List[Dict[str, Any]],
    reference_date=None,
    commute_duration_min=None,
    pending_tasks: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Transparent day/week workload features from confirmed schedule rows and optional student-supplied tasks.

    Weekly class time is counted only on its weekday and overlapping periods
    are unioned so parallel/duplicate rows do not inflate occupied time.
    Weights are documented design parameters, not validated fatigue effects.
    """
    if isinstance(reference_date, str):
        try:
            today = date.fromisoformat(reference_date[:10])
        except ValueError:
            today = date.today()
    elif isinstance(reference_date, date):
        today = reference_date
    else:
        today = date.today()

    def as_date(value):
        try:
            return date.fromisoformat(str(value)[:10]) if value else None
        except ValueError:
            return None

    def is_active(ev, day):
        if ev.get('is_confirmed') is not None and not bool(ev.get('is_confirmed')):
            return False
        start = as_date(ev.get('valid_from'))
        end = as_date(ev.get('valid_to'))
        if start and day < start or end and day > end:
            return False
        event_date = as_date(ev.get('event_date'))
        if event_date:
            return event_date == day
        event_type = str(ev.get('event_type') or '').lower()
        if event_type == 'class':
            try:
                return int(ev.get('day_of_week')) == day.weekday()
            except (TypeError, ValueError):
                return False
        return False

    confirmed = [ev for ev in events if ev.get('is_confirmed') is None or bool(ev.get('is_confirmed'))]
    today_rows = [ev for ev in confirmed if is_active(ev, today)]
    class_rows = [ev for ev in today_rows if str(ev.get('event_type') or '').lower() == 'class']
    intervals = []
    for ev in class_rows:
        try:
            sh, sm = (int(part) for part in str(ev['start_time']).split(':')[:2])
            eh, em = (int(part) for part in str(ev['end_time']).split(':')[:2])
            start_min, end_min = sh * 60 + sm, eh * 60 + em
            if 0 <= start_min < end_min <= 24 * 60:
                intervals.append((start_min, end_min))
        except (KeyError, TypeError, ValueError):
            continue
    intervals.sort()
    occupied = []
    for start_min, end_min in intervals:
        if occupied and start_min <= occupied[-1][1]:
            occupied[-1] = (occupied[-1][0], max(occupied[-1][1], end_min))
        else:
            occupied.append((start_min, end_min))
    class_minutes = sum(end - start for start, end in occupied)
    class_hours = class_minutes / 60.0
    unique_classes = {(ev.get('day_of_week'), ev.get('start_time'), ev.get('end_time'),
                       str(ev.get('title') or '').strip().casefold()) for ev in class_rows}

    upcoming = []
    for offset in range(14):
        day = today + timedelta(days=offset)
        for ev in confirmed:
            if is_active(ev, day) and str(ev.get('event_type') or '').lower() != 'class':
                upcoming.append((day, ev))
    exams = [(day, ev) for day, ev in upcoming if 'exam' in str(ev.get('event_type') or '').lower()
             or 'assessment' in str(ev.get('event_type') or '').lower()]
    deadlines = [(day, ev) for day, ev in upcoming if 'deadline' in str(ev.get('event_type') or '').lower()
                 or 'project' in str(ev.get('event_type') or '').lower()]
    exams7 = [(day, ev) for day, ev in exams if (day - today).days < 7]
    exams14 = exams
    deadlines7 = [(day, ev) for day, ev in deadlines if (day - today).days < 7]
    deadlines14 = deadlines
    assignments7 = [(day, ev) for day, ev in deadlines7 if 'assignment' in str(ev.get('event_type') or '').lower()]
    projects7 = [(day, ev) for day, ev in deadlines7 if 'project' in str(ev.get('event_type') or '').lower()]
    next_exam_days = min(((day - today).days for day, _ in exams), default=None)
    next_deadline_days = min(((day - today).days for day, _ in deadlines), default=None)
    event_load_7 = round(class_hours * 8 + len(exams7) * 20 + len(deadlines7) * 12, 1)
    event_load_14 = round(class_hours * 8 + len(exams14) * 16 + len(deadlines14) * 8, 1)
    # Pending student-supplied tasks & optional effort-hour contribution (PRD §6.4).
    confirmed_pending_task_count: Optional[int] = None
    estimated_pending_effort_hours: Optional[float] = None
    pending_tasks_points = 0.0
    pending_tasks_source = 'none'
    if pending_tasks is not None:
        open_tasks = [
            t for t in pending_tasks
            if isinstance(t, dict) and str(t.get('status') or 'pending').strip().lower() != 'completed'
        ]
        confirmed_pending_task_count = len(open_tasks)
        if open_tasks:
            pending_tasks_source = 'student_supplied'
            effort_values = []
            for task in open_tasks:
                raw_effort = task.get('estimated_effort_hours')
                if raw_effort in (None, ''):
                    continue
                try:
                    val = float(raw_effort)
                    if math.isfinite(val) and val >= 0.0:
                        effort_values.append(val)
                except (TypeError, ValueError):
                    continue
            if effort_values:
                estimated_pending_effort_hours = round(sum(effort_values), 1)
                pending_tasks_points = round(min(25.0, estimated_pending_effort_hours * 3.0), 1)
            else:
                estimated_pending_effort_hours = None
                pending_tasks_points = round(min(15.0, len(open_tasks) * 3.0), 1)
        else:
            estimated_pending_effort_hours = 0.0
            pending_tasks_points = 0.0
            pending_tasks_source = 'none'

    # Configurable starting weights: class-hours 8 points/hour, assessment
    # proximity 20 points within seven days, deadline 12 points within seven days,
    # plus optional student-supplied pending task effort (3 pts/hr up to 25, or 3 pts/task up to 15).
    workload_score = min(100.0, class_hours * 8 + len(exams7) * 20 + len(deadlines7) * 12 + pending_tasks_points)
    commute_hours = None
    if commute_duration_min is not None:
        try:
            commute_hours = max(0.0, float(commute_duration_min)) / 60.0
        except (TypeError, ValueError):
            commute_hours = None
    scheduled_free_hours = max(0.0, 16.0 - class_hours - (commute_hours or 0.0))
    day_other_events = [ev for ev in today_rows if str(ev.get('event_type') or '').lower() != 'class']
    return {
        'as_of_date': today.isoformat(),
        'class_hours_day': round(class_hours, 1),
        'class_count_day': len(unique_classes),
        'scheduled_free_hours_day': round(scheduled_free_hours, 1),
        'commute_included_in_free_hours': commute_hours is not None,
        'exam_count_next_7d': len(exams7),
        'exam_count_next_14d': len(exams14),
        'days_to_next_exam': next_exam_days,
        'deadline_count_next_7d': len(deadlines7),
        'deadline_count_next_14d': len(deadlines14),
        'days_to_nearest_deadline': next_deadline_days,
        'assignment_deadline_load': len(assignments7),
        'project_deadline_load': len(projects7),
        'academic_event_count_day': len(unique_classes) + len(day_other_events),
        'academic_event_load_next_7d': event_load_7,
        'academic_event_load_next_14d': event_load_14,
        'confirmed_pending_task_count': confirmed_pending_task_count,
        'estimated_pending_effort_hours': estimated_pending_effort_hours,
        'pending_tasks_source': pending_tasks_source,
        'workload_score': round(workload_score, 1),
        'load_level': 'High' if workload_score > 60 else 'Moderate' if workload_score > 30 else 'Light',
        'workload_contributors': {
            'class_hours_points': round(class_hours * 8, 1),
            'exams_within_7d_points': len(exams7) * 20,
            'deadlines_within_7d_points': len(deadlines7) * 12,
            'pending_tasks_points': round(pending_tasks_points, 1),
        },
        'weight_policy': 'Design defaults: 8 points per scheduled class hour, 20 per exam/assessment within 7 days, 12 per deadline within 7 days, and up to 25 points for student-supplied pending task effort (3 pts/hr, or 3 pts/task up to 15 when effort is omitted); capped at 100. Not validated as fatigue or effectiveness effects.',
        'source_status': 'confirmed_records' if confirmed else 'no_confirmed_schedule',
    }


def _occupied_blocks(events: List[Dict[str, Any]], day: date) -> List[tuple]:
    """(start_min, end_min, event_type) for confirmed events that happen on `day`."""
    iso = day.isoformat()
    blocks = []
    for ev in events:
        if ev.get('is_confirmed') is not None and not bool(ev.get('is_confirmed')):
            continue
        if ev.get('valid_from') and str(ev['valid_from'])[:10] > iso:
            continue
        if ev.get('valid_to') and str(ev['valid_to'])[:10] < iso:
            continue
        if ev.get('event_date'):
            if str(ev['event_date'])[:10] != iso:
                continue
        else:
            # Undated rows are weekly recurring: they occur only on their weekday.
            try:
                if int(ev.get('day_of_week')) != day.weekday():
                    continue
            except (TypeError, ValueError):
                continue
        try:
            sh, sm = (int(part) for part in str(ev.get('start_time')).split(':')[:2])
            eh, em = (int(part) for part in str(ev.get('end_time')).split(':')[:2])
        except (TypeError, ValueError):
            continue
        if sh * 60 + sm < eh * 60 + em:
            blocks.append((sh * 60 + sm, eh * 60 + em, str(ev.get('event_type') or 'event').lower()))
    return blocks


def recommend_study_windows(
    events: List[Dict[str, Any]],
    reference_date=None,
    days: int = 1,
    commute_one_way_min: Optional[float] = None,
) -> List[Dict[str, Any]]:
    """
    Candidate 2-hour study windows over `days` days from `reference_date` (default today)
    that do not overlap confirmed academic events or, on class days, the commute to the
    first class and home from the last one. This is a schedule availability helper, not
    a sleep, fatigue or effectiveness model, so windows are listed in time order, not ranked.
    """
    if isinstance(reference_date, str):
        start_day = date.fromisoformat(reference_date[:10])
    else:
        start_day = reference_date or date.today()
    commute = float(commute_one_way_min) if commute_one_way_min else 0.0
    candidates = []
    ist_now = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
    current_ist_hour = ist_now.hour
    for offset in range(max(1, int(days))):
        day = start_day + timedelta(days=offset)
        blocks = _occupied_blocks(events, day)
        busy = [(start, end) for start, end, _ in blocks]
        classes = [(start, end) for start, end, kind in blocks if kind == 'class']
        commute_note = ''
        if commute and classes:
            first, last = min(s for s, _ in classes), max(e for _, e in classes)
            busy += [(first - commute, first), (last, last + commute)]
            commute_note = f' or your {round(commute)}-min commute around classes'
        class_hours = round(sum(e - s for s, e in classes) / 60.0, 1)
        min_hour = (current_ist_hour + 1) if (offset == 0 and day == ist_now.date()) else 8
        for hour in range(max(8, min_hour), 22):
            start_min, end_min = hour * 60, hour * 60 + 120
            if any(start_min < block_end and end_min > block_start for block_start, block_end in busy):
                continue
            candidates.append({
                'date': day.isoformat(),
                'day_offset': offset,
                'start_time': f"{hour:02d}:00",
                'end_time': f"{(hour + 2):02d}:00",
                'duration_hours': 2.0,
                'class_hours_that_day': class_hours,
                'reason': f'No confirmed academic event{commute_note} overlaps this window',
            })
    return candidates


def rank_study_windows(
    windows: List[Dict[str, Any]],
    attempts_by_subject: Optional[Dict[str, List[Dict[str, Any]]]] = None,
    base_scenario: Optional[Dict[str, Any]] = None,
    preferred_subject: Optional[str] = None,
    calibration_by_subject: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Rank candidate free study windows using a student's fitted score model (PRD §6.11).

    Refits the winning per-student subject model ONCE per call for speed, scores
    each candidate window's hour with optional subject bias calibration, attaches
    80% conformal prediction intervals and ranking metadata, and sorts descending
    by ``predicted_score`` (breaking ties by earliest day and start time).

    When no subject meets ``SCORE_MIN_SAMPLES`` eligible linked attempts, returns
    windows in their original chronological order with ``ranking_mode='availability_fallback'``.
    """
    if not windows:
        return []

    def _fallback() -> List[Dict[str, Any]]:
        out = []
        for idx, win in enumerate(windows):
            item = dict(win)
            item.setdefault('day_offset', 0)
            item['predicted_score'] = None
            item['prediction_interval'] = None
            item['ranking_mode'] = 'availability_fallback'
            item['ranked_subject'] = None
            item['model_name'] = None
            item['ranking_note'] = (
                f'Schedule availability order only (needs at least {SCORE_MIN_SAMPLES} '
                'linked quiz attempts in a subject for model ranking).'
            )
            out.append(item)
        return out

    eligible_map: Dict[str, List[Dict[str, Any]]] = {}
    for subj, raw_attempts in (attempts_by_subject or {}).items():
        subj_clean = str(subj or '').strip()
        if not subj_clean:
            continue
        valid = _extract_valid_score_records(raw_attempts)
        if len(valid) >= SCORE_MIN_SAMPLES:
            eligible_map[subj_clean] = valid

    if not eligible_map:
        return _fallback()

    selected_subject: Optional[str] = None
    if preferred_subject:
        pref_cf = str(preferred_subject).strip().casefold()
        for subj in eligible_map:
            if subj.casefold() == pref_cf:
                selected_subject = subj
                break
    if selected_subject is None:
        selected_subject = sorted(
            eligible_map.keys(),
            key=lambda s: (-len(eligible_map[s]), s.casefold()),
        )[0]

    target_records = eligible_map[selected_subject]
    try:
        fitted = _fit_score_model(target_records)
    except Exception:
        return _fallback()

    model = fitted['model']
    best_name = fitted['best_name']
    abs_residuals = fitted['abs_residuals']

    # Resolve optional subject calibration bias (accepts tuple (bias, samples) or dict).
    cal_bias = 0.0
    cal_samples = 0
    if calibration_by_subject:
        cal_entry = calibration_by_subject.get(selected_subject)
        if cal_entry is None:
            for key, val in calibration_by_subject.items():
                if str(key).strip().casefold() == selected_subject.casefold():
                    cal_entry = val
                    break
        if isinstance(cal_entry, (tuple, list)) and len(cal_entry) >= 2:
            try:
                cal_bias = float(cal_entry[0] or 0.0)
                cal_samples = int(cal_entry[1] or 0)
            except (TypeError, ValueError):
                cal_bias, cal_samples = 0.0, 0
        elif isinstance(cal_entry, dict):
            try:
                cal_bias = float(cal_entry.get('calibration_bias', cal_entry.get('bias', 0.0)) or 0.0)
                cal_samples = int(cal_entry.get('calibration_samples', cal_entry.get('samples', 0)) or 0)
            except (TypeError, ValueError):
                cal_bias, cal_samples = 0.0, 0

    applied_bias = cal_bias if cal_samples >= SCORE_CALIBRATION_MIN_SAMPLES else 0.0

    # Build base scenario with sensible defaults if caller left optional keys unset.
    scenario_template = dict(base_scenario or {})
    if scenario_template.get('subject_difficulty') in (None, ''):
        scenario_template['subject_difficulty'] = 3.0
    if scenario_template.get('prior_subject_score') in (None, ''):
        scenario_template['prior_subject_score'] = round(
            float(np.mean([rec['score'] for rec in target_records])), 2
        )

    feature_rows = []
    parsed_meta = []
    min_date_str = min((str(w.get('date') or '') for w in windows), default='')
    for idx, win in enumerate(windows):
        start_str = str(win.get('start_time') or '12:00')
        try:
            study_hour = int(start_str.split(':')[0])
        except (TypeError, ValueError):
            study_hour = 12
        dur_hrs = win.get('duration_hours')
        if dur_hrs in (None, ''):
            dur_hrs = scenario_template.get('study_duration_hrs') or 2.0
        cand = dict(scenario_template)
        cand['study_hour'] = study_hour
        cand['study_duration_hrs'] = float(dur_hrs)
        feature_rows.append([_to_float_or_nan(cand.get(k)) for k in SCORE_FEATURES])

        day_offset = win.get('day_offset')
        if day_offset is None:
            try:
                day_offset = (date.fromisoformat(str(win['date'])[:10]) - date.fromisoformat(min_date_str[:10])).days
            except Exception:
                day_offset = 0
        parsed_meta.append((idx, int(day_offset), start_str))

    try:
        raw_preds = model.predict(np.asarray(feature_rows, dtype=float))
    except Exception:
        return _fallback()

    ranked: List[Dict[str, Any]] = []
    for win, raw_val, (_, day_offset, start_str) in zip(windows, raw_preds, parsed_meta):
        score = round(max(0.0, min(100.0, float(raw_val) + applied_bias)), 1)
        interval = _conformal_prediction_interval(score, abs_residuals, coverage=0.80)
        orig_reason = str(win.get('reason') or 'No confirmed academic event overlaps this window')
        item = dict(win)
        item['day_offset'] = day_offset
        item['predicted_score'] = score
        item['prediction_interval'] = {
            'low': interval['low'],
            'high': interval['high'],
            'coverage': interval['coverage'],
            'half_width': interval['half_width'],
        }
        item['ranking_mode'] = 'model_ranked'
        item['ranked_subject'] = selected_subject
        item['model_name'] = best_name
        item['training_samples'] = len(target_records)
        item['reason'] = f"Estimated {score:.1f}% for {selected_subject} at {start_str} · {orig_reason}"
        item['ranking_note'] = (
            'Model-based estimate from your historical study and quiz patterns; '
            'reflects associations, not causal proof.'
        )
        ranked.append(item)

    ranked.sort(key=lambda w: (-w['predicted_score'], w['day_offset'], str(w.get('date') or ''), str(w.get('start_time') or '')))
    return ranked


def predict_retention_context_aware(
    study_duration_hrs: float,
    study_hour: int,
    fatigue_info: Dict[str, Any],
    workload_info: Dict[str, Any],
    commute_info: Dict[str, Any],
    subject_difficulty: float = 3.0
) -> Dict[str, Any]:
    """Deprecated heuristic; kept only for compatibility and never used for user predictions."""
    return {'ensemble': None, 'uncertainty': None, 'model_status': 'disabled_no_trained_model'}
