# CogniSync

CogniSync is a personalized study workspace that connects a student's study activity, course materials, academic schedule, pending tasks, commute context, and quiz outcomes. It combines a React frontend with a Flask API, SQLite storage, Gemini-powered study tools, ChromaDB retrieval, and per-student ML models.

## What it does

- **Account, profile & data control:** Session-based auth with Werkzeug password hashing, academic profile settings (timezone, institution, semester), full JSON data export, and permanent account deletion.
- **Course PDFs & OCR workspace:** Accepts text-based and scanned course PDFs (with lazy OCR fallback for image-only pages), classifies subjects via Gemini with student confirmation, indexes chunks in ChromaDB, and generates grounded topic summaries and multiple-choice quizzes with per-question tracking and content-issue reporting.
- **Textbook meaning-preservation checker:** Verifies simplified summaries against retrieved textbook passages claim-by-claim (combining optional local NLI with deterministic number/unit, negation, condition, and technical-term checks), surfaces an advisory disclaimer and page-cited evidence, and can revise flagged claims and re-check them.
- **Study session capture:** Tracks active in-app study time (visibility + 2-minute idle pause) to propose candidate sessions for one-click Confirm or Dismiss, alongside manual session logging with optional sleep duration.
- **Timetable, calendar & pending tasks:** Imports weekly timetables and dated academic calendars from PDFs or images via Gemini Vision, supports a full 7-day (Mon–Sun) grid, manual events, active conflict checks, and student-supplied pending tasks with estimated effort hours that feed transparently into daily Academic Workload.
- **Model-ranked study windows:** Generates conflict-free study windows across Today, Tomorrow, or the Next 7 days (respecting class and commute blocks), ranking windows by predicted subject score once a subject has at least 10 linked attempts and falling back transparently to chronological availability below that threshold.
- **Commute planner & routing:** Interactive Leaflet OpenStreetMap pinboard using zero-key Photon/Nominatim geocoding and OSRM route ETAs (with optional server-side TomTom live-traffic support via `TOMTOM_API_KEY`), opt-in/pause privacy toggles, manual log/edit/delete, and an authenticated idempotent webhook (`/api/commute/event`) for Android geofence automation without storing raw GPS traces.
- **Personalized score & delayed-retention models:** Fits per-student, per-subject models using canonical point-in-time snapshots (`context_builder.py`) with chronological expanding-window selection (Ridge / RandomForest / XGBoost), chronological baselines, 80% conformal prediction intervals, residual calibration, and SHAP/linear feature attributions (with explicit non-causal notes). Includes a full delayed-retention quiz workflow (1/3/7/14-day checks) and a separate delayed-retention predictor once at least 6 linked delayed attempts are recorded.
- **Fatigue & optional wearable sync:** Runs a 16-feature pretrained random forest to estimate dataset tiredness readiness (falling back to manual sleep duration when wearables are unconnected) and includes a provider-agnostic health sync lifecycle (`COGNISYNC_HEALTH_MOCK=1` demo mode) plus a Health Connect push endpoint (`/api/health/push`).

CogniSync uses real user records for personalization and withholds personalized estimates when below each model's data threshold. The four-component overall retention scenario index remains explicitly labeled as an experimental scenario index rather than a causal proof or measured delayed-retention score.

For the full implementation inventory, PRD status table, and remaining native Android / pilot items, see [HANDOFF.md](HANDOFF.md).

## Requirements

- Python 3.10 or newer
- Node.js 18 or newer and npm
- A Gemini API key (`GEMINI_API_KEY`) for PDF subject classification, embeddings, summaries, quizzes, and timetable extraction

## Quick setup

Run these commands from the repository root.

### 1. Create and configure the Python environment

Linux / macOS (bash):

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env
```

Windows PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
```

Set `GEMINI_API_KEY` and a long random `COGNISYNC_SECRET_KEY` in `.env` (excluded from Git). Optional variables in `.env.example` include `TOMTOM_API_KEY` (live-traffic commute routing), `COGNISYNC_HEALTH_MOCK=1` (local wearable sync demo), `COGNISYNC_DB_PATH` (custom SQLite path), and `MEANING_NLI_MODEL` (local NLI model override).

### 2. Train the pretrained fatigue model artifact (required on fresh clones)

`fatigue_model/models/random_forest_model.joblib` is gitignored, so generate it once after cloning:

```bash
python fatigue_model/src/train_random_forest.py
```

### 3. Start the backend

```bash
python backend/app.py
```

Flask starts at `http://localhost:5000`. The SQLite database is initialized and migrated automatically on startup.

### 4. Start the frontend

In a second terminal:

```bash
cd frontend-react
npm install
npm start
```

The React app opens at `http://localhost:3000` and proxies API requests to Flask at `http://localhost:5000`.

## Demo data, tests, and evaluation

### Seed a synthetic demo database

`backend/seed_demo.py` creates a disposable database (`backend/demo_cognisync.db` by default — it never mutates `backend/cognisync.db` unless explicitly passed) populated with a `demo_student` / `DemoPass123!` account, linked study sessions, immediate and delayed quizzes, forecasts, schedules, pending tasks, commute pins/records, and health records:

```bash
python backend/seed_demo.py
# To run the app against the synthetic demo DB:
COGNISYNC_DB_PATH=backend/demo_cognisync.db python backend/app.py
```

### Run automated tests

```bash
pytest backend/tests
python score_model/tests/test_intervals.py
```

### Run the meaning-checker evaluation benchmark

Evaluates `backend/meaning_checker.py` across the 56-claim, 7-category textbook benchmark and regenerates `meaning_eval/evaluation_results.json` and `meaning_eval/evaluation_report.md`:

```bash
python meaning_eval/evaluate_meaning_checker.py
```

### Frontend production build check

```bash
cd frontend-react
CI=true npm run build
```

## Project structure

- `backend/app.py` — Flask API, auth, study/quiz/timetable endpoints, and blueprint registration.
- `backend/db.py` — SQLite schema, in-place migrations, and Werkzeug password hashing.
- `backend/context_builder.py` — Canonical point-in-time feature snapshot builder.
- `backend/models.py` & `backend/ml_registry.py` — Score, delayed-retention, fatigue, workload, study-window ranking, and model registry.
- `backend/rag_engine.py` — PDF text + OCR extraction, Gemini embeddings/summaries/quizzes, and ChromaDB retrieval.
- `backend/meaning_checker.py` & `backend/routes_meaning.py` — Claim-level textbook meaning checker and revision endpoint.
- `backend/routing_provider.py` & `backend/routes_commute.py` — Photon/Nominatim/OSRM/TomTom commute service and geofence webhook.
- `backend/health_provider.py`, `backend/health_features.py`, `backend/routes_health.py` — Wearable sync lifecycle and Health Connect push ingestion (`backend/HEALTH_CONNECT.md`).
- `backend/routes_profile.py`, `backend/routes_activity.py`, `backend/routes_retention.py`, `backend/routes_tasks.py` — Profile/export/delete, passive activity capture/reports, delayed quizzes, and pending tasks.
- `backend/seed_demo.py` & `backend/tests/` — Synthetic demo seeder and pytest suite.
- `meaning_eval/` — 56-claim labelled evaluation set, script, metrics JSON, and report.
- `frontend-react/` — React 18 SPA.
- `CogniSync_PRD_v1.2.md` & `HANDOFF.md` — Product requirements and handoff status.
