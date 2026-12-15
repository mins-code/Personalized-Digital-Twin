# CogniSync Project Handoff

This document records the current implementation state and the remaining work required to integrate and validate CogniSync end to end. It is based on the repository implementation and `CogniSync_PRD_v1.2.md`. “Implemented” means code exists in this checkout; it does not mean a third-party integration or production behavior has passed an end-to-end run.

## 1. Product overview

CogniSync is a personalized study workspace with a React frontend, Flask API, SQLite persistence, Gemini-supported document tools, ChromaDB retrieval, academic schedule context, and research/personalized models. Its central data path is:

1. A student uploads course material, reviews the subject folder, studies, records a confirmed session, and completes a quiz.
2. CogniSync stores the quiz outcome and links it to a study session when the flow supplies one.
3. A per-student, per-subject score model can use eligible linked outcomes to estimate a future quiz score.
4. Confirmed timetable, academic calendar, commute, and health context can contribute to planning and scenario calculations when those records are available.

The interface uses a dark olive/charcoal background with editorial headings and muted green accents. The recent UI pass improves global typography, spacing, cards, controls, dropdown indicators, navigation behavior, focus states, and small-screen layout while retaining that background direction.

## 2. Implemented in this checkout

### Platform and study workspace

- Flask registration, login/logout, session-based authentication, and user-scoped API records.
- In-place SQLite startup migrations for newer fields.
- PDF upload, text extraction/chunking, Gemini subject classification with student confirmation/editing, subject-based storage, and ChromaDB indexing/retrieval.
- Gemini-grounded topic summaries and quizzes based on retrieved document passages.
- Saved summaries in the Dashboard library.
- PDF deletion and vector-index cleanup paths.
- Quiz attempts stored with subject and score; the study-log quiz flow links a quiz score to a confirmed study session.
- Study sessions support optional manually entered sleep duration when wearable input is absent.
- Forecast records can be matched with later quiz scores; prediction error and absolute error are stored for the closed feedback loop.

### Score and fatigue models

- Next-quiz score model: a per-student, per-subject Ridge model that requires at least 10 eligible linked quiz attempts. The current implementation refits from the eligible history on each forecast request. It does not need to wait for 10 *new* attempts after every refit.
- Forecast calibration: matched forecast residuals are available to apply a subject-specific bias correction after the configured minimum matched forecasts.
- Fatigue estimate: existing pretrained random-forest artifact using 16 wearable-derived input features and its dataset-defined tiredness label. Latest wearable records are read if present; manual sleep duration can fill the sleep-duration feature only. Missing values are handled by the model pipeline and coverage is reported.
- **Not implemented:** personalized fatigue-model training from each student’s data. The existing pretrained fatigue artifact does not retrain from logs. A sensor record by itself is not a fatigue training example; a compatible user-specific target/label and a validated update policy are needed.

### Timetable and academic calendar

- Upload endpoint accepts PDF and PNG/JPG/JPEG/WEBP images. PDF pages are rendered for Gemini Vision so scanned pages and table geometry can be considered alongside selectable text; up to 12 pages are processed, with a warning for longer PDFs.
- Extraction is stored as reviewable drafts with source page, confidence, notes, and timetable variants. The prompt covers merged time ranges, course-code legends, breaks, and separate section/classroom layouts.
- Timetable UI provides upload/drop, variant selection, weekly grid, editable records, effective date range, add/delete, confirmation, and replacement of an active schedule.
- Calendar events support one-off dates and optional times. Missing weekdays/dates, duplicates, missing class times, and same-day overlaps are flagged before activation. Active edits reject conflicting periods.
- Confirmed records feed workload calculations and conflict-aware study windows. Workload is a transparent deterministic context calculation; it is not a trained fatigue model.
- Workload includes today’s class hours/count, scheduled free time, exam/deadline counts and proximity, event-load summaries, and visible score contributors. Commute is subtracted from free time when supplied.

### What-if and overall retention scenario

- The subject simulator estimates a next quiz score when that subject meets the 10-attempt threshold and permits explicit forecast recording.
- The overall scenario index currently combines four available 0–100 components: mean eligible subject-score forecasts, inverse fatigue category, inverse timetable workload, and remaining waking-time capacity after classes and the scenario commute.
- Scenario commute duration and study settings can be changed without changing the saved commute record.
- **Important:** the overall value is an experimental, equal-weight scenario index. It is not a trained delayed-retention model and does not establish causal effects. The PRD defines measured retention as a delayed quiz score for the same topic after a recorded interval. The current app does not have a complete delayed-quiz collection/training/evaluation workflow.

### UI polish completed in this pass

- Updated global font loading to DM Sans for interface text and DM Serif Display for headings, with existing fonts as fallbacks.
- Refined the existing dark olive background, cards, borders, shadows, controls, buttons, tables, notices, focus indicators, and reduced-motion handling.
- Replaced invisible-looking select styling with a visible custom chevron and a filled field treatment.
- Tightened nav spacing and added a compact horizontally scrollable nav on smaller screens.
- These changes affect shared components across all routes, including landing/auth, dashboard, study log, study tools, quiz, analytics, simulator, and timetable. A React production build is the basic compilation check; visual review across actual browsers and viewport sizes remains part of the remaining work below.

## 3. Integrations that are still absent

### Priority A — Google Maps Routes API and Android commute tracking

Current `/api/commute` accepts expected and actual durations supplied by the client and stores the difference. It does not call Google Maps and there is no Android geofence companion. Profile fields for locations/opt-in and commute records exist, but this is not automatic commute tracking.

Remaining implementation:

1. Confirm current Google Maps Routes API endpoint, required fields, key restrictions, billing, quotas, retention terms, and project configuration before coding against the provider.
2. Add a server-side route-duration provider. Keep the Maps key on the server; accept configured origin/destination and departure context; request the expected route duration; store provider/source timestamp and the route metadata needed to explain the result.
3. Add user-visible home/college setup and opt-in controls, validation, pause/disable, correction, deletion, and status/history UI.
4. Build the Android companion required for background geofence transitions. A browser/Flask app cannot reliably detect background transitions. The Android component must request only justified permissions, detect the configured home/college trips, attach timestamps and confidence, handle offline/retry/duplicate transitions, and avoid sending a continuous raw GPS trace.
5. Add authenticated backend endpoints for derived trip events, idempotency keys, direction, departure/arrival times, confidence, and explicit user correction/deletion.
6. ~~Decide whether scenario commute means one-way or total daily commute.~~ Decided: records and the scenario input are one-way trips; a class day counts `commute_trips_per_day` trips (default 2, overridable per scenario request). Applied in the dashboard workload, the retention index and study-window commute blocks.
7. Use the expected-vs-actual deviation in the score-model snapshot only when the record is fresh and valid. Use expected/actual duration for available-time calculations according to the documented one-way/round-trip rule.
8. Add quota/error handling and user-facing states for no route, provider errors, denied location permissions, stale routes, offline trips, and route changes.

Acceptance: with Maps configured, an opted-in Android trip creates one deduplicated derived commute record; expected time comes from Routes API; actual time comes from geofence timestamps; users can pause/correct/delete; scenario changes do not mutate history; no continuous route history is stored; billing/quota protections work.

### Priority A — Google Health API and wearable data

> Update: the sync lifecycle around the provider is now built (`backend/health_provider.py`, `backend/routes_health.py`, `frontend-react/src/components/HealthConnectionPanel.jsx`). Steps 1–3 and the Google-specific parts of 4–7 below remain: add a `google` branch to `fetch_daily_records` once the PoC confirms scopes and fields.

Current schema has a `health_records` table and the fatigue estimator reads the latest row. There is no OAuth flow, health sync, source status, sync timestamp, disconnect flow, or real wearable-to-database ingestion.

Remaining implementation:

1. Do a technical proof of concept against the current Google Health API documentation and real account eligibility before selecting exact scopes/data types. The PRD explicitly warns that available sources and fields vary.
2. Implement server-side OAuth authorization/callback and token storage. Explain requested data before consent, request minimum scopes, keep secrets/refresh tokens off the browser, and support expiry, revocation, and disconnect.
3. Build a source compatibility matrix (device/app and supported sleep/activity records). Do not promise heart rate, sleep stages, or other fields unless they are actually returned and authorized.
4. Sync supported sleep duration/timing, steps/activity duration/intensity, and optional heart-rate/sleep-stage summaries where justified. Store source, source timestamp, sync timestamp, quality/coverage, and provider record ID for deduplication.
5. Implement incremental sync where supported, idempotent upserts, missing-data handling (missing is not zero), pagination/rate limits, retry/backoff, token refresh, and import deletion on disconnect when required.
6. Add frontend connection state, last successful sync, available-feature coverage, permission explanation, connect/disconnect, manual sync, and clear degraded/empty/error states. Keep manual sleep duration optional and never expose manual heart-rate/activity entry.
7. Map verified provider fields to the existing fatigue feature schema with units/time-window documentation. Do not fabricate unavailable sensor features or misrepresent imputed values as measured.

Acceptance: a consenting test account shows connection and last-sync state; real provider records are deduplicated, attributable, and mapped with units; revocation/expiry/missing data behave safely; disconnect removes local imported records as required; core study features still work when unconnected.

## 4. Remaining model, retention, and integration work

### Retraining and personalization policy

- **Score model today:** recomputes the subject model when a forecast is requested, using all eligible linked quiz attempts once at least 10 are present. The API does not schedule a background training job after each log. The training set grows when new linked outcomes are stored; the next forecast refits with them.
- **Fatigue model today:** the pretrained shared artifact is inference-only from the app’s point of view. It is not personalized or retrained from sleep/activity records. Sleep/activity without a compatible fatigue target cannot supervise fatigue learning.
- Add explicit model lifecycle records: model/version, training cutoff, feature schema, data count, training status, metrics, and activation timestamp. Define per-model thresholds and trigger rules instead of implying one “10 tries” rule applies to every model.
- For score personalization, evaluate whether the fixed 10-attempt threshold is adequate; compare shared baseline, last/topic mean, per-student regularized model, and residual correction on chronological held-out records. Keep predictions and point-in-time snapshots to prevent leakage.
- For fatigue personalization, collect a privacy-reviewed, compatible student fatigue label/feedback alongside prior sensor windows; validate participant-level generalization; require enough varied labeled examples; fit an individual calibration/adaptation only when evaluation supports it. Add minimum data, trigger, rollback, and model-version policies. Never retrain on unlabeled health data as if it were a fatigue label.
- Add retraining status and reason to the UI/API so a student can distinguish “using shared pretrained model,” “personal calibration active,” “not enough labeled data,” and “training failed.”

### Make the overall retention experience use context rigorously

> Update: items 2–3 are built in `backend/context_builder.py`. Quiz submission, delayed quizzes, the what-if forecast and the retention scenario now share one point-in-time snapshot (immediate same-subject history only, records filtered to the snapshot time, health records older than 3 days and commute trips older than 14 days treated as missing, study hour in the profile timezone) with a `context_meta` audit entry; see `backend/tests/test_context_builder.py`. Item 7's configurable weights, per-component contributions and missing-component reasons are in `/api/retention-scenario` (`weights` request field) and the simulator; the pilot evaluation remains. The workload/commute double-count in item 4 is now documented in the index `method`, not calibrated.

The current index consumes some of the desired data indirectly. Timetable/academic events feed workload and availability; commute duration affects available time and commute deviation can enter score snapshots; health/sleep can affect fatigue readiness and optional score features; eligible score predictions provide the score context. This is not yet a validated all-feature retention model.

Remaining work:

1. Define the product meaning of “overall retention score” versus “scenario index” and keep actual measured retention separate. Do not relabel a next-quiz score or fatigue estimate as retained knowledge.
2. Create one canonical point-in-time context builder used by quiz submission, forecast, retention scenario, and scheduled recommendations. Include confirmed study duration/time, subject/topic, immediate and delayed quiz history, sleep/activity freshness/coverage, fatigue estimate and uncertainty, confirmed class/exam/deadline features, commute duration/deviation and confidence, and timetable term validity. Record source timestamps and missingness.
3. Ensure every feature is available before the prediction timestamp. Add leakage checks and tests for time ordering, deleted/revoked integrations, stale wearable records, changed schedules, and missing features.
4. Keep what-if inputs isolated from persisted records. Recompute derived workload/availability for the scenario date and scenario commute; show which components changed and why. Avoid counting the same timetable/commute effect twice inside score forecasts and again in the composite without documenting/calibrating that choice.
5. Collect delayed quizzes for the same topic/session at explicitly configured intervals, distinguish immediate/delayed/missed assessments, and store initial score, delayed score, timestamps, interval, question metadata, and feature snapshot.
6. Train a separate delayed-retention target only after outcome volume supports it. Compare against last immediate score and delayed-history baselines; use chronological/student-level holdouts, report MAE/RMSE and calibration/uncertainty, and withhold a personalized estimate below its validated data threshold.
7. Evaluate the current equal-weight index with pilot users and domain review. Configure weights; show component contributions and data completeness. Do not claim that altering commute, sleep, or study time causes an outcome change.

### Data ingestion, API simulation, and end-to-end validation

The current app has live storage flows for core account, PDF/RAG, timetable/calendar, study, quiz, forecast, and manual commute records. Provider integrations and the full delayed-retention cycle are not available to simulate end to end yet.

Remaining validation work:

- Add a deterministic local provider adapter/mock mode for Maps and Health so integration request/response shapes, errors, token expiry, duplicate records, and data mappings can be exercised without paid API calls or a wearable account. Keep mock data visibly marked and out of real user records/models by default.
- Add an explicit demo/seed command with a disposable test database to generate linked study sessions, immediate quizzes, delayed quizzes, confirmed timetable events, and commute/health fixtures. Never mix these fixtures with production or real student data.
- Run API-level integration coverage for register/login/auth boundaries and per-user data isolation; PDF upload/index/retrieval/delete; timetable upload/review/activate/edit/replace/delete; study session → quiz → score → forecast match; commute/health ingest → canonical snapshot; index recompute; and migration from an older SQLite database.
- Verify retraining triggers with controlled records immediately below, at, and above each threshold. Check the active model version, training sample IDs/cutoff, persisted prediction snapshot, and residual update. Include failed-training rollback and a subsequent successful refit.
- Complete a clean end-to-end user journey on Windows PowerShell using the guide: new account, study PDF, summary, quiz, study log, score, forecast, timetable image/PDF, timetable correction, what-if commute variation, provider mock/live flow, refresh persistence, deletion, logout/login.
- Run model evaluation separately from UI/API checks. Use chronological splits and student-level/participant-level holdouts where specified by the PRD. Report baselines and leakage/data-quality checks before making accuracy claims.
- Add regression coverage for known issues: old SQLite schema migrations, ChromaDB embedding dimensions, PDF deletion, subject assignment, quiz-to-session linking, score forecast closure, timetable variant conflicts, and unavailable integration behavior.

## 5. PRD status summary

| PRD area | Current state | Remaining emphasis |
|---|---|---|
| 6.1 Authentication/profile | Implemented basic login/register/session; profile fields exist | Review security/password hashing and profile management before release |
| 6.2 Google Health | Provider-agnostic sync lifecycle (`/api/health/status|connect|sync|disconnect`, `backend/routes_health.py`) with idempotent upserts, source/provider-id/sync-time provenance, missing-as-NULL, delete-on-disconnect and a Settings panel, exercised with a demo provider (`COGNISYNC_HEALTH_MOCK=1`); Health Connect push endpoint (`/api/health/push`) that computes the 16 fatigue inputs server-side from raw phone records, contract in `backend/HEALTH_CONNECT.md` | Android app that reads Health Connect and calls the push endpoint; Google Health API provider (Fitbit/Pixel only): OAuth, token storage, field mapping; real-device validation |
| 6.3 Timetable/calendar | PDF/image extraction, draft review, edits, variants, confirmation | Validate against diverse documents; date/time-zone edge cases; performance and extraction quality |
| 6.4 Workload | Deterministic confirmed-event features and explanations | Tomorrow/future date views, configurable evidence-based weights, optional task/backlog input, pilot evaluation |
| 6.5 Android commute/Maps | Manual duration records only | Routes API server integration, Android geofences, opt-in controls, correction/delete, quota controls |
| 6.6 Study workspace | PDF/RAG/summaries/grounded quizzes | Production error/quality monitoring and additional source-reference validation |
| 6.7 Session capture | Student-confirmed study sessions | Full event-driven/sessionisation workflow and observed-vs-confirmed provenance |
| 6.8 Next-quiz score | Per-student/per-subject Ridge after 10 linked attempts; forecast closure | Baselines, chronological evaluation, uncertainty, broader feature ablation, lifecycle/versioning |
| 6.9 Delayed retention | Database delayed flag exists; no complete workflow/model | Schedule delayed quiz, collect target, train/evaluate separate model |
| 6.10 Fatigue/readiness | Pretrained artifact inference; optional manual sleep-duration mapping | Health integration, data compatibility, pilot validation, responsible user-level calibration policy |
| 6.11 Study-time recommendations | Conflict-free windows over a 1–7 day horizon (`/api/dashboard-meta?window_days=`), commute blocks around class days, per-window reason; scenario uses its own date | Effectiveness ranking (needs outcome data), dashboard UI for the multi-day view |
| 6.12 Dashboard/history | Core records and context cards | Connected-source freshness, predicted interval/uncertainty, fuller future workload/history |
| 6.13 What-if/explainability | Score simulator, canonical point-in-time snapshots, four-component index with configurable weights, contributions and missing reasons | Explainability validity, pilot evaluation of the index |
| 6.14 Meaning checker | Not implemented | Licensed NLI model, evidence/reason UI, human-labelled evaluation |

## 6. Recommended delivery order

1. Finish UI visual QA and accessibility checks on every route at desktop, tablet, and phone widths; fix any overflow, contrast, keyboard, or loading/error-state issues.
2. Build the test/demo database and provider adapters so data flows and retraining rules can be exercised deterministically.
3. Complete Maps technical setup and the Android commute event contract; then build the backend Routes API provider and Android companion.
4. Prove Google Health account/API/source eligibility, then implement the consented server-side OAuth and sync lifecycle.
5. Implement the shared point-in-time context snapshot and versioned score-model lifecycle; specify realistic trigger thresholds separately for score, fatigue adaptation, and delayed-retention models.
6. Add delayed-quiz collection and evaluation. Only then train and present a validated retention predictor; until then retain the explicit scenario-index label.
7. Run the full PowerShell end-to-end verification and PRD evaluation, document results, and address failures before release.

## 7. Local commands

From the repository root in PowerShell:

```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe backend\app.py
```

In a second PowerShell window:

```powershell
cd frontend-react
npm.cmd install
npm.cmd start
```

For a frontend production compilation check:

```powershell
npm.cmd run build
```

Set `GEMINI_API_KEY` and `COGNISYNC_SECRET_KEY` in the repository-root `.env`. Maps and Health credentials must be added only when their integrations are implemented; do not put server credentials in frontend environment variables.
