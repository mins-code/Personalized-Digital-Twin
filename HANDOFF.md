# CogniSync Project Handoff

This document records the current implementation state and the remaining external/pilot work for CogniSync, aligned with `CogniSync_PRD_v1.2.md`. “Implemented” means code and automated verification exist in this checkout; external mobile apps, third-party cloud OAuth approvals, and human pilot studies are explicitly listed as remaining work.

## 1. Product overview

CogniSync is a personalized study workspace with a React frontend, Flask API, SQLite persistence, Gemini-supported document tools, ChromaDB retrieval, academic schedule and task context, commute/health adapters, and personalized ML models. Its central data path is:

1. A student uploads text-based or scanned course PDFs, confirms the subject folder, studies (with optional passive in-app session capture), logs confirmed study sessions, and completes immediate and delayed quizzes.
2. CogniSync stores quiz attempts, per-question metadata, and canonical point-in-time feature snapshots (`backend/context_builder.py`) to avoid data leakage.
3. Per-student, per-subject models estimate next-quiz scores (with chronological baselines, 80% conformal intervals, calibration bias, and SHAP/linear attributions) and separate delayed-retention scores once data thresholds are met.
4. Confirmed timetables, academic calendars, student-supplied pending tasks, commute routes/trips, and optional wearable health records feed deterministic workload, study-window ranking, and what-if scenario calculations.

The interface uses a dark olive/charcoal theme with DM Sans / DM Serif Display typography, responsive 375px-safe layouts, keyboard focus indicators, and linked accessible form labels across public and authenticated routes.

## 2. Implemented in this checkout

### Platform, authentication, profile, and privacy

- Flask registration/login/logout with Werkzeug password hashing (`generate_password_hash` / `check_password_hash`) and transparent upgrade of legacy 64-char SHA-256 hashes on login (`backend/db.py`).
- User-scoped profile management (`GET/PUT /api/profile`: timezone, institution, semester, commute opt-in/pause), full JSON data export (`GET /api/export-data`, excluding `password_hash`), and permanent account deletion (`DELETE /api/account` removing DB rows, uploads, schedules, and ChromaDB vectors) via `backend/routes_profile.py` and `SettingsPage.jsx`.
- In-place SQLite startup migrations with `COGNISYNC_DB_PATH` override support for isolated tests and demo databases.

### Study workspace, OCR, activity capture, and meaning checker

- Study PDF upload supporting both selectable text and scanned/image-only pages via lazy OCR fallback in `backend/rag_engine.py` (chunks tagged with `ocr_used`), Gemini subject classification with student confirmation, ChromaDB chunk indexing/retrieval, and safe single/all PDF deletion.
- Gemini-grounded topic summaries and quizzes with saved summary library, per-question storage (`quiz_questions`), and student content reporting (`GET/POST /api/content-reports`).
- In-app study activity capture (`StudyActivityTracker.jsx`, `backend/routes_activity.py`): tracks active study time with visibility + 2-minute idle pause, logs `/api/study-events`, clusters open candidate sessions (`> 20 min` inactivity gap), and lets students Confirm or Dismiss candidates in the floating tracker bar or `StudyLogPage.jsx`.
- Textbook Meaning-Preservation Checker (`backend/meaning_checker.py`, `backend/routes_meaning.py`, `MeaningCheckerPanel.jsx`): atomic claim splitting, TF-IDF alignment with page citations, local-first lazy NLI loader combined with deterministic rules (numbers/units/dates, negation flips, condition/exception drops, technical-term drift), advisory disclaimer banner, and Gemini-assisted revision + automatic re-check (`/api/revise-simplification`).
- Reproducible 56-claim, 7-category meaning-checker evaluation benchmark under `meaning_eval/` (`labelled_claims.json`, `evaluate_meaning_checker.py`, `evaluation_results.json`, `evaluation_report.md`).

### Score, delayed retention, fatigue, and model lifecycle

- Canonical point-in-time context builder (`backend/context_builder.py`) shared across quiz submission, delayed quizzes, what-if forecasts, retention scenarios, and study-window ranking (enforcing staleness windows: 3 days for health, 14 days for commute; profile timezone study hour; point-in-time pending task filtering).
- Next-quiz score model (`backend/models.py`): chronological expanding-window comparison of `Ridge` vs `RandomForestRegressor` (and `XGBRegressor` when installed and `n >= 15`), preferring `Ridge` on ties; chronological `last_score`, `topic_mean`, and `subject_mean` baselines; split-conformal 80% `prediction_interval`; SHAP (`LinearExplainer` / `TreeExplainer`) with deterministic linear fallback `feature_attributions` and explicit non-causal note; residual calibration parity between `/api/predict-instant` and `/api/retention-scenario`.
- Delayed retention workflow (`backend/routes_retention.py`, `DelayedQuizPanel.jsx`): scheduling (`1/3/7/14` days), overdue/missed handling, duplicate-avoiding follow-up quiz generation, delayed submission storing `is_delayed_retention = 1` + `initial_score` + `delay_interval_days`, and a separate delayed-retention Ridge predictor (`predict_delayed_retention`, threshold 6 linked delayed attempts) with interval curve and baselines.
- Model lifecycle registry (`backend/ml_registry.py`, `GET /api/model-status`): tracks versions, feature schema, sample counts, metrics, baseline metrics, and explicit status labels (`personal model active`, `using shared pretrained model`, `not enough labeled data`, `model unavailable`).
- Pretrained 16-feature wearable random forest (`fatigue_model/src/train_random_forest.py` -> `fatigue_model/models/random_forest_model.joblib`) with manual sleep-only mapping and feature-coverage reporting. Personalized fatigue retraining from unlabeled logs is intentionally NOT performed.

### Timetable, pending tasks, workload, and model-ranked windows

- Full 7-day weekly timetable grid (Mon–Sun), PDF/image Gemini Vision extraction, variant review, manual events CRUD, and active-schedule overlap/conflict enforcement (`TimetablePage.jsx`, `schedule_engine.py`).
- Student-supplied pending tasks & effort hours (`backend/routes_tasks.py`, `pending_tasks` table, `PendingTasksPanel.jsx` on Dashboard & Timetable) feeding transparently into `calculate_workload_metrics` (`confirmed_pending_task_count`, `estimated_pending_effort_hours`, `workload_contributors['pending_tasks_points']`, `pending_tasks_source`).
- Multi-day conflict-free study windows (Today / Tomorrow / Next 7 days switcher on `DashboardPage.jsx`) with commute blocks around class days and model-based ranking (`rank_study_windows` in `backend/models.py`): scores candidate hours with the fitted subject model when `>= 10` linked attempts exist (`ranking_mode: 'model_ranked'`, `predicted_score`, `ranked_subject`, `prediction_interval`) and falls back transparently to chronological availability (`ranking_mode: 'availability_fallback'`) below threshold.

### Commute routing and wearable health lifecycle

- Zero-key OpenStreetMap + Leaflet interactive map (`CommutePage.jsx`), server-side Photon/Nominatim geocoding + OSRM driving ETA with optional `TOMTOM_API_KEY` live-traffic adapter and rate/quota guard (`backend/routing_provider.py`, `backend/routes_commute.py`).
- Privacy-first opt-in and pause toggles (off by default), inline record edit/delete, and authenticated idempotent geofence webhook (`POST /api/commute/event`) storing derived trips without raw GPS traces.
- Provider-agnostic wearable health sync lifecycle (`backend/health_provider.py`, `backend/routes_health.py`, `HealthConnectionPanel.jsx`) with demo mock mode (`COGNISYNC_HEALTH_MOCK=1`), idempotent upserts, provenance, missing-as-NULL, delete-on-disconnect, and direct Health Connect phone push (`POST /api/health/push`, `backend/health_features.py`, contract in `backend/HEALTH_CONNECT.md`).

### Automated verification and demo seeding

- Disposable demo seeder (`backend/seed_demo.py`, defaulting to `backend/demo_cognisync.db`) creating `demo_student` / `DemoPass123!` with linked sessions, immediate + delayed quizzes, predictions, schedules, pending tasks, commute pins/records, and health records.
- Comprehensive pytest suite under `backend/tests/` plus `score_model/tests/test_intervals.py` and `meaning_eval/evaluate_meaning_checker.py`.

## 3. Remaining external integrations and pilot work

### Native Android companion app (commute geofences + Health Connect client)

The backend contracts are implemented and tested (`POST /api/commute/event` and `POST /api/health/push`, documented in `backend/HEALTH_CONNECT.md` and `CommutePage.jsx`). What remains is building the native Android client itself:

1. Background geofence transition detector for Home/College calling `POST /api/commute/event` with timestamps, direction, confidence, and `idempotency_key` (no raw GPS traces), plus offline retry queue and justified permission UX.
2. Android Health Connect reader querying consented daily sleep/activity/heart-rate records and pushing them to `POST /api/health/push`.
3. Real-device battery, permission-revocation, and offline-sync validation.

### Google Health cloud API OAuth provider

The sync lifecycle (`backend/health_provider.py`, `backend/routes_health.py`, `HealthConnectionPanel.jsx`) is ready; what remains is adding a live `google` provider branch once account/API eligibility is confirmed:

1. Complete a technical PoC against current Google Health API scopes, eligibility, and source compatibility (Fitbit/Pixel).
2. Implement server-side OAuth authorization/callback, encrypted token storage, refresh, and revocation.
3. Validate field mappings and missing-data handling against real wearable accounts.

### Human pilot studies and model validation

1. **Overall scenario index weights:** evaluate and calibrate the configurable four-component weights in `/api/retention-scenario` with pilot students and domain reviewers; preserve non-causal disclaimers.
2. **Fatigue personalization policy:** before ever personalizing fatigue beyond the shared pretrained artifact, collect a privacy-reviewed, compatible student fatigue target label alongside sensor windows and validate participant-level generalization.
3. **Real-student longitudinal validation:** evaluate the 10-attempt score threshold, delayed-retention predictor (6-attempt threshold), study-window ranking lift, and meaning-checker human agreement on real student cohorts.

## 4. PRD status summary

| PRD area | Current state | Remaining emphasis |
|---|---|---|
| 6.1 Authentication/profile | Implemented: Werkzeug hashing + legacy SHA-256 upgrade, `/api/profile` (timezone/institution/semester), `/api/export-data`, `/api/account` deletion, accessible auth pages | Production HTTPS/cookie hardening and deployment review |
| 6.2 Google Health | Implemented: provider-agnostic sync lifecycle (`/api/health/status\|connect\|sync\|disconnect`, `COGNISYNC_HEALTH_MOCK=1`), `HealthConnectionPanel.jsx`, and `/api/health/push` computing 16 fatigue features server-side (`backend/HEALTH_CONNECT.md`) | Native Android Health Connect client; Google Health cloud OAuth provider branch; real-device validation |
| 6.3 Timetable/calendar | Implemented: PDF/image Gemini Vision extraction, 7-day Mon–Sun grid, manual events CRUD, variants, active conflict checks, confirmation | Diverse institutional PDF validation and DST edge cases |
| 6.4 Workload | Implemented: deterministic confirmed-event features, multi-day views, commute-trip adjustment, student-supplied pending tasks & effort (`PendingTasksPanel.jsx`, `/api/tasks`) | Evidence-based weight calibration in pilot evaluation |
| 6.5 Android commute/Maps | Implemented: zero-key Photon/Nominatim + OSRM routing, optional `TOMTOM_API_KEY` live-traffic adapter, Leaflet OpenStreetMap UI (`CommutePage.jsx`), opt-in/pause controls, edit/delete, idempotent `/api/commute/event` webhook | Native Android background geofence companion app and field testing |
| 6.6 Study workspace | Implemented: text + scanned PDF OCR fallback (`rag_engine.py`), Gemini classification/RAG summaries/quizzes, question-level storage (`quiz_questions`), content reports (`/api/content-reports`) | Production error/quality monitoring across large textbook corpora |
| 6.7 Session capture | Implemented: `StudyActivityTracker.jsx` (visibility + 2-min idle pause), `/api/study-events`, candidate session clustering, Confirm/Dismiss UI in tracker bar & `StudyLogPage.jsx` | Longitudinal accuracy review of passive vs confirmed durations |
| 6.8 Next-quiz score | Implemented: chronological expanding-window Ridge/RF/XGB selection, last-score & topic-mean baselines, 80% conformal intervals, SHAP/linear attributions, residual calibration, `ml_registry.py` | Longitudinal threshold & feature-ablation validation with real students |
| 6.9 Delayed retention | Implemented: delayed quiz scheduling (`1/3/7/14` days), duplicate-avoiding generation, delayed submission (`DelayedQuizPanel.jsx`), separate `predict_delayed_retention` model & interval curve | Real-cohort evaluation of delayed retention accuracy and spacing intervals |
| 6.10 Fatigue/readiness | Implemented: pretrained 16-feature RF inference, manual sleep-only mapping, feature coverage, Health Connect push feature computation | Real wearable validation and supervised label collection before any user-level adaptation |
| 6.11 Study-time recommendations | Implemented: 1–7 day conflict-free windows with commute blocks, Dashboard Today/Tomorrow/7-day switcher, and model-ranked windows (`rank_study_windows`) with availability fallback | Pilot evaluation of recommendation effectiveness |
| 6.12 Dashboard/history | Implemented: full `/api/quiz-history` analytics (subject filter + immediate/delayed split), model/source freshness badges, delayed queue, pending tasks, 375px mobile a11y pass | Real-device cross-browser QA |
| 6.13 What-if/explainability | Implemented: canonical point-in-time `context_builder.py`, configurable scenario weights, per-component contributions & missing reasons, SHAP/linear bars with non-causal disclaimer, delayed scenario forecast | Pilot evaluation of explainability comprehension |
| 6.14 Meaning checker | Implemented: `meaning_checker.py` (lazy NLI + deterministic number/unit/negation/condition/term rules), `/api/check-meaning`, `/api/revise-simplification`, `MeaningCheckerPanel.jsx`, 56-claim 7-category benchmark (`meaning_eval/`) | Optional pre-bundled local NLI model deployment and educator review of benchmark |

## 5. Local commands

From the repository root:

```bash
# 1. Python environment & dependencies
python -m venv .venv
source .venv/bin/activate        # PowerShell: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 2. Generate the pretrained fatigue artifact (gitignored on fresh clones)
python fatigue_model/src/train_random_forest.py

# 3. Run the Flask API
python backend/app.py
```

In a second terminal:

```bash
cd frontend-react
npm install
npm start
```

Verification, demo seeding, and evaluation commands:

```bash
# Seed a disposable synthetic demo database (never touches backend/cognisync.db)
python backend/seed_demo.py

# Run backend pytest suite & score interval check
pytest backend/tests
python score_model/tests/test_intervals.py

# Run the 56-claim meaning-checker evaluation benchmark
python meaning_eval/evaluate_meaning_checker.py

# Frontend production build check (0 errors / 0 warnings)
cd frontend-react && CI=true npm run build
```

Set `GEMINI_API_KEY` and `COGNISYNC_SECRET_KEY` in the repository-root `.env` (optional: `TOMTOM_API_KEY` for live-traffic commute ETAs, `COGNISYNC_HEALTH_MOCK=1` for demo wearable sync, `MEANING_NLI_MODEL` for local NLI). Keep server credentials out of frontend environment variables.
