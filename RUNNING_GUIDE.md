# CogniSync: setup and end-to-end verification

This guide covers the current Flask API, React interface, Gemini study tools, persistent ChromaDB index, and the personal models. Run commands from the repository root in PowerShell unless a step says otherwise.

## 1. Configure Gemini (required for PDF classification, summaries, and quizzes)

1. Create a Gemini API key in Google AI Studio.
2. Copy `.env.example` to `.env` in the repository root.
3. Open `.env` and set `GEMINI_API_KEY` to your key. Keep the key private and do not commit `.env`.
4. The app requests `gemini-2.5-flash` for classification, summaries, and quizzes. It falls back to `gemini-3.5-flash-lite` if the configured model is unavailable. PDF vectors use `gemini-embedding-001` with 3072 dimensions; Chroma collection names are versioned by model and dimension.

PowerShell alternative for the current terminal only:

```powershell
$env:GEMINI_API_KEY = "your-key"
$env:COGNISYNC_SECRET_KEY = "a-long-random-local-secret"
```

## 2. Install and start the backend

In a PowerShell window at the repository root:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe backend\app.py
```

Keep this window open. Flask initializes and upgrades `backend/cognisync.db` on startup. The migration adds missing columns, including `users.home_location` and `users.college_location`, without dropping existing rows. The API listens at `http://localhost:5000`.

## 3. Start the frontend

Open a second PowerShell window at the repository root:

```powershell
cd frontend-react
npm.cmd install
npm.cmd start
```

Open `http://localhost:3000` after the development server reports it is ready. The frontend development proxy forwards API calls to Flask and keeps the login session cookie.

## 4. Check registration, login, and database migration

1. In a fresh browser session, select **Register** and create an account using a unique Student ID and matching passwords.
2. Expected: registration succeeds and opens Dashboard. The old `no column named home_location` SQLite error should no longer occur after the backend restart/migration.
3. Select **Logout**, then sign in with the new account. Refresh once.
4. Expected: login remains active after refresh. A wrong password shows an invalid-credentials message.
5. Open Developer Tools → **Network**. While signed in, `GET /api/me` should return 200 with `authenticated: true`. After logout it should return 200 with `authenticated: false`; protected endpoints should return 401 when called signed out.

If registration still reports an old schema error, stop Flask and start it again from this checkout so `init_db()` can run the migration. Do not delete the database to fix a schema mismatch.

## 5. Check subject classification and PDF storage

Use a text-based course PDF with a clear subject. Scanned image-only PDFs are not supported because no OCR pipeline is installed.

1. On Dashboard, drag one or more course PDFs into **Study Workspace**, or select **Add PDF**.
2. Expected: a live status shows extraction, Gemini subject classification, chunk embedding, and index storage. The HTTP request returns quickly while an authenticated background job continues processing. If a job fails, its error appears beside the progress indicator.
3. As soon as Gemini identifies the subject, the dashboard creates/refreshes that expandable subject folder while chunk embedding continues. Each PDF is stored under `backend/uploads/<user-id>/<subject-slug>/`; its page-aware text chunks, Gemini embeddings, subject and source metadata are persisted in `backend/vector_store/` through ChromaDB.
4. Upload a second subject's PDF. Expected: it appears under a separate folder in Dashboard, Study tools and What-if planner.
5. Upload an unreadable/scanned PDF. Expected: the job reports a clear extraction error rather than creating a generic document.
6. If the API returns a missing-key error, check `.env` and restart Flask; the React process does not need the Gemini key.

## 6. Check study log, manual sleep, quiz linking, and score history

1. Open **Study log**. Enter the subject and study duration. You can type any subject; classified PDF subjects appear as suggestions. Choose a topic later in Study tools when creating a summary or quiz. Without a wearable connection, optional manual sleep duration is the only fatigue-model input; it maps to the model's sleep_duration_min feature.
2. Select **Confirm & Save Study Session**. Expected: it appears in Recent Confirmed Sessions and is persisted after a refresh.
3. Select **Test this subject with a quiz** from that study log. Its subject and topic are carried into Study tools; generate and complete the quiz from the matching uploaded PDF.
4. Submit the quiz. Expected: success message confirms the quiz score and linked study session were saved together.
5. Refresh Study log and verify the session is listed. Open Quiz progress and verify the score appears. In the database, the corresponding `quiz_attempts.linked_study_id` should match `study_sessions.id`, and `quiz_attempts.subject` should match the PDF subject.
6. A quiz started from Study tools without an explicit session link is attached to the latest confirmed study session for the same subject. If you start from Study log with an unsaved form, score submission creates the confirmed session and linked score in one transaction. If score saving fails, neither row should be committed.

## 7. Check Gemini summaries, saved library, and grounded quizzes

1. Open **Study tools** and choose one subject. Select one or more PDFs in that subject only.
2. Enter a topic that appears in the selected PDF and choose **Generate summary**.
3. Expected: CogniSync embeds retrieved text chunks, searches the persistent ChromaDB index by semantic similarity, sends the selected passages plus topic focus to Gemini, and displays the generated summary.
4. Edit the proposed summary title and choose **Save to summary library**. Expected: it appears under **Saved summaries** for that subject. Refresh to confirm it persists; delete it and confirm it disappears.
5. Generate a quiz from the same topic. Expected: Gemini returns multiple-choice questions grounded in retrieved passages, with an expandable source passage shown for each question.
6. Try an unrelated topic. Expected: the system reports no relevant source text or generates only questions supported by the selected sources; it should not fall back to general model knowledge.

## 8. Import and maintain a timetable or academic calendar

Gemini Vision extraction needs `GEMINI_API_KEY` in `.env`. The uploader accepts PDF, PNG, JPG/JPEG, and WEBP. For PDFs, CogniSync extracts selectable text and renders up to 12 pages as images so scanned pages, grid geometry, merged time periods, and legends can be read together. Extracted content is reviewed before use.

1. Open **Timetable** in the app.
2. Choose **Weekly timetable** or **Academic calendar**, choose a PDF or image, and optionally enter the term's effective dates. Select **Upload & extract drafts** and wait for extraction.
3. For a weekly timetable with sections/classrooms, choose the right **Section / classroom variant**. Review the weekly grid and editable rows. Breaks, lunch, empty cells, and signatures should be omitted.
4. Correct course/subject, weekday/date, and times; save each changed row. Add missing rows with **Add or correct a period** and delete false detections. Check confidence and extraction notes.
5. Select **Confirm selected variant** or **Replace active variant** only after review. Missing class times, duplicate rows, and same-day overlaps are rejected with row details. Drafts do not affect recommendations.
6. Use **Saved schedule sources** to update effective dates. To reflect a changed period, edit and save it; add or delete rows as needed. Confirm a replacement source/variant to switch sections. **Remove source** deletes its stored events and uploaded file.
7. For a dated academic event, use Academic calendar and verify its date/type. All-day events may have no times. Confirmed exams and deadlines feed workload counts.
8. Back on Dashboard, check **Academic Workload**, **Classes**, and scheduled free time. Free time subtracts the latest saved commute when available; otherwise it is labelled before commute. In **What-if planner**, vary scenario commute duration and verify the remaining waking-time estimate and overall retention scenario index recalculate.

Timetable workload describes scheduled demand, not a trained fatigue/energy estimate. Timetable and commute affect the overall scenario index through workload and available time. The fatigue component continues to come from the wearable-trained model and its recorded feature coverage. The overall index is an experimental context composite, not measured delayed retention.

If extraction is poor, upload a clearer image/PDF and correct rows in the editor. Files must be 25 MB or smaller; extraction processes up to 12 PDF pages per upload.

## 9. Check What-if planner and the model inputs

1. Open **What-if planner**, choose a classified subject, and vary study hour, duration, and subject difficulty.
2. Before 10 linked quiz attempts exist for that student and subject, expected result is **Not trained** with the remaining sample count. It must not show a fabricated score.
3. Once 10 eligible, linked quiz attempts exist for that subject, the backend fits a per-student, per-subject Ridge regression model and displays the scenario estimate and time-of-day curve.
4. Scenario features are study duration, hour, quiz difficulty, optional sleep hours, fatigue-derived readiness when available, recorded academic workload, recorded commute deviation, previous average score for that subject, and prior perceived quiz difficulty when available. The pre-quiz Easy/Medium/Hard choice maps to 1/3/5. Optional missing score-model inputs are median-imputed from that student's eligible training rows. The model target is the observed quiz score; it predicts a next-quiz score, not retention.
5. The backend refits the model on each prediction request using all eligible linked attempts for the selected subject. It does not wait for a background schedule or silently use another subject's scores.
6. Fatigue is estimated by the existing pretrained random forest artifact at fatigue_model/models/random_forest_model.joblib. It uses 16 wearable-derived features and predicts tired_yesterday_code across five categories (Not at all through Very much). Wearable sync is not connected. Optional manually entered sleep duration maps to sleep_duration_min only; no manual heart-rate or activity entry is offered. The model pipeline imputes missing feature values with training medians, and the UI reports feature coverage and class confidence. The fatigue model is pretrained and does not retrain from a student's logs.
7. After revealing quiz answers, the student can optionally rate perceived quiz difficulty from 1 to 5. The value is saved on that quiz attempt; future snapshots for the same subject use the average of earlier ratings. The pre-quiz Easy/Medium/Hard setting remains the quiz difficulty feature. The score model needs at least 10 eligible linked quiz attempts for the selected subject and refits on each prediction request.
8. Dashboard study windows are conflict-free slots based on saved academic events; the fatigue estimate does not predict sleep times or change window ranking. Academic workload comes from saved class/exam/deadline events. Commute contribution comes from actual saved commute records. Without those records, the UI says they are unavailable and does not create sensor or route measurements.
9. In the same simulator, review **Overall retention scenario index**. It appears only when the four inputs are available: a trained score model for at least one subject, a fatigue estimate, saved timetable context, and a commute duration. Change the planned hour, study duration, or scenario commute duration and observe the index and remaining waking-time estimate update. The commute override affects only the scenario; it does not change saved commute records. The index is an equal-weight, experimental context composite, not a delayed-quiz retention prediction. Actual retention must be measured with delayed quizzes as described in PRD Section 6.9.

### Record and close the score-prediction feedback loop

1. In **What-if planner**, select a subject and set the planned hour, duration, and quiz difficulty. After the per-subject model is available, select **Record this forecast for my next quiz**. CogniSync saves the shown prediction and its input scenario.
2. Choose **Build a quiz to compare** or open **Study tools** for the same subject. If there are pending forecasts, choose the forecast to compare before generating the quiz.
3. Complete and submit the quiz. The backend saves the actual score and links it to the selected forecast in the same database transaction. The result message reports the prediction, actual score, and signed/absolute point error.
4. Return to **What-if planner** for that subject. The forecast history shows pending and resolved predictions, mean absolute error (MAE), and mean signed error (predicted minus actual).
5. Each later score-model fit includes the newly recorded linked quiz outcome. Once at least five forecasts have been matched, later predictions also apply the mean historical residual as a subject-specific bias correction. The simulator reports whether calibration is active and how many matched outcomes it used.

## 10. Confirm the endpoint behavior

Use the browser Network panel while completing the flows above. The relevant calls are:

- Authentication: `POST /register`, `POST /login`, `GET /api/me`, `GET /logout`
- Study and context: `POST /api/study-sessions`, `GET /api/study-sessions`, `GET /api/dashboard-meta`
- PDF and Gemini RAG: `POST /api/upload-syllabus`, `GET /api/upload-jobs/<job-id>`, `GET /api/syllabuses`, `POST /api/summarize-material`, `POST /api/generate-quiz`
- Summary library: `GET/POST /api/summaries`, `DELETE /api/summaries/<id>`
- Quiz record: `POST /api/submit-quiz-score`
- Subject model and explicit forecast save: `POST /api/predict-instant`
- Forecast history and evaluation: `GET /api/score-predictions?subject=<subject>`
- Timetable/calendar: `POST /api/upload-schedule`, `GET /api/academic-schedules`, `POST /api/academic-schedules/<id>/confirm`, `PUT/DELETE /api/academic-events/<id>`, `POST /api/academic-schedules/<id>/events`
- Overall what-if index: `POST /api/retention-scenario`

## Current limitations

- Gemini classification, embedding, summary generation, and question generation require a valid API key and internet access. PDF extraction supports text PDFs; image-only OCR is not implemented. ChromaDB stores vectors and chunk metadata locally so later retrieval does not have to re-extract the PDF.
- The subject score model is a per-student, per-subject Ridge regression with a 10 linked-attempt minimum; it refits for every forecast. The fatigue estimator is a separate pretrained wearable-feature random forest and does not learn from study logs. Both outputs are experimental.
- The overall retention scenario index combines the available model/context components transparently. It is not a trained retention model. The PRD defines retention as a delayed quiz score for the same topic; the app does not yet have enough delayed-quiz outcomes for that prediction task.
- Wearable/Google Health authorization and ingestion are not connected. The fatigue estimate may therefore have low feature coverage, and the random forest artifact is excluded from Git by the repository ignore rules; provide the artifact locally to run that classifier.
- Timetable/calendar extraction uses Gemini Vision over uploaded PDF/image pages. Review each extraction because small text, low-resolution images, and complicated grids can be misread.
- Commute records are used only when entered and saved; automatic mobile geofence and Google Maps integration are not connected.
