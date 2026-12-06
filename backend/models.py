import json
import threading
from pathlib import Path
from typing import Dict, Any, List
from datetime import date, datetime, timedelta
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

def calculate_workload_metrics(events: List[Dict[str, Any]], reference_date=None,
                               commute_duration_min=None) -> Dict[str, Any]:
    """Transparent day/week workload features from confirmed schedule rows.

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
    # Configurable starting weights: class-hours 8 points/hour, assessment
    # proximity 20 points within seven days, deadline 12 points within seven days.
    workload_score = min(100.0, class_hours * 8 + len(exams7) * 20 + len(deadlines7) * 12)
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
        'confirmed_pending_task_count': None,
        'estimated_pending_effort_hours': None,
        'workload_score': round(workload_score, 1),
        'load_level': 'High' if workload_score > 60 else 'Moderate' if workload_score > 30 else 'Light',
        'workload_contributors': {
            'class_hours_points': round(class_hours * 8, 1),
            'exams_within_7d_points': len(exams7) * 20,
            'deadlines_within_7d_points': len(deadlines7) * 12,
        },
        'weight_policy': 'Design defaults: 8 points per scheduled class hour, 20 per exam/assessment within 7 days, 12 per deadline within 7 days; capped at 100. Not validated as fatigue or effectiveness effects.',
        'source_status': 'confirmed_records' if confirmed else 'no_confirmed_schedule',
    }

def recommend_study_windows(
    events: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    Return candidate study windows that do not conflict with saved academic events.
    This is a schedule availability helper, not a sleep or fatigue prediction model.
    """
    today = date.today()
    occupied = []
    for ev in events:
        if ev.get('is_confirmed') is not None and not bool(ev.get('is_confirmed')):
            continue
        start_date = ev.get('valid_from')
        end_date = ev.get('valid_to')
        if start_date and str(start_date)[:10] > today.isoformat():
            continue
        if end_date and str(end_date)[:10] < today.isoformat():
            continue
        event_date = ev.get('event_date')
        if event_date:
            if str(event_date)[:10] != today.isoformat():
                continue
        elif str(ev.get('event_type') or '').lower() == 'class':
            try:
                if int(ev.get('day_of_week')) != today.weekday():
                    continue
            except (TypeError, ValueError):
                continue
        start, end = ev.get('start_time'), ev.get('end_time')
        if not start or not end:
            continue
        try:
            sh, sm = (int(part) for part in str(start).split(':')[:2])
            eh, em = (int(part) for part in str(end).split(':')[:2])
            if sh * 60 + sm < eh * 60 + em:
                occupied.append((sh * 60 + sm, eh * 60 + em))
        except (TypeError, ValueError):
            continue

    candidates = []
    for hour in range(8, 22):
        start_min = hour * 60
        end_min = start_min + 120
        if end_min > 24 * 60 or any(start_min < block_end and end_min > block_start
                                    for block_start, block_end in occupied):
            continue
        candidates.append({
            'start_time': f"{hour:02d}:00",
            'end_time': f"{(hour + 2):02d}:00",
            'duration_hours': 2.0,
            'reason': 'No confirmed academic event conflicts with this window',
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
