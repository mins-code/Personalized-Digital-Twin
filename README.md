# CogniSync

CogniSync is a personalized study workspace that connects a student's study activity, course materials, and quiz results. It combines a React frontend with a Flask API, SQLite storage, Gemini-powered study tools, and per-student models.

## What it does

- Records confirmed study sessions, including study duration and optional manually entered sleep duration.
- Accepts course PDFs by file picker or drag and drop. Gemini suggests a subject; the student can confirm or edit the name before CogniSync stores the PDF in that subject folder.
- Extracts and chunks PDF text, creates Gemini embeddings, and stores searchable chunks in ChromaDB for retrieval-augmented summaries and quizzes.
- Generates topic-focused summaries and multiple-choice quizzes from retrieved passages in the selected PDFs. Saved summaries appear in the Dashboard library.
- Connects quiz results to study sessions and keeps score history organized by subject.
- Provides a What-if score simulator. It fits a Ridge regression model for each student and subject from linked quiz attempts, and displays an estimate after at least 10 eligible attempts.
- Adds an overall retention scenario index in the What-if simulator. It combines the average of eligible subject score forecasts, wearable fatigue readiness, saved timetable workload, and remaining time after the scenario commute. Commute duration and planned study time can be changed to compare scenarios. The index is experimental and is not a measured delayed-quiz retention score.
- Lets a student save a score forecast, compare it with a later quiz result, and review forecast errors. Matched errors feed a subject-specific bias correction after five outcomes; actual quiz scores are also included in later model fits.
- Runs the existing 16-feature wearable-trained random forest to estimate the dataset's five-level tiredness label. When wearable sync is unavailable, optional manual sleep duration maps only to sleep_duration_min; heart-rate and activity features cannot be entered manually. Missing inputs are median-imputed by the fitted model, and the UI reports measured feature coverage. Wearable/Google Health sync is not connected.
- Shows study activity and available academic schedule, workload, commute, and fatigue-model context on the Dashboard.
- Imports weekly timetables and dated academic calendars from PDFs or PNG/JPG/WEBP images. Gemini Vision reads selectable PDF text and rendered/scanned pages; extracted sections are reviewed before activation and can be edited in a table.
- Uses confirmed timetable periods and academic deadlines for daily workload, conflict-aware study windows, and the timetable component of the What-if retention scenario. This is scheduled demand and time availability, not a direct physiological-fatigue or energy prediction.

The app uses actual user records for personalization. When there is not enough data to fit a personal model, it reports that more records are needed instead of presenting a fabricated personalized estimate.

For the detailed implementation inventory, integration backlog, retraining status, and end-to-end verification plan, see [HANDOFF.md](HANDOFF.md).

## Requirements

- Python 3.10 or newer
- Node.js 18 or newer and npm
- A Gemini API key for PDF subject classification, embeddings, summaries, and quizzes

## Setup on Windows PowerShell

Run these commands from the repository root.

### 1. Create and configure the Python environment

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
```

Set `GEMINI_API_KEY` in `.env` to your Google AI Studio key. Keep `.env` private; it is excluded from Git. `COGNISYNC_SECRET_KEY` should also be set to a long random value for your local session signing key.

The `.env.example` file includes the default Gemini generation and embedding model settings. `GEMINI_EMBEDDING_DIMENSIONS` defaults to `3072`.

### 2. Start the backend

In the same PowerShell window, from the repository root:

```powershell
python backend\app.py
```

Flask starts at `http://localhost:5000`. The SQLite database is initialized and upgraded on startup.

### 3. Start the frontend

Open a second PowerShell window and run:

```powershell
cd frontend-react
npm.cmd install
npm.cmd start
```

The React app opens at `http://localhost:3000`. Its development server proxies API requests to Flask at `http://localhost:5000`. Keep both windows running while using the app.

## First use

1. Register an account and sign in.
2. On the Dashboard, upload or drag in a text-based course PDF. Confirm or edit Gemini's suggested subject name when prompted.
3. Open **Study tools** to select a subject and PDFs, then generate a summary or topic quiz. Save summaries to find them later in the Dashboard.
4. Record a study session in **Study log**. You can enter approximate sleep information manually if you do not use a wearable.
5. Open **Timetable** to upload a weekly timetable or academic calendar as a PDF or image. Review extracted rows, select the correct timetable variant (for example, section/classroom), correct fields, set the term dates, then confirm it. You can return to edit periods, add or delete events, change dates, or replace a schedule.
6. Review workload and free windows on the Dashboard. In **What-if planner**, adjust commute duration and planned study settings to see the overall retention scenario index and remaining waking-time estimate update.
7. Submit quiz results and review scores in the Dashboard and analytics pages. The subject-specific quiz score simulator becomes available after enough eligible quiz attempts have been recorded.

Timetable PDF pages are rendered for Gemini Vision, so scanned schedules and image uploads are supported. Review extracted rows and correct uncertain fields before confirmation. Timetable class load is not treated as wearable fatigue or a direct measure of energy.

## Project data

- `backend/cognisync.db` — user accounts and study, quiz, summary, and schedule records.
- `backend/uploads/` — uploaded PDFs, grouped into user and subject folders.
- `backend/vector_store/` — persistent ChromaDB collections for PDF chunks and embeddings.
- `backend/app.py` — Flask API and upload processing.
- `backend/rag_engine.py` — Gemini integration, PDF extraction, embeddings, ChromaDB indexing, retrieval, summaries, and quizzes.
- `backend/models.py` — wearable fatigue classifier and personalized quiz score model.
- `frontend-react/` — React application.
- `CogniSync_PRD_v1.2.md` — product requirements.

## Stopping the app

Press `Ctrl+C` in each terminal running Flask and React. Study records, uploaded PDFs, saved summaries, and the vector index are stored locally in the project data paths above.
