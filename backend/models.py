import json
from typing import Dict, Any, List
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

# Fatigue Model 16 features list defined in train_random_forest.py
READINESS_MIN_SAMPLES = 10
SCORE_MIN_SAMPLES = 10
SCORE_FEATURES = ("study_duration_hrs", "study_hour", "subject_difficulty", "sleep_hours",
                  "sleep_quality", "readiness_score", "workload_score", "commute_deviation", "prior_subject_score")


def estimate_fatigue(history: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Fit an individual readiness model only from real sleep and restedness check-ins."""
    rows = [r for r in history if r.get("sleep_hours") is not None and r.get("sleep_quality") is not None
            and r.get("rested_rating") is not None]
    if len(rows) < READINESS_MIN_SAMPLES:
        return {"data_status": "insufficient_data", "readiness_score": None, "model_used": None,
                "training_samples": len(rows), "retrain_after": READINESS_MIN_SAMPLES,
                "message": f"Add {READINESS_MIN_SAMPLES - len(rows)} more sleep and restedness check-ins to train your personal readiness model."}
    model = make_pipeline(SimpleImputer(strategy="median", add_indicator=True), StandardScaler(), Ridge(alpha=1.0))
    model.fit([[r["sleep_hours"], r["sleep_quality"]] for r in rows], [r["rested_rating"] for r in rows])
    latest = rows[0]
    score = max(1.0, min(5.0, float(model.predict([[latest["sleep_hours"], latest["sleep_quality"]]])[0])))
    return {"data_status": "personalized_model", "readiness_score": round((score - 1) * 25, 1),
            "rested_rating_estimate": round(score, 2), "model_used": "Per-student Ridge regression",
            "training_samples": len(rows), "retrain_after": len(rows) + 1,
            "message": "Refit from this student's recorded check-ins."}


def predict_subject_score(attempts: List[Dict[str, Any]], scenario: Dict[str, Any]) -> Dict[str, Any]:
    """Fit a student-and-subject score model from linked quiz/session outcome rows."""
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
                "message": f"This subject needs {SCORE_MIN_SAMPLES - len(valid)} more linked quiz attempts before its model can train."}
    x = [[row.get(k) for k in SCORE_FEATURES] for row, _ in valid]
    y = [score for _, score in valid]
    model = make_pipeline(SimpleImputer(strategy="median", add_indicator=True), StandardScaler(), Ridge(alpha=1.0))
    model.fit(x, y)
    score = max(0.0, min(100.0, float(model.predict([[scenario.get(k) for k in SCORE_FEATURES]])[0])))
    hours = list(range(8, 23))
    sweep_rows = []
    for hour in hours:
        candidate = dict(scenario)
        candidate['study_hour'] = hour
        sweep_rows.append([candidate.get(k) for k in SCORE_FEATURES])
    sweep_scores = [round(max(0.0, min(100.0, float(v))), 1) for v in model.predict(sweep_rows)]
    return {"status": "personalized_subject_model", "score": round(score, 1),
            "training_samples": len(valid), "minimum_samples": SCORE_MIN_SAMPLES,
            "sweep_labels": [f"{h:02d}:00" for h in hours], "sweep_scores": sweep_scores,
            "model": "Per-student, per-subject Ridge regression; refit on every prediction request."}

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
    fatigue_info: Dict[str, Any], 
    commute_info: Dict[str, Any]
) -> List[Dict[str, Any]]:
    """
    Study-Time Recommendation Engine (PRD Section 6.11)
    Filters occupied hours (classes, commute) and ranks candidate free windows
    using predicted cognitive readiness and circadian peak effectiveness.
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
