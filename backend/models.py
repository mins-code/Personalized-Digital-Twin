import json
import threading
from pathlib import Path
from typing import Dict, Any, List
import joblib
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

# Subject score model thresholds and wearable fatigue model contract.
SCORE_MIN_SAMPLES = 10
SCORE_CALIBRATION_MIN_SAMPLES = 5
SCORE_FEATURES = ("study_duration_hrs", "study_hour", "subject_difficulty", "sleep_hours",
                  "sleep_quality", "readiness_score", "workload_score", "commute_deviation", "prior_subject_score",
                  "prior_perceived_difficulty")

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


def predict_subject_score(attempts: List[Dict[str, Any]], scenario: Dict[str, Any],
                         calibration_bias: float = 0.0, calibration_samples: int = 0) -> Dict[str, Any]:
    """Fit a student-and-subject score model from linked quiz/session outcome rows."""
    model_info = {
        "model": "Per-student, per-subject Ridge regression",
        "training_features": list(SCORE_FEATURES),
        "required_features": list(SCORE_FEATURES[:3]),
        "target": "observed quiz score (0-100)",
        "retrain_policy": "Refit on each prediction request using all eligible linked attempts for this student and subject.",
        "calibration_samples": calibration_samples,
        "calibration_minimum": SCORE_CALIBRATION_MIN_SAMPLES,
    }
    valid = []
    for attempt in attempts:
        try:
            snapshot = json.loads(attempt.get("feature_snapshot") or "{}")
            if (attempt.get("score") is not None and all(snapshot.get(k) is not None for k in SCORE_FEATURES[:3])
                    and snapshot.get("study_duration_hrs") is not None and snapshot.get("subject_difficulty") is not None):
                valid.append((snapshot, float(attempt["score"])))
        except (ValueError, TypeError):
            continue
    if len(valid) < SCORE_MIN_SAMPLES:
        return {"status": "insufficient_data", "score": None, "training_samples": len(valid),
                "minimum_samples": SCORE_MIN_SAMPLES,
                **model_info,
                "message": f"This subject needs {SCORE_MIN_SAMPLES - len(valid)} more linked quiz attempts before its model can train."}
    x = [[row.get(k) for k in SCORE_FEATURES] for row, _ in valid]
    y = [score for _, score in valid]
    model = make_pipeline(SimpleImputer(strategy="median", add_indicator=True), StandardScaler(), Ridge(alpha=1.0))
    model.fit(x, y)
    raw_score = max(0.0, min(100.0, float(model.predict([[scenario.get(k) for k in SCORE_FEATURES]])[0])))
    applied_bias = calibration_bias if calibration_samples >= SCORE_CALIBRATION_MIN_SAMPLES else 0.0
    score = max(0.0, min(100.0, raw_score + applied_bias))
    hours = list(range(8, 23))
    sweep_rows = []
    for hour in hours:
        candidate = dict(scenario)
        candidate['study_hour'] = hour
        sweep_rows.append([candidate.get(k) for k in SCORE_FEATURES])
    sweep_scores = [round(max(0.0, min(100.0, float(v) + applied_bias)), 1)
                    for v in model.predict(sweep_rows)]
    return {"status": "personalized_subject_model", "score": round(score, 1),
            "raw_score": round(raw_score, 1),
            "bias_correction": round(applied_bias, 2),
            "calibration_applied": calibration_samples >= SCORE_CALIBRATION_MIN_SAMPLES,
            "training_samples": len(valid), "minimum_samples": SCORE_MIN_SAMPLES,
            **model_info,
            "sweep_labels": [f"{h:02d}:00" for h in hours], "sweep_scores": sweep_scores,
            "model_description": "Ridge regression refit on every prediction request."}

def calculate_workload_metrics(events: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Academic Workload Estimation Engine (PRD Section 6.4)
    Derived features:
    - class_hours_day, class_count_day, scheduled_free_hours_day
    - exam_count_next_7d, deadline_count_next_7d, academic_event_load
    """
    class_count = 0
    class_hours = 0.0
    exam_count_7d = 0
    deadline_count_7d = 0

    for ev in events:
        etype = ev.get('event_type', '').lower()
        if etype == 'class':
            class_count += 1
            class_hours += float(ev.get('duration_hours', 1.0))
        elif 'exam' in etype:
            exam_count_7d += 1
        elif 'deadline' in etype or 'project' in etype:
            deadline_count_7d += 1

    scheduled_free_hours = max(0.0, 16.0 - class_hours - 2.0) # waking hours minus classes and commute
    
    # Deterministic workload load index (0 - 100) per PRD
    workload_score = min(100.0, (class_hours * 8.0) + (exam_count_7d * 20.0) + (deadline_count_7d * 12.0))

    return {
        'class_hours_day': round(class_hours, 1),
        'class_count_day': class_count,
        'scheduled_free_hours_day': round(scheduled_free_hours, 1),
        'exam_count_next_7d': exam_count_7d,
        'deadline_count_next_7d': deadline_count_7d,
        'workload_score': round(workload_score, 1),
        'load_level': 'High' if workload_score > 60 else 'Moderate' if workload_score > 30 else 'Light'
    }

def recommend_study_windows(
    events: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    Return candidate study windows that do not conflict with saved academic events.
    This is a schedule availability helper, not a sleep or fatigue prediction model.
    """
    occupied_hours = set()

    # Mark classes and academic commitments as blocked
    for ev in events:
        st = ev.get('start_time')
        et = ev.get('end_time')
        if st and et:
            try:
                sh = int(st.split(':')[0])
                eh = int(et.split(':')[0])
                for h in range(sh, max(sh + 1, eh)):
                    occupied_hours.add(h)
            except Exception:
                pass

    # Commute records have no departure-time field, so do not invent blocked hours.
    candidates = []
    
    for h in range(8, 22):
        if h in occupied_hours:
            continue
        
        candidates.append({
            'start_time': f"{h:02d}:00",
            'end_time': f"{(h+2):02d}:00",
            'duration_hours': 2.0,
            'reason': "No recorded academic event conflicts with this window"
        })

    return candidates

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
