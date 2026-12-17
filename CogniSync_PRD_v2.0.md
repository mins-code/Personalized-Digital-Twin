# CogniSync (Personalized Digital Twin) — Technical Product Requirements Document

| Field | Value |
|---|---|
| **Document version** | 2.0 — *as-built* technical PRD |
| **Document date** | 17 December 2026 |
| **Repository** | `github.com/mins-code/Personalized-Digital-Twin` |
| **Code baseline** | Commit `b60affd` ("fix: UI for simulator page", 16 Dec 2026), default branch, shallow clone |
| **Product name in code** | **CogniSync** (the repository is named *Personalized-Digital-Twin*) |
| **Project type** | Student-focused learning-analytics prototype and research system |
| **Status** | Working prototype; local single-user-per-browser deployment; not production hardened |
| **Supersedes / relates to** | `CogniSync_PRD_v1.2.md` (planning PRD, 12 Nov 2026), `HANDOFF.md`, `README.md`, `RUNNING_GUIDE.md`, `score_model/docs/*` |

---

## 0. How to read and reuse this document

### 0.1 Purpose

This PRD describes CogniSync **as it is actually implemented in the repository**, then states what remains to be built. It was written by reading the source code, the database schema, the ML training scripts, the committed result artefacts and the existing planning documents, and by executing the test suite. It is deliberately detailed enough that a technical report, a thesis chapter or a research paper can be derived from it without re-reading the code.

### 0.2 Evidence and status conventions

Every capability carries a status tag and, where useful, a source reference.

| Tag | Meaning |
|---|---|
| `[IMPL]` | Implemented in this checkout and exercised by at least one automated test or deterministic code path |
| `[IMPL-UNVALIDATED]` | Implemented, but no empirical validation of its output quality exists in the repository |
| `[PARTIAL]` | Some of the capability exists; the gap is stated |
| `[MOCK]` | Works only with generated demonstration data |
| `[PLANNED]` | Designed in a document but no code exists |
| `[ABSENT]` | Neither code nor a complete design exists |

Source references use the form `backend/models.py` or `backend/models.py::predict_subject_score`. Numeric results quoted in §10 come from committed artefacts (`score_model/docs/benchmarks/*`, `fatigue_model/docs/*`), not from new experiments, unless explicitly stated as "verified in this review".

### 0.3 What was verified while writing this document

| Check | Result |
|---|---|
| Repository cloned and inspected | Yes — 23,064 lines across tracked `.py/.js/.jsx/.css` files (backend application code 9,682; backend tests 2,377; frontend 7,541 incl. 953 lines of CSS; ML scripts and tests 3,464) |
| Backend test suite run (`pytest backend/tests`) | **64 passed, 1 failed, 1 skipped** on a fresh clone (when `chromadb` is installed; environments without `chromadb` skip the 3 tests in `test_vector_store.py` via `pytest.importorskip("chromadb")`, collecting 63 tests) |
| Cause of the failure and skip | The pretrained fatigue model artefact (`fatigue_model/models/random_forest_model.joblib`) is git-ignored and therefore absent on a fresh clone. After running `python fatigue_model/src/train_random_forest.py`, the suite gives **66 passed, 0 failed, 0 skipped** |
| Fatigue model reproducibility | Retraining from the committed engineered dataset succeeded with the committed script |
| Frontend build and live Gemini/ChromaDB flows | **Not run** (requires API key and a browser); behaviour is described from code |

### 0.4 A note on terminology: "digital twin"

The repository name uses *Personalized Digital Twin*; the product and code use *CogniSync*. In this document **"digital twin" means a continuously updated, per-student computational representation** of academic, behavioural, physiological and logistical state used to forecast outcomes and to run counterfactual "what-if" scenarios. It is *not* a physics-based or real-time sensor-synchronised twin in the manufacturing sense (Grieves, 2014). §5 formalises the twin as a state vector and maps every component of that vector to code.

---

## 1. Executive summary

### 1.1 One-paragraph abstract

CogniSync is a personalised study workspace that links what a student studies (uploaded course PDFs, AI-generated summaries and quizzes), when and how long they study (confirmed study sessions), how they perform (quiz scores), and the surrounding context in which they study (sleep and activity from wearables, class/exam load from a timetable, commute time). From these records it builds a per-student, per-subject predictive model of the *next quiz score* and of *delayed topic retention*, attaches conformal prediction intervals and feature attributions, lets the student run counterfactual scenarios (different study hour, duration, difficulty, commute), and recommends conflict-free study windows. A Gemini-backed retrieval-augmented generation (RAG) pipeline provides grounded summaries and quizzes, and a separate rule-plus-NLI "meaning-preservation checker" flags factual drift in AI-simplified explanations. The system is explicit about what it does *not* know: models refuse to predict below data thresholds, composite indices are labelled experimental, and every prediction is stored so it can later be compared with the real outcome.

### 1.2 Capability inventory (as built)

| # | Capability | Status | Core technique |
|---|---|---|---|
| 1 | Account, session auth, profile, data export, account deletion | `[IMPL]` | Flask sessions, Werkzeug password hashing |
| 2 | PDF ingestion with Gemini subject classification and student confirmation | `[IMPL]` | PyMuPDF, background job, Gemini JSON-schema output |
| 3 | RAG: chunking, embeddings, vector search | `[IMPL]` | `gemini-embedding-001` (3072-d), ChromaDB cosine HNSW |
| 4 | Grounded summaries and 4-option MCQ generation with source page references | `[IMPL]` | Gemini constrained JSON, post-generation validation |
| 5 | In-app study-activity capture and session candidates awaiting confirmation | `[IMPL]` | Event stream, 20-minute gap sessionisation |
| 6 | Quiz result storage linked to a study session and per-question records | `[IMPL]` | Transactional write with point-in-time feature snapshot |
| 7 | Timetable / academic-calendar import from PDF or image with review workflow | `[IMPL-UNVALIDATED]` | Gemini Vision, draft/confirm lifecycle, conflict detection |
| 8 | Academic workload score and conflict-free 2-hour study windows | `[IMPL-UNVALIDATED]` | Deterministic rules (documented, not fitted) |
| 9 | Commute: geocoding, route ETA, trip webhook, manual records | `[PARTIAL]` | Photon/Nominatim + OSRM (zero-key), optional TomTom |
| 10 | Wearable ingestion: demo provider and Health Connect push endpoint | `[PARTIAL]` / `[MOCK]` | Server-side feature derivation from raw records |
| 11 | Canonical point-in-time context builder shared by training and serving | `[IMPL]` | Time-filtered SQL, staleness cut-offs, missingness audit |
| 12 | Per-student per-subject next-quiz score model | `[IMPL]` | Chronological model selection among Ridge / RF / XGBoost; split-conformal 80 % interval; SHAP |
| 13 | Forecast-vs-actual closure and bias calibration | `[IMPL]` | Residual feedback loop |
| 14 | Delayed-retention quizzes (scheduling, generation, submission) | `[IMPL]` | Interval scheduler, de-duplicated question generation |
| 15 | Per-student delayed-retention model | `[IMPL]` | Ridge, min. 6 delayed outcomes, interval curve |
| 16 | Wearable-trained fatigue/readiness classifier (shared) | `[IMPL]` — **weak evidence** | Random forest, 16 features, 5-level self-report target |
| 17 | Per-student fatigue personalisation | `[PARTIAL]` | Function exists, **not wired to any route** |
| 18 | What-if simulator and overall "retention scenario index" | `[IMPL-UNVALIDATED]` | Weighted 4-component composite (explicitly not a trained model) |
| 19 | Model registry and lifecycle status API | `[IMPL]` | `model_registry` table, status vocabulary |
| 20 | Meaning-preservation checker and AI revision | `[IMPL-UNVALIDATED]` | TF-IDF alignment + rule checks + optional DeBERTa NLI |
| 21 | Synthetic demo-data seeder | `[IMPL]` | Disposable SQLite database |
| 22 | Offline OULAD benchmark with leakage test suite | `[IMPL]` | Point-in-time features, student-disjoint chronological split |
| 23 | Google Health API integration | `[ABSENT]` | Provider stub returns HTTP 501 |
| 24 | Android companion app (geofence commute, Health Connect reader) | `[ABSENT]` | Only the server contracts exist |

### 1.3 The three most important honest findings

1. **The shipped fatigue model has little demonstrated predictive skill.** On a participant-disjoint held-out set (1,052 rows, 40 participants) the random forest reaches 35.1 % accuracy and 25.5 % balanced accuracy on a five-class target; always predicting the majority class would score ≈ 34.8 % accuracy and chance balanced accuracy is 20 %. The model is surfaced as "experimental", but the downstream *readiness* input to the score model and to the retention index inherits this weakness (§10.3).
2. **The next-quiz and delayed-retention models are validated only mechanically.** The OULAD benchmark validates the *pipeline and model family* (XGBoost MAE 9.886 vs last-score 12.979, 23.8 % better). No consented CogniSync student data exists in the repository, so per-student models have never been evaluated on real students. The only in-repo exercise uses synthetic demo data.
3. **Documentation lags code.** `README.md` and `HANDOFF.md` describe the meaning checker, delayed-retention model, personal fatigue calibration and OpenStreetMap-based commute routing as absent or planned; all of them exist in the code. This PRD reflects the code (§17).

---

## 2. Problem statement and research framing

### 2.1 Problem

Students (a) do not know which free windows in their week are suitable for effective study, (b) cannot easily estimate how they will perform on an upcoming quiz, and (c) cannot estimate how much of a studied topic they will still know after a delay. Existing study tools treat the *content* (notes, flashcards) and the *context* (sleep, workload, commute, timing) separately and rarely close the loop between a prediction and the later real outcome.

### 2.2 Research questions

| ID | Research question | Where the system supports it |
|---|---|---|
| RQ1 | Does adding study context (timing, duration, sleep/readiness, workload, commute) to prior-score history reduce next-quiz prediction error relative to history-only baselines? | `predict_subject_score` baselines vs candidates; OULAD benchmark with/without VLE engagement |
| RQ2 | Can a per-student, per-subject model with very small samples (n ≥ 10) beat naive baselines under strictly chronological evaluation? | Expanding-window evaluation in `models.py` |
| RQ3 | Can delayed topic retention be predicted from the immediate score, the delay interval and context? | `predict_delayed_retention` vs "immediate score" and "delayed mean" baselines |
| RQ4 | Does closing the loop (storing forecasts and comparing them with outcomes) enable useful per-student bias correction? | `score_predictions` table, calibration after 5 matched outcomes |
| RQ5 | Can rule-based plus NLI checks detect meaning drift (numbers, negation, dropped conditions, term drift) in AI-simplified textbook explanations? | `meaning_checker.py` (not yet evaluated against human labels) |
| RQ6 | Can sleep/activity wearables estimate self-reported fatigue well enough to act as a readiness feature? | Fatigue model; current evidence says "barely" (§10.3) |

### 2.3 Hypotheses (to be tested, not asserted)

- **H1.** A context-aware model has lower MAE than last-score and subject-mean baselines once n ≥ 15–40 linked attempts exist.
- **H2.** Bias correction from matched forecasts reduces mean signed error after ≥ 5 resolved forecasts.
- **H3.** The delay interval is the dominant predictor of delayed retention, with immediate score second.
- **H4.** Readiness from the current fatigue model adds no measurable predictive value to the score model (consistent with its weak standalone skill).

---

## 3. Goals, non-goals and success criteria

### 3.1 Product goals

| ID | Goal |
|---|---|
| G1 | Help a student see, in one place, study material, study history, quiz results and academic schedule context |
| G2 | Predict the next quiz score for a subject with an uncertainty range, and refuse to do so when data is insufficient |
| G3 | Predict delayed retention of a topic from the immediate result and the chosen delay |
| G4 | Let a student explore counterfactuals (study hour, duration, difficulty, commute) without altering stored records |
| G5 | Recommend conflict-free study windows around classes, exams, deadlines and commute |
| G6 | Generate summaries and quizzes grounded in the student's own PDFs with page-level provenance |
| G7 | Flag potential meaning drift in simplified explanations |
| G8 | Be transparent: every estimate shows its method, data coverage, model version and non-causal disclaimer |
| G9 | Give the student control: confirm sessions, review extracted timetables, export all data, delete the account and its vectors |

### 3.2 Explicit non-goals

- No stress or mood measurement, storage, modelling or logging (the schema, models and UI contain none; the PRD v1.2 states this as a hard exclusion).
- No clinical, diagnostic or mental-health claims; fatigue output is a non-clinical, experimental context signal.
- No causal claims ("changing commute improves retention") and no grade guarantees.
- No iOS / Apple HealthKit support; no mandatory wearable.
- No automatic calendar edits without confirmation.
- No transfer claim from OULAD to CogniSync users; OULAD is an offline benchmark only.
- No OCR for scanned *study* PDFs (scanned *timetables* are supported through Gemini Vision).

### 3.3 Success criteria

| Criterion | Target | Current evidence |
|---|---|---|
| Pipeline correctness | Automated tests green on clean checkout | 66 / 66 after fatigue artefact is trained; 64 passed, 1 failed, 1 skipped without it |
| Leakage control | Zero point-in-time ordering violations | OULAD suite: PASS (0 violations; spot recomputation diff 0.0; future-row invariance diff 0.0) |
| Score model usefulness (OULAD, offline) | ≥ 3 % MAE gain over last score | +23.8 % (XGBoost) — **gate passed** |
| Score model usefulness (CogniSync, real students) | MAE below baselines at chronological hold-out | **Not measurable yet** — no real data |
| Interval calibration | Empirical coverage ≈ 80 % | OULAD test: 77–78 % overall for the learned models (slight under-coverage; TMA assessments 71–73 %) |
| Honest uncertainty | No fabricated personalised output below thresholds | Enforced in code (`insufficient_data` status) |
| Fatigue model | Meaningfully beat the majority-class baseline at participant-level hold-out | **Not met** (≈ equal to baseline) |

---

## 4. Users and use cases

### 4.1 Primary persona

A higher-education student who attends scheduled classes, studies from PDFs/slides, takes recurring quizzes, and may commute daily. May or may not own a wearable. Uses a desktop browser (the development workflow targets Windows PowerShell).

### 4.2 Use cases

| ID | Use case | Primary modules |
|---|---|---|
| UC1 | Upload a course PDF, confirm its subject folder, and have it indexed | §8.2 |
| UC2 | Generate a topic summary or a quiz from selected PDFs and save the result | §8.2, §8.4 |
| UC3 | Log a study session (manually or by confirming an auto-detected candidate) | §8.3 |
| UC4 | Take a quiz, submit the score, optionally schedule a delayed re-test | §8.4, §8.12 |
| UC5 | Import a weekly timetable and a term calendar; review and correct extracted rows | §8.5 |
| UC6 | See today's workload, free windows and commute-adjusted availability | §8.6, §8.7 |
| UC7 | Ask "what score would I get if I study at 19:00 for 90 minutes?" | §8.11, §8.14 |
| UC8 | Record the forecast, take the quiz, and see forecast error | §8.4, §8.11 |
| UC9 | Take the delayed quiz and see retention change | §8.12 |
| UC10 | Check whether an AI-simplified explanation distorts the source text | §8.16 |
| UC11 | Connect a wearable source, sync, view data coverage, disconnect and delete imports | §8.9 |
| UC12 | Export all personal data or delete the account and all derived artefacts | §8.18 |

---

## 5. Conceptual model: the student digital twin

### 5.1 State vector

For student *u* at time *t* the twin maintains

```
S(u,t) = { A, B, P, L, M }
  A  academic history   : quiz attempts (immediate/delayed), per-question outcomes, forecasts, prior-score aggregates
  B  behaviour          : study sessions (subject, topic, start, duration, sleep_hours), in-app events, candidate sessions
  P  physiology (opt.)  : daily sleep/activity/heart-rate features (≤ 16), manual sleep duration, fatigue label if self-reported
  L  logistics          : timetable and calendar events, derived workload, commute records (expected, actual, deviation)
  M  models             : per-subject score model, delayed-retention model, shared fatigue model, bias calibration, registry
```

### 5.2 Twin operations

| Operation | Definition | Implementation |
|---|---|---|
| **Sense** | Ingest new records with provenance | Forms, PDFs, in-app events, Health Connect push, commute webhook |
| **Snapshot** | Build a point-in-time feature vector `x(u,t)` using only records with timestamp ≤ *t* | `context_builder.build_score_context` |
| **Predict** | `ŷ = f_{u,subject}(x)` with interval and attribution | `predict_subject_score`, `predict_delayed_retention` |
| **Simulate** | Override selected features of `x` (study hour, duration, difficulty, commute) without writing to the store | `/api/predict-instant`, `/api/retention-scenario` |
| **Recommend** | Enumerate feasible windows from `L` | `recommend_study_windows` |
| **Close the loop** | Store `ŷ`, later store `y`, compute error, update calibration | `score_predictions`, bias correction |
| **Govern** | Version, audit and expose model status | `model_registry`, `/api/model-status` |

### 5.3 Twin fidelity — what is and is not modelled

| Aspect | Modelled? | Note |
|---|---|---|
| Academic performance trajectory | Yes (per subject) | Sparse; n ≥ 10 required |
| Time-of-day effect | Yes (feature `study_hour`) | Learned per student; weak with small n |
| Sleep/fatigue | Weakly | Readiness derived from a weak shared model; manual sleep hours as a separate feature |
| Workload and commute | Yes, as deterministic context features | Weights are design defaults |
| Cognitive state, motivation, stress, mood | **No** (deliberately excluded) | — |
| Causal structure | **No** | All outputs are associational |

---

## 6. System architecture

### 6.1 Logical architecture

```mermaid
flowchart LR
  subgraph Client["Browser — React 18 SPA (CRA, port 3000)"]
    UI[Pages: Dashboard, Study log, Quiz setup/Quiz,<br/>Simulator, Analytics, Timetable, Commute, Settings]
    TRK[StudyActivityTracker<br/>global idle/active pings]
  end

  subgraph API["Flask API (port 5000) — session-cookie auth"]
    CORE[app.py<br/>auth, dashboard, schedule, quiz, forecast, RAG routes]
    BP1[routes_retention<br/>delayed quizzes, model-status]
    BP2[routes_activity<br/>events, candidate sessions, content reports]
    BP3[routes_commute]
    BP4[routes_health]
    BP5[routes_meaning]
    BP6[routes_profile<br/>profile, export, delete]
  end

  subgraph Domain["Domain / ML modules"]
    CTX[context_builder<br/>point-in-time snapshot]
    MOD[models.py<br/>score, delayed, fatigue,<br/>workload, windows]
    REG[ml_registry]
    SCH[schedule_engine<br/>Gemini Vision extraction]
    RAG[rag_engine<br/>chunk, embed, retrieve, generate]
    MC[meaning_checker]
    HF[health_features / health_provider]
    RP[routing_provider<br/>quota guard]
  end

  subgraph Store["Persistence"]
    SQL[(SQLite<br/>cognisync.db)]
    VEC[(ChromaDB<br/>vector_store/)]
    FS[(uploads/&lt;user&gt;/&lt;subject&gt;/)]
    ART[(fatigue_model/models<br/>*.joblib)]
  end

  subgraph Ext["External services"]
    GEM[Google Gemini API<br/>generate + embed + vision]
    OSM[Photon / Nominatim / OSRM]
    TT[TomTom optional]
    NLI[Hugging Face NLI weights<br/>optional, local]
  end

  UI -->|axios, cookies| CORE
  TRK --> BP2
  CORE --- BP1 & BP2 & BP3 & BP4 & BP5 & BP6
  CORE --> CTX --> MOD
  BP1 --> CTX
  BP1 --> REG
  CORE --> REG
  CORE --> RAG --> GEM
  CORE --> SCH --> GEM
  RAG --> VEC
  BP3 --> RP --> OSM
  RP -.-> TT
  BP4 --> HF
  BP5 --> MC -.-> NLI
  BP5 --> RAG
  MOD --> ART
  CORE & BP1 & BP2 & BP3 & BP4 & BP6 --> SQL
  CORE --> FS
```

### 6.2 Technology stack

| Layer | Technology | Version constraint / note |
|---|---|---|
| Language (backend) | Python | ≥ 3.10 (tested here on 3.12) |
| Web framework | Flask, Flask-CORS, Werkzeug | `Flask>=3.0.0`; CORS restricted to `localhost:3000` / `127.0.0.1:3000` with credentials |
| Relational store | SQLite via the standard-library `sqlite3` module | `SQLAlchemy>=2.0` is listed in `requirements.txt` but **is not imported anywhere** |
| Vector store | ChromaDB `PersistentClient` | `chromadb>=1.0.0`, cosine HNSW space |
| LLM / embeddings / vision | Google Gemini via `google-genai` | Primary `gemini-2.5-flash`; fallback `gemini-3.5-flash-lite`; embeddings `gemini-embedding-001` @ 3072-d |
| PDF parsing / rendering | PyMuPDF | Text extraction ≤ 50 pages (study PDFs), ≤ 12 pages rendered (timetables) |
| ML | scikit-learn ≥ 1.4, XGBoost ≥ 2.0, SHAP ≥ 0.44, NumPy, pandas, SciPy, joblib | XGBoost and SHAP are optional at runtime (graceful fallback) |
| Retrieval fallback | scikit-learn `TfidfVectorizer` + cosine similarity | Used when vectors/embeddings are unavailable |
| NLI (optional) | `cross-encoder/nli-deberta-v3-small` via `transformers` + torch/onnxruntime | Fallback model `MoritzLaurer/DeBERTa-v3-small-mnli-fever-docnli-ling-2c`; rule checks run without it |
| Routing | Photon + Nominatim (geocoding), OSRM (ETA), optional TomTom Search/Routing | Zero API keys by default |
| Frontend | React 18.2, React Router 6.14, axios 1.7, Chart.js 4.4 + react-chartjs-2 5.2, Leaflet 1.9 | Create React App 5, dev proxy to `:5000` |
| Tests | pytest ≥ 8 | 66 backend tests + 1 OULAD interval self-check |

### 6.3 Process and concurrency model

| Concern | Behaviour | Consequence |
|---|---|---|
| Server | `app.run(host='0.0.0.0', port=5000, debug=True)` — Flask development server | Not suitable for deployment as-is (§13.2) |
| PDF upload | HTTP request returns a `job_id`; a background `threading.Thread` runs extraction → classification → *waits on a `threading.Event` for the student's subject decision (timeout 1,800 s)* → store → embed → index | Job state is an in-memory dict (`upload_jobs`) guarded by a lock; **lost on restart; single-process only** |
| Vector store | One global ChromaDB collection per (embedding model, dimension), guarded by an `RLock` | Safe within one process; collection name embeds model and dimensions so a model change never mixes vector spaces |
| Fatigue model | Lazily loaded once with a lock; load error cached | A missing artefact degrades to `model_unavailable`, not a crash |
| Model training | **No background training workers.** Score/delayed models are *refit on every prediction request* from stored attempts; failures are recorded and the next request refits from scratch | Simple and stateless; cost grows with history and candidate count |
| Database | One short-lived `sqlite3` connection per request; `row_factory = sqlite3.Row` | Foreign keys are declared but `PRAGMA foreign_keys` is not enabled; user-scoping is enforced in SQL `WHERE user_id = ?` |
| Time | Stored timestamps are UTC strings `YYYY-MM-DD HH:MM:SS`; local hour is derived with `zoneinfo` from the profile timezone | Date-boundary edge cases exist where `date.today()` (server local) meets UTC `as_of` strings (§14) |

### 6.4 Configuration

| Variable | Default | Purpose |
|---|---|---|
| `GEMINI_API_KEY` | — (required for study tools) | Gemini authentication; read at call time; absence raises `GeminiConfigurationError` → HTTP 503-style messages |
| `GEMINI_MODEL` / `GEMINI_FALLBACK_MODEL` | `gemini-2.5-flash` / `gemini-3.5-flash-lite` | Generation models; fallback tried if the primary call raises |
| `GEMINI_EMBEDDING_MODEL` / `GEMINI_EMBEDDING_DIMENSIONS` | `gemini-embedding-001` / `3072` | Embeddings; dimension is validated on every batch |
| `COGNISYNC_SECRET_KEY` | insecure development literal | Flask session signing key |
| `COGNISYNC_DB_PATH` | `backend/cognisync.db` | Isolated demo/test databases |
| `COGNISYNC_VECTOR_DIR` | `backend/vector_store` | ChromaDB path |
| `TOMTOM_API_KEY` | unset | Enables live-traffic routing and TomTom geocoding |
| `ROUTING_RATE_LIMIT_PER_MIN` / `ROUTING_DAILY_CAP` | `30` / `500` | In-process quota guard for geocoding/routing calls |
| `ROUTING_TIMEOUT_SEC` / `ROUTING_USER_AGENT` | `8.0` / `CogniSync-Student-Twin/1.2 …` | Upstream timeout and polite User-Agent |
| `MEANING_NLI_MODEL` | `cross-encoder/nli-deberta-v3-small` | Local NLI model id |
| `COGNISYNC_HEALTH_MOCK` | unset | Enables the generated-data wearable provider |
| `REACT_APP_API_BASE_URL` | empty (use CRA proxy) | Frontend API base |

### 6.5 Repository map

| Path | Content |
|---|---|
| `backend/app.py` (1,806 lines) | App factory, auth, dashboard, schedules, study sessions, forecast & scenario, PDF/RAG routes, quiz submission, blueprint registration |
| `backend/db.py` | Schema, in-place column migrations, indexes, password hashing helpers |
| `backend/models.py` (1,050) | Score and delayed-retention models, fatigue inference, workload, study windows, attribution, conformal intervals |
| `backend/context_builder.py` | Canonical point-in-time feature snapshot |
| `backend/ml_registry.py` | Model-run logging and status queries |
| `backend/rag_engine.py` | PDF chunking, embeddings, ChromaDB, summaries, quizzes, subject classification |
| `backend/schedule_engine.py` | Gemini Vision timetable/calendar extraction and conflict checks |
| `backend/meaning_checker.py` (1,081) | Claim splitting, alignment, rule checks, NLI |
| `backend/routes_*.py` | Blueprints: retention (1,084), activity, commute, health, meaning, profile |
| `backend/routing_provider.py` | Geocoding and ETA providers with quota guard and secret redaction |
| `backend/health_provider.py`, `health_features.py`, `HEALTH_CONNECT.md` | Wearable provider registry, raw-record → 16-feature derivation, push contract |
| `backend/seed_demo.py` | Synthetic demo database generator |
| `backend/tests/` | 15 test modules, 66 tests |
| `fatigue_model/` | Dataset, feature engineering, LR and RF training scripts, committed metrics |
| `score_model/` | OULAD pipeline, leakage suite, benchmark, EDA, planning documents |
| `frontend-react/src/` | Pages, components, API client, auth context, CSS |

---

## 7. Data architecture

### 7.1 Entity-relationship overview

```mermaid
erDiagram
  users ||--o{ study_sessions : has
  users ||--o{ quiz_attempts : has
  users ||--o{ health_records : has
  users ||--o{ academic_schedules : imports
  users ||--o{ academic_events : owns
  users ||--o{ commute_records : has
  users ||--o{ syllabuses : uploads
  users ||--o{ saved_summaries : saves
  users ||--o{ study_events : emits
  users ||--o{ candidate_sessions : "auto-detected"
  users ||--o{ score_predictions : forecasts
  users ||--o{ delayed_quiz_schedules : schedules
  users ||--o{ model_registry : audits
  users ||--o{ content_reports : files
  academic_schedules ||--o{ academic_events : contains
  study_sessions ||--o{ quiz_attempts : "linked_study_id"
  quiz_attempts ||--o{ quiz_questions : contains
  quiz_attempts ||--o| score_predictions : "resolves"
  quiz_attempts ||--o| delayed_quiz_schedules : "source / completed"
  candidate_sessions }o--o| study_sessions : "confirmed_session_id"
```

### 7.2 Table dictionary (16 tables)

| Table | Key columns | Notes |
|---|---|---|
| `users` | `student_id` (unique, pseudonymous), `password_hash`, `timezone`, `institution`, `semester`, `home/college_location|lat|lng`, `commute_tracking_opt_in`, `commute_paused`, `health_provider`, `health_connected_at`, `health_last_sync_at|status`, `google_health_connected` (legacy flag) | No e-mail or real name is collected |
| `study_sessions` | `subject`, `topic`, `start_time`, `duration_min`, `source` (`student_confirmed` \| `in_app_observed`), `sleep_hours`, `subject_difficulty`, optional manual fatigue-feature columns, `fatigue_label_code` (0–4) | `sleep_quality` and `rested_rating` columns remain but are always written as `NULL` (legacy) |
| `health_records` | `record_date`, the 16 fatigue features, `source` (`mock` \| `health_connect` \| legacy `wearable`), `provider_record_id`, `synced_at` | Unique `(user_id, source, provider_record_id)` gives idempotent upserts; missing measurements are `NULL`, never 0 |
| `academic_schedules` | `title`, `category` (`timetable` \| `calendar`), `filename`, `effective_from|to`, `is_active` | One document import = one schedule |
| `academic_events` | `event_type`, `day_of_week` (0 = Mon), `start_time`/`end_time` (HH:MM), `event_date`, `schedule_id`, `schedule_variant`, `source_page`, `extraction_confidence`, `extraction_notes`, `is_confirmed` | Recurring classes use weekday; exams/deadlines use dates |
| `commute_records` | `trip_date`, `direction`, `expected_duration_min`, `actual_duration_min`, `deviation_min`, `departure_time`, `arrival_time`, `provider`, `confidence`, `idempotency_key`, `route_metadata` (JSON) | Unique `(user_id, idempotency_key)` where not null; **one-way trips** |
| `quiz_attempts` | `topic`, `difficulty`, `score` (0–100), `total_questions`, `subject`, `linked_study_id`, `feature_snapshot` (JSON incl. `context_meta`), `perceived_difficulty`, `is_delayed_retention`, `delayed_schedule_id`, `delay_interval_days`, `initial_score` | One table holds immediate and delayed attempts, discriminated by `is_delayed_retention` |
| `quiz_questions` | per-question text, options (JSON), correct/user answer, `is_correct`, explanation, `source_passage`, `source_page` | Enables item-level analysis and provenance |
| `score_predictions` | `predicted_score`, `raw_predicted_score`, `bias_correction`, `training_samples`, `scenario_snapshot` (JSON), `model_name`, `actual_score`, `prediction_error` (= predicted − actual), `absolute_error`, `quiz_attempt_id` (unique), `resolved_at` | The forecast-closure ledger |
| `delayed_quiz_schedules` | `subject`, `topic`, `source_quiz_attempt_id`, `source_study_session_id`, `source_files_json`, `initial_score`, `interval_days`, `scheduled_for`, `status` (`pending` \| `completed` \| `missed` \| `dismissed`), `completed_attempt_id` | Delayed-label collection |
| `syllabuses` | `filename` (relative stored path), `display_name`, `category` (`study_pdf` …), `subject`, `subject_slug` | Path normalised and traversal-checked on every use |
| `saved_summaries` | `subject`, `title`, `topic`, `summary`, `source_files` | |
| `study_events` | `event_type` (9 allowed), `subject`, `topic`, `document_filename`, `metadata_json`, `created_at` | Raw activity stream |
| `candidate_sessions` | `start_time`, `end_time`, `active_duration_min`, `idle_duration_min`, `event_count`, `status` (`pending` \| `confirmed` \| `dismissed`), `confirmed_session_id` | Sessionisation output awaiting confirmation |
| `content_reports` | `content_type` (`summary` \| `quiz_question` \| `meaning_check` \| `other`), `reason`, `details` | Student accuracy feedback on AI content |
| `model_registry` | `model_type` (`next_quiz_score` \| `delayed_retention` \| `fatigue`), `subject`, `model_name`, `version`, `feature_schema_version`, `training_samples`, `training_cutoff`, `metrics_json`, `baseline_metrics_json`, `hyperparameters_json`, `status`, `notes` | Append-only run log, one row per prediction request |

Indexes: `score_predictions(user_id, subject, id)`; `study_events(user_id, created_at)`; `candidate_sessions(user_id, status, end_time)`; `quiz_questions(user_id, subject, topic)` and `(quiz_attempt_id)`; `content_reports(user_id, created_at)`; `delayed_quiz_schedules(user_id, status, scheduled_for)`; `model_registry(user_id, model_type, subject, id)`; plus the two unique indexes above.

### 7.3 Schema evolution

`init_db()` runs at import time. `CREATE TABLE IF NOT EXISTS` creates missing tables; a `required_columns` map then issues `ALTER TABLE … ADD COLUMN` for any column absent from an older database (covers `users`, `academic_events`, `commute_records`, `quiz_attempts`, `syllabuses`, `study_sessions`, `health_records`). There is no migration version table and no down-migration. Legacy SHA-256 password hashes are accepted and **transparently upgraded** to Werkzeug hashes on next successful login (`check_password`, `is_legacy_password_hash`).

### 7.4 The `feature_snapshot` contract

`quiz_attempts.feature_snapshot` stores the exact feature vector used as the *training row* for that attempt, produced by the same function that produces *serving* features:

```json
{
  "study_duration_hrs": 1.5,
  "study_hour": 19,
  "subject_difficulty": 3.0,
  "sleep_hours": 7.0,
  "readiness_score": 50.0,
  "workload_score": 28.0,
  "commute_deviation": 4.0,
  "prior_subject_score": 72.5,
  "prior_perceived_difficulty": 3.2,
  "context_meta": {
    "schema_version": "context_v1",
    "as_of_utc": "2026-12-10 14:02:11",
    "timezone": "Asia/Kolkata",
    "prior_attempts_used": 6,
    "fatigue_record_date": "2026-12-10",
    "fatigue_sources": ["health_connect"],
    "commute_trip_date": "2026-12-09",
    "missing": []
  }
}
```

Because the snapshot is frozen at submission time, later edits to the timetable, deleted health records or changed commute data cannot retroactively alter historical training rows — an explicit leakage and reproducibility safeguard.

### 7.5 Data lifecycle and governance

| Event | Behaviour |
|---|---|
| Health disconnect | `delete_imported` (default true) deletes `health_records` for that provider and clears connection fields |
| PDF deletion | Row deleted, file removed, vectors deleted by `(user_id, filename)` filter |
| Failed upload | Compensating cleanup: vectors, `syllabuses` row and stored file removed |
| Export (`GET /api/export-data`) | JSON of the profile plus 15 user-scoped tables |
| Account deletion (`DELETE /api/account`) | Removes vectors and files (best effort, never 500s), then deletes rows child-before-parent across 15 tables and the user, then clears the session |
| Raw GPS | **Never stored.** The commute webhook accepts derived trip events only |

---

## 8. Functional requirements (as built)

Requirement IDs (`FR-<area>-<n>`) are stable handles for traceability in reports. Each area states **purpose → behaviour → algorithm/constants → failure modes → status**.

### 8.1 Authentication and profile

| ID | Requirement | Status |
|---|---|---|
| FR-AUTH-01 | A student registers with a pseudonymous `student_id` and a password (`confirm_password` optional; if provided it must match). Duplicate IDs are rejected (HTTP 400). Registration signs the student in. | `[IMPL]` |
| FR-AUTH-02 | Login verifies the password with Werkzeug hashing; failures return a single generic 401 (no user enumeration through message text). Legacy SHA-256 hashes are accepted once and re-hashed. | `[IMPL]` |
| FR-AUTH-03 | Sessions use a signed Flask cookie (`HttpOnly`, `SameSite=Lax`, `Secure=False`). `/logout` clears the session. | `[IMPL]` |
| FR-AUTH-04 | `/api/me` always returns HTTP 200 with `authenticated: true|false` so the SPA can bootstrap without error noise; every other API route returns HTTP 401 JSON when unauthenticated. | `[IMPL]` |
| FR-AUTH-05 | **Not present:** password-strength rules, login throttling, CSRF tokens, e-mail verification, password reset, MFA. | `[ABSENT]` |
| FR-PROF-01 | `GET/PUT /api/profile` read/update timezone (≤ 64 chars), institution (≤ 160), semester (≤ 80), home/college location text (≤ 240) and coordinates (lat ∈ [−90, 90], lng ∈ [−180, 180], 6 d.p.), `commute_tracking_opt_in`, `commute_paused`. `google_health_connected` is read-only here. | `[IMPL]` |
| FR-PROF-02 | The timezone string is stored without IANA validation; an unknown value silently falls back to UTC when the local study hour is computed. | `[PARTIAL]` |

### 8.2 Study workspace: PDF ingestion, RAG, summaries and quizzes

#### 8.2.1 Upload pipeline

```mermaid
sequenceDiagram
  participant U as Student (browser)
  participant A as Flask /api/upload-syllabus
  participant J as Background thread
  participant G as Gemini
  participant C as ChromaDB
  U->>A: POST PDF (multipart)
  A-->>U: 202-style response {job_id}
  A->>J: start process_study_pdf(job_id)
  J->>J: extract_pdf_chunks (≤50 pages)
  J->>G: classify_document(first 16k chars) → {subject, confidence}
  J-->>U: status=awaiting_subject, suggested_subject
  U->>A: POST /api/upload-jobs/{id}/subject {subject|cancel}
  A->>J: set Event
  J->>J: move file to uploads/{user}/{subject_slug}/{job}_{name}; insert syllabuses row
  J->>G: embed chunks in batches of 64 (RETRIEVAL_DOCUMENT, 3072-d)
  J->>C: upsert ids, texts, embeddings, metadata
  J-->>U: status=completed (poll GET /api/upload-jobs/{id})
```

| ID | Requirement and constants | Status |
|---|---|---|
| FR-RAG-01 | Extract text page-by-page with PyMuPDF, cap **50 pages**. Image-only PDFs yield no chunks and the job reports an extraction problem (no OCR). | `[IMPL]` |
| FR-RAG-02 | **Chunking**: whitespace-normalise; windows of **1,400 characters** with **180-character overlap**; the cut is moved back to the last `". "` found after half the window when possible. Each chunk records `page_number` and a running `chunk_index`. | `[IMPL]` |
| FR-RAG-03 | **Subject classification**: Gemini returns `{subject, confidence}` under a JSON schema from the first 16,000 characters; the label is whitespace-normalised and truncated to 80 characters. Classification failure falls back to `Unclassified`. | `[IMPL]` |
| FR-RAG-04 | The **student must confirm or edit** the subject before the file is stored (human-in-the-loop). The job waits up to **1,800 s**; timeout fails the job. The student may cancel. | `[IMPL]` |
| FR-RAG-05 | **Storage layout**: `uploads/<user_id>/<subject_slug>/<job_id>_<clean_name>`; `subject_slug` from `secure_filename`. All reads go through a path-traversal guard (`os.path.commonpath` against the upload root). | `[IMPL]` |
| FR-RAG-06 | **Embedding**: `gemini-embedding-001`, task type `RETRIEVAL_DOCUMENT`, output dimensionality from config (default 3072), batches of **64**; every vector's length is validated and the whole document is rejected on mismatch or incomplete batch. | `[IMPL]` |
| FR-RAG-07 | **Vector record**: id = `sha256("<user_id>:<filename>:<chunk_index>")`; metadata `{user_id, filename, subject, page_number, chunk_index}`; collection `cognisync-pdf-<model-slug>-<dims>` with cosine HNSW. Upserts are idempotent. | `[IMPL]` |
| FR-RAG-08 | **Atomicity**: on any failure after partial work, the indexed vectors, the `syllabuses` row and the stored file are removed (compensating cleanup). | `[IMPL]` |
| FR-RAG-09 | **Retrieval**: query embedded with `RETRIEVAL_QUERY`; Chroma filter `user_id = <u> AND filename ∈ selected`; relevance reported as `1 − cosine_distance`. An empty query returns the first *k* chunks. Legacy PDFs with no vectors are lazily re-extracted and indexed on first use. | `[IMPL]` |
| FR-RAG-10 | **Fallback**: when embeddings/vector search fail, the meaning checker route falls back to TF-IDF (1–2-gram, English stop-words) cosine over locally extracted chunks. | `[IMPL]` |
| FR-RAG-11 | Deleting a PDF (single or all) removes the file, DB row and vectors. | `[IMPL]` |

#### 8.2.2 Summaries

| ID | Requirement | Status |
|---|---|---|
| FR-SUM-01 | `POST /api/summarize-material` requires ≥ 1 selected PDF; every file must belong to the user and to **one chosen subject**. | `[IMPL]` |
| FR-SUM-02 | The top **10** retrieved passages for the focus topic are numbered `[Passage i; page p]` and sent to Gemini with the instruction to use *only* the supplied passages; output schema `{title, summary}`. Sources (passage text, page, filename, score) are returned with the summary. | `[IMPL]` |
| FR-SUM-03 | Summaries can be saved, listed and deleted (`saved_summaries`). | `[IMPL]` |

#### 8.2.3 Quiz generation

| ID | Requirement | Status |
|---|---|---|
| FR-QUIZ-01 | Inputs: `topic` (required), `subject` (required), `selected_files` (optional, same-subject), `quantity` clamped to **1–20**, `difficulty ∈ {easy, medium, hard}`. | `[IMPL]` |
| FR-QUIZ-02 | With files: retrieve `max(8, min(18, 2×quantity))` passages (topics "all/everything" map to the query *"key concepts definitions and important facts"*). Without files: topic-only generation (no provenance; `source_index = 0`). | `[IMPL]` |
| FR-QUIZ-03 | **Post-generation validation** discards any question unless it has exactly **4 distinct options**, the answer is one of them, and (when grounded) `source_index` is an integer inside the passage list. Valid questions carry the supporting passage text and page. | `[IMPL]` |
| FR-QUIZ-04 | If nothing survives validation the API returns HTTP 422 instead of an empty quiz. Gemini configuration errors → 503; provider errors → 502. | `[IMPL]` |
| FR-QUIZ-05 | Students can report inaccurate content (`/api/content-reports`, types `summary`, `quiz_question`, `meaning_check`, `other`). | `[IMPL]` |

### 8.3 Study activity capture and sessionisation

| ID | Requirement | Status |
|---|---|---|
| FR-ACT-01 | The SPA mounts a global `StudyActivityTracker`. It posts events of 9 allowed types: `pdf_view`, `summary_request`, `quiz_start`, `quiz_submit`, `study_ping`, `study_check_confirmed|declined`, `study_continuation_confirmed|declined`. Events may carry `active_seconds`/`active_delta_min` and `idle_seconds`/`idle_delta_min`. | `[IMPL]` |
| FR-ACT-02 | **Sessionisation rule** (`SESSION_GAP_MINUTES = 20`): an event extends the most recent `pending` candidate if the gap since its `end_time` is ≤ 20 min **and** the subjects do not conflict (case-insensitive); otherwise a new candidate starts. Active/idle minutes accumulate (when no explicit delta is sent, active time grows by `min(gap, 20)`). | `[IMPL]` |
| FR-ACT-03 | **Student confirmation is mandatory**: a candidate becomes a `study_sessions` row (`source = 'in_app_observed'`, `is_confirmed = 1`) only on `POST …/confirm`; subject is required; duration defaults to the candidate's active minutes (clamped 1–600) and may be edited; optional `sleep_hours` ∈ [0, 18]. Candidates can be dismissed. Re-confirming returns 409. | `[IMPL]` |
| FR-ACT-04 | Manual logging (`POST /api/study-sessions`, `source = 'student_confirmed'`) validates duration ∈ [1, 600] min, sleep ∈ [0, 18] h, optional manual fatigue-feature ranges, and that MVPA ≤ active minutes. | `[IMPL]` |
| FR-ACT-05 | Provenance distinguishes observed vs confirmed sessions (`source`). A full event-driven pipeline with offline resilience and richer observed-vs-confirmed analytics is not built. | `[PARTIAL]` |

### 8.4 Quiz submission and forecast closure

`POST /api/submit-quiz-score` is the central write path; it executes in **one transaction**.

| Step | Behaviour |
|---|---|
| 1. Validate | `score ∈ [0,100]`, `total_questions ≥ 1`, `perceived_difficulty ∈ [1,5]` (optional) |
| 2. Link a study session | Priority: explicit `study_session_id` (must be owned) → inline `study_session` payload (validated and inserted; subject must match) → latest session for the subject → none |
| 3. Build snapshot | If a session is linked, `build_score_context(...)` is called **before** the attempt is inserted (so an attempt is never in its own history) with the chosen quiz difficulty mapped easy = 1, medium = 3, hard = 5 |
| 4. Match a forecast (optional) | `score_prediction_id` must be unresolved, owned, and for the same subject; sets `actual_score`, `prediction_error = predicted − actual`, `absolute_error`, `resolved_at` exactly once (guarded by `WHERE actual_score IS NULL` and `rowcount == 1`) |
| 5. Store questions | Per-question rows (text, options, correct/user answer, correctness, explanation, source passage and page) |
| 6. Optionally schedule a delayed quiz | `schedule_delayed_days ∈ (0, 90]`; stores `initial_score`, `scheduled_for = now + days` |
| 7. Commit / roll back | Any validation failure rolls the whole submission back |

| ID | Requirement | Status |
|---|---|---|
| FR-SUBMIT-01 | A quiz attempt without a linked session is stored but is **not eligible** for the score model (`linked_study_id IS NOT NULL` is required). | `[IMPL]` |
| FR-SUBMIT-02 | A forecast can resolve at most one attempt; an attempt can resolve at most one forecast (`quiz_attempt_id` UNIQUE). | `[IMPL]` |
| FR-SUBMIT-03 | The response message states forecast direction ("overestimated/underestimated by x points"). | `[IMPL]` |

### 8.5 Timetable and academic calendar ingestion

```mermaid
stateDiagram-v2
  [*] --> Uploaded: POST /api/upload-schedule (PDF/PNG/JPG/WEBP)
  Uploaded --> Draft: Gemini Vision extraction<br/>(≤12 PDF pages rendered + selectable text)
  Draft --> Draft: edit rows, add/delete events, choose variant
  Draft --> Active: confirm (conflict + completeness checks pass)
  Active --> Active: edit (conflicting periods rejected)
  Active --> Replaced: another schedule confirmed for same category
  Active --> [*]: delete
```

| ID | Requirement | Status |
|---|---|---|
| FR-SCH-01 | Accept PDF and PNG/JPG/JPEG/WEBP. PDF pages (max **12**; warning if longer) are rendered as images *and* their selectable text is supplied, so merged cells, legends and scanned pages can be interpreted. | `[IMPL]` |
| FR-SCH-02 | Gemini returns a JSON schema containing `title`, `effective_from/to`, `variants[]` (e.g. sections/classrooms, each with `events[]`), `events[]`, `warnings[]`; each event has `title, subject, event_type, day|event_date, start_time, end_time, variant, page, confidence, notes`. Times accept 12/24-hour forms and are normalised to `HH:MM`; dates accept `YYYY-MM-DD`, `DD/MM/YYYY`, `DD-MM-YYYY`, `MM/DD/YYYY`. | `[IMPL]` |
| FR-SCH-03 | Extracted rows are **drafts** with source page, confidence and notes. They do not affect workload or windows until the student confirms a variant. | `[IMPL]` |
| FR-SCH-04 | Allowed event types: `class`, `internal_assessment`, `semester_exam`, `exam`, `assignment_deadline`, `project_deadline`, `deadline`, `holiday`, `other`. A class needs a weekday or a date; other events need a date; start/end must be both set or both blank with start < end. | `[IMPL]` |
| FR-SCH-05 | **Pre-activation checks** flag missing weekday/date, duplicates, missing class times and same-day overlaps. Edits to an active schedule reject conflicting periods. | `[IMPL]` |
| FR-SCH-06 | Only confirmed events from **active** schedules (or manual events with no schedule) feed downstream computations (`load_academic_events`). | `[IMPL]` |
| FR-SCH-07 | Extraction accuracy across diverse institutional formats has not been measured. | `[IMPL-UNVALIDATED]` |

### 8.6 Academic workload engine (deterministic)

`calculate_workload_metrics(events, reference_date, commute_duration_min)` returns, for the reference day:

| Output | Definition |
|---|---|
| `class_hours_day` | Union (not sum) of that day's class intervals, so overlapping/duplicate rows do not inflate time |
| `class_count_day` | Unique `(weekday, start, end, normalised title)` classes |
| `exam_count_next_7d/14d`, `deadline_count_next_7d/14d` | Counts of exam/assessment and deadline/project events in the window |
| `days_to_next_exam`, `days_to_nearest_deadline` | Minimum day offsets within 14 days |
| `scheduled_free_hours_day` | `max(0, 16 − class_hours − commute_hours)` (16 = assumed waking hours) |
| `academic_event_load_next_7d` | `8·class_hours + 20·exams₇ + 12·deadlines₇` |
| `academic_event_load_next_14d` | `8·class_hours + 16·exams₁₄ + 8·deadlines₁₄` |
| **`workload_score`** | `min(100, 8·class_hours + 20·exams₇ + 12·deadlines₇)` |
| `load_level` | `High` if score > 60, `Moderate` if > 30, else `Light` |
| `workload_contributors` | Per-term point breakdown for explanation |

**Status:** `[IMPL-UNVALIDATED]`. The weights (8 / 20 / 12) are **documented design defaults, not fitted or validated effects**; the output includes an explicit `weight_policy` string saying so. Pending-task fields (`confirmed_pending_task_count`, `estimated_pending_effort_hours`) are placeholders (`null`).

### 8.7 Study-window recommender (rule-based)

`recommend_study_windows(events, reference_date, days ∈ [1,7], commute_one_way_min)`:

1. For each day, compute busy intervals from confirmed events active on that date (recurring classes by weekday; dated events by date; schedule validity range respected).
2. If a one-way commute is known and the day has classes, add two blocks: `[first_class − commute, first_class]` and `[last_class, last_class + commute]`.
3. Enumerate **2-hour windows starting at each hour 08:00–21:00**; keep those that overlap no busy interval.
4. Return windows **in time order with a reason string**. They are **not ranked by predicted effectiveness**; this is an availability helper (the ranking policy is only drafted in `score_model/docs/plans/recommender_plan.md`).

`/api/dashboard-meta?window_days=1..7&date=…` returns up to 4 windows per day; `date` must be within the next 14 days.

Status: `[IMPL]` for availability; `[PLANNED]` for effectiveness-ranked recommendation.

### 8.8 Commute

| ID | Requirement | Status |
|---|---|---|
| FR-COM-01 | Student saves home/college text and coordinates, opt-in and pause flags (`/api/commute/locations`). Geocoding: `/api/commute/geocode?q=` → Photon, falling back to Nominatim (TomTom if keyed). | `[IMPL]` |
| FR-COM-02 | `/api/commute/estimate` returns an expected one-way duration from the configured route provider: **OSRM** by default (no live traffic), **TomTom with `traffic=true` and optional `departAt`** when `TOMTOM_API_KEY` is set. Provider name and a timestamp are stored in `route_metadata`; keys are redacted from errors. | `[IMPL]` |
| FR-COM-03 | **Quota guard**: in-process sliding window (default 30 calls/min) and a daily cap (500). Exceeding either returns a quota error to the student. | `[IMPL]` |
| FR-COM-04 | `/api/commute/event` is an authenticated **webhook for a companion app** (Android companion, MacroDroid, OwnTracks). It enforces opt-in and pause (HTTP 403 with codes `tracking_disabled` / `tracking_paused`), validates direction ∈ {`home_to_college`, `college_to_home`}, de-duplicates on `idempotency_key`, and stores derived trips only — **never raw GPS traces**. | `[IMPL]` |
| FR-COM-05 | Manual `POST /api/commute` and `PUT/DELETE /api/commute/<id>` let students record, correct and delete trips. `deviation_min = actual − expected`. | `[IMPL]` |
| FR-COM-06 | `/api/commute/weekday-summary` aggregates trips by weekday for the Commute page and Leaflet map. | `[IMPL]` |
| FR-COM-07 | **Semantics**: records are **one-way**; a class day is assumed to need `commute_trips_per_day` (default 2, range 0–4) trips. | `[IMPL]` |
| FR-COM-08 | **Google Maps Routes API** (planned in PRD v1.2) is *not* used. **Android geofence companion app** is *not* in this repository. | `[ABSENT]` |

### 8.9 Wearable and health data ingestion

Provider registry (`health_provider.provider_info`):

| Provider key | Availability | Behaviour |
|---|---|---|
| `mock` | Only when `COGNISYNC_HEALTH_MOCK=1` | Deterministic generated days (seeded by `user_id:date`); every 5th day absent (device not worn); every 3rd day heart-rate features `NULL`; labelled "Demo wearable (generated data)" |
| `health_connect` | Always | **Push model**: the phone app reads Android Health Connect and sends raw records to `/api/health/push`; the server computes the features |
| `google` | Never | Returns HTTP 501 — "needs the Google Health API proof of concept, OAuth client and scope review" |

| ID | Requirement | Status |
|---|---|---|
| FR-HEALTH-01 | `/api/health/status|connect|sync|disconnect` manage connection state, last-sync time and status. Sync window ≤ **90** days (`MAX_SYNC_DAYS`); push ≤ **31** days per request (`MAX_PUSH_DAYS`); a record date must lie within the last 90 days and ≤ tomorrow. | `[IMPL]` |
| FR-HEALTH-02 | Upserts are idempotent on `(user, source, provider_record_id)`; re-sending a day replaces it. | `[IMPL]` |
| FR-HEALTH-03 | **Missing is never zero.** Any feature the day's data cannot support is `NULL` and is reported as unmeasured. | `[IMPL]` |
| FR-HEALTH-04 | `disconnect` deletes imported records by default and clears connection state. | `[IMPL]` |
| FR-HEALTH-05 | **Server-side feature derivation** (`health_features.compute_daily_features`) from raw Health Connect payloads, following `fatigue_model/docs/engineered_feature.md` — see Appendix A.3 for formulas and thresholds. | `[IMPL]` |
| FR-HEALTH-06 | The Android app that reads Health Connect and calls `/api/health/push` is not in the repository; real-device validation has not been done. | `[ABSENT]` |
| FR-HEALTH-07 | Manual entry is limited to sleep duration (study log). Heart-rate/activity features cannot be entered by hand. | `[IMPL]` |

### 8.10 Canonical point-in-time context builder

`context_builder.build_score_context(conn, user_id, subject, as_of, study_session, quiz_difficulty, tz_name)` is the **single definition** of score-model features, used for (i) training rows at quiz submission, (ii) what-if forecasts, (iii) delayed-quiz snapshots, and (iv) scenario index subject forecasts.

| Feature | Source and rule |
|---|---|
| `study_duration_hrs` | `study_sessions.duration_min / 60` of the linked/latest session |
| `study_hour` | Hour of the session start (or `as_of`) in the **profile timezone** |
| `subject_difficulty` | Quiz difficulty mapping (1/3/5) if supplied, else the session's value, else 3.0 |
| `sleep_hours` | The session's manual `sleep_hours` (not the wearable value) |
| `readiness_score` | `100·(4 − fatigue_code)/4` from `get_fatigue_estimate` |
| `workload_score` | `calculate_workload_metrics(...)` for the date of `as_of` |
| `commute_deviation` | Latest *confirmed* commute `deviation_min` created ≤ `as_of`, trip date within **14 days** |
| `prior_subject_score` | Mean score of earlier **immediate** attempts for the subject with `created_at ≤ as_of` |
| `prior_perceived_difficulty` | Mean perceived difficulty of those attempts |

**Staleness rules:** wearable record must be within **3 days** before `as_of`; commute within **14 days**; otherwise the feature is `NULL`. Manual sleep within 3 days fills only `sleep_duration_min` of the fatigue input (tagged `"manual sleep duration"`). A `context_meta` block records the schema version (`context_v1`), `as_of_utc`, timezone, number of prior attempts used, source dates and the list of missing features. A module-level `assert tuple(features) == SCORE_FEATURES` binds the builder to the model's feature order.

Status: `[IMPL]`; tested in `test_context_builder.py`.

### 8.11 Next-quiz score model (per student, per subject)

**Entry points:** `POST /api/predict-instant` (what-if forecast), also invoked per subject by `/api/retention-scenario`.
**Code:** `models.predict_subject_score`.

#### 8.11.1 Data eligibility and cold start

| Rule | Value |
|---|---|
| Eligible rows | Attempts for this user and subject where `linked_study_id IS NOT NULL` and `is_delayed_retention = 0` |
| Required snapshot fields | `study_duration_hrs`, `study_hour`, `subject_difficulty` must be non-null; other features may be missing |
| Minimum samples | `SCORE_MIN_SAMPLES = 10`. Below this the API returns `status = insufficient_data` with `training_samples`, `samples_remaining` and a message — **no estimate is fabricated** |
| Calibration threshold | `SCORE_CALIBRATION_MIN_SAMPLES = 5` resolved forecasts |
| XGBoost threshold | `SCORE_XGB_MIN_SAMPLES = 15` (candidate added only then, and only if the library is installed) |
| Versions | `SCORE_MODEL_VERSION = "score-model-v2"`, `SCORE_FEATURE_SCHEMA_VERSION = "score_v2"` |

#### 8.11.2 Algorithm

1. **Order** eligible attempts chronologically (`created_at`, then `id`).
2. **Design matrix** `X ∈ ℝ^{n×9}` (feature order in Appendix A.1) with `NaN` for missing; target `y` = quiz score (0–100).
3. **Candidates** (each a scikit-learn pipeline with a **median imputer that adds missing-value indicator columns**):
   - `Ridge`: imputer → `StandardScaler` → `Ridge(alpha=1.0)`
   - `RandomForestRegressor`: imputer → `n_estimators=40, max_depth=4, min_samples_leaf=2, random_state=42`
   - `XGBRegressor` (if n ≥ 15): imputer → `n_estimators=40, max_depth=3, learning_rate=0.08, subsample=0.8, random_state=42`
4. **Strictly chronological expanding-window evaluation.** Evaluation indices `t ∈ [max(5, n−40), n)` (fallback `max(1, n−3)` if that start is ≥ n). For each `t`, every candidate is refit on rows `0…t−1` only and predicts row `t` (clipped to [0, 100]; on a fit error the subject mean is used). No future row ever enters a fit.
5. **Baselines on the same rows:** last score; same-topic mean (case-insensitive; falls back to the running subject mean when the topic is new); running subject mean.
6. **Selection:** lowest chronological MAE; ties (|ΔMAE| ≤ 10⁻⁶) broken by lower RMSE; Ridge preferred on a full tie.
7. **Final fit** of the selected pipeline on all `n` rows; predict the scenario feature vector; clip to [0, 100] → `raw_score`.
8. **Bias correction:** `bias = −mean(prediction_error)` over this subject's resolved forecasts (`prediction_error = predicted − actual`); applied **only if ≥ 5 resolved forecasts exist**; `score = clip(raw_score + bias, 0, 100)`.
9. **80 % prediction interval** (split-conformal style on chronological residuals): `q = min(1, ⌈(m+1)·0.8⌉ / m)` over the `m` out-of-sample absolute residuals of the *selected* model; half-width `w = quantile(|r|, q, method="higher")`; interval `[score − w, score + w]` clipped to [0, 100]. Reported with `calibration_residuals = m`, `method = "chronological_conformal_residuals"`.
10. **Feature attribution:** SHAP `LinearExplainer` for Ridge, `TreeExplainer` for tree models; if SHAP is unavailable or fails, a deterministic fallback is used (standardised coefficient × deviation from training mean for Ridge; an interventional marginal-baseline difference over ≤ 64 evenly spaced background rows for trees). Contributions on imputer indicator columns are **summed back onto the original feature**. Output is sorted by |contribution| and always accompanied by a non-causal explainability note.
11. **Time-of-day sweep:** the same fitted model scores every hour 08:00–22:00 with other inputs held fixed (`sweep_labels`, `sweep_scores`), feeding the simulator's chart.
12. **Registry:** each request appends a `model_registry` row (`active`, `insufficient_data` or `failed`) with metrics, baselines and hyper-parameters.
13. **Forecast recording:** with `record_prediction = true` and a successful model, the forecast and its full scenario snapshot (including `context_meta`) are stored in `score_predictions` for later closure.

#### 8.11.3 Response contract (successful case)

`status`, `score`, `raw_score`, `bias_correction`, `calibration_applied`, `training_samples`, `minimum_samples`, `model_name`, `hyperparameters`, `training_cutoff`, `evaluation_metrics {mae, rmse, eval_samples, candidates}`, `baseline_metrics {last_score, topic_mean, subject_mean}`, `prediction_interval {low, high, coverage, half_width, method, calibration_residuals}`, `feature_attributions[]`, `attribution_method`, `sweep_labels/sweep_scores`, `model_version`, `feature_schema_version`, `explainability_note`, `scenario` (inputs including `context_meta`), `prediction_id`.

#### 8.11.4 Requirements summary

| ID | Requirement | Status |
|---|---|---|
| FR-SCORE-01 | Refuse to predict below 10 eligible attempts and say how many more are needed | `[IMPL]` |
| FR-SCORE-02 | Select among candidates by chronological hold-out, never random splits | `[IMPL]` |
| FR-SCORE-03 | Always report baselines beside the model's error | `[IMPL]` |
| FR-SCORE-04 | Report an 80 % interval and its basis | `[IMPL]` |
| FR-SCORE-05 | Report per-feature attributions and a non-causal disclaimer | `[IMPL]` |
| FR-SCORE-06 | Close the loop with stored forecasts and bias correction | `[IMPL]` |
| FR-SCORE-07 | Persist a trained model object per student | `[ABSENT]` (by design: refit per request) |
| FR-SCORE-08 | Empirical validation on real students | `[ABSENT]` |

### 8.12 Delayed retention

#### 8.12.1 Workflow

```mermaid
flowchart LR
  Q[Immediate quiz submitted] -->|schedule_delayed_days| S[(delayed_quiz_schedules<br/>status=pending)]
  S -->|scheduled_for ≤ now| D[Due]
  D -->|POST /generate| G[New questions from same PDFs<br/>de-duplicated vs prior 30]
  G --> T[Student takes quiz]
  T -->|POST /submit| A[(quiz_attempts<br/>is_delayed_retention=1<br/>initial_score, delay_interval_days)]
  S -->|>14 days overdue| M[missed]
  S -->|student action| X[dismissed]
  A --> R[retention_delta = delayed − initial]
  A --> F[Delayed-retention model training rows]
```

| ID | Requirement | Status |
|---|---|---|
| FR-DELAY-01 | Schedule via `POST /api/delayed-quizzes` with `interval_days ∈ {1, 3, 7, 14}`; or at quiz submission with any `schedule_delayed_days ∈ (0, 90]` | `[IMPL]` (the two paths accept different interval sets; see §14) |
| FR-DELAY-02 | Listing groups schedules into `due / pending / completed / missed`; pending schedules **more than 14 days past due** are auto-set to `missed`; a pending item more than 2 days late is flagged `is_overdue` | `[IMPL]` |
| FR-DELAY-03 | **Question generation** uses the schedule's source PDFs (or all subject PDFs), retrieves up to `max(8, min(18, 2q+2))` passages, instructs Gemini not to repeat the 12 most recent prior questions, over-requests `q + min(4, #prior)` questions, then filters near-duplicates: normalised exact match **or** token-set Jaccard ≥ **0.78** (tokens > 2 chars; both sets ≥ 4 tokens) against up to 30 prior questions for the same user/subject/topic | `[IMPL]` |
| FR-DELAY-04 | Submission stores a delayed `quiz_attempts` row with `initial_score`, `delay_interval_days`, a snapshot (`initial_score`, `delay_interval_days` + `build_score_context` evaluated **at submission time**), per-question rows, and marks the schedule `completed` | `[IMPL]` |
| FR-DELAY-05 | Re-submission of a completed schedule returns HTTP 409 | `[IMPL]` |

#### 8.12.2 Delayed-retention model

`POST /api/predict-delayed-retention` (`delay_interval_days ∈ [0.5, 90]`, optional `subject`; `"all"`/empty pools every subject) → `models.predict_delayed_retention`.

| Item | Specification |
|---|---|
| Eligible rows | `is_delayed_retention = 1` with observed `score`, `initial_score`, `delay_interval_days` all finite |
| Minimum samples | `DELAYED_RETENTION_MIN_SAMPLES = 6` (else `insufficient_data` with remaining count) |
| Features (6) | `initial_score`, `delay_interval_days`, `study_duration_hrs`, `subject_difficulty`, `workload_score`, `readiness_score` |
| Model | Single candidate: median-imputed (with indicators) → standardised → `Ridge(alpha=1.0)` |
| Evaluation | Chronological expanding window over `t ∈ [max(3, n−40), n)` (fallback `max(1, n−2)`) |
| Baselines | (i) **immediate score** (`initial_score` as the prediction), (ii) running **mean of earlier delayed scores** |
| Outputs | `score` (= `predicted_retention_score`), `expected_retention_drop = initial − predicted`, 80 % conformal interval, attributions, and an **interval curve** (predictions at 1, 3, 7, 14 days with other inputs fixed) |
| Versions | `delayed-retention-v1`, schema `delayed_v1` |
| Scenario defaults | `initial_score` ← latest immediate score (else 75.0); `study_duration_hrs` ← latest session (else 1.5); `subject_difficulty` 3.0; `workload_score` and `readiness_score` ← **current** values |

**Known train/serve semantic gap:** training rows take `workload_score` and `readiness_score` from the moment the *delayed test* is taken, while forecasts default them to *today's* values rather than the (future) test-day values. Treat the corresponding attributions with care.

### 8.13 Fatigue / readiness estimation

#### 8.13.1 Shared pretrained model (in use)

| Item | Specification |
|---|---|
| Task | 5-class classification of the dataset's self-reported "tired yesterday" level: `0 Not at all, 1 A little bit, 2 Somewhat, 3 Quite a bit, 4 Very much` |
| Inputs | 16 daily wearable-derived features (Appendix A.2) |
| Artefact | `fatigue_model/models/random_forest_model.joblib` — **git-ignored**; must be produced locally with `python fatigue_model/src/train_random_forest.py` |
| Missing inputs | Median-imputed inside the fitted pipeline; the API reports `features_available`, `features_total`, `coverage_percent`, `available_features`, `feature_sources` |
| Output | `fatigue_label`, `fatigue_code`, class probabilities, `confidence` = probability of the predicted class, `experimental = true` |
| States | `prediction`, `insufficient_data` (no feature at all), `model_unavailable` (artefact missing), `model_error` |
| Readiness mapping | `readiness_score = 100·(4 − code)/4` (code 0 → 100, code 4 → 0) |
| Manual fallback | If no wearable record exists within 3 days, manual `sleep_hours` (study log) fills `sleep_duration_min` only; coverage is then ≈ 6.3 % (1 of 16) and is displayed as such |

**Caveat that must travel with this feature:** with one populated feature out of sixteen, the output is almost entirely the imputer's median profile; the UI reports coverage so it is not mistaken for a measured estimate.

#### 8.13.2 Per-student calibration (not active)

`models.predict_personal_fatigue(observations, current_features)` would fit a per-student `RandomForestClassifier(n_estimators=250, min_samples_leaf=2, class_weight="balanced")` on three manual features (`sleep_duration_min`, `total_steps`, `sedentary_minutes`) with the student's own `fatigue_label_code` self-labels, after ≥ 10 complete rows. **No route or service calls it in this checkout**; the study log accepts the label and features, but they are not used for training. Status `[PARTIAL]`.

### 8.14 What-if simulator and overall retention scenario index

#### 8.14.1 Subject what-if (`/api/predict-instant`)

Overrides: `study_duration`, `study_hour`, `subject_difficulty` (and any `feature_snapshot` keys). All other features are filled from the canonical context. **Nothing is written** unless `record_prediction = true`.

#### 8.14.2 Overall retention scenario index (`/api/retention-scenario`)

Inputs: `study_hour` (0–23), `study_duration` (0.25–8 h), `subject_difficulty` (1–5), `commute_duration_min` (0–600, one-way; defaults to the latest recorded actual), `commute_trips_per_day` (0–4, default 2), `reference_date` (default today), optional `weights`.

Four 0–100 components:

| Component | Formula |
|---|---|
| `score_model_context` (S) | Mean of the personalised score forecasts across subjects that have ≥ 10 eligible attempts, each computed with the scenario's study hour/duration/difficulty and the scenario date's workload and commute deviation |
| `fatigue_readiness` (R) | `100·(4 − fatigue_code)/4` |
| `timetable_availability` (T) | `max(0, 100 − workload_score)` for the scenario date |
| `commute_time_availability` (C) | `100·available_hours / 16`, with `available_hours = max(0, 16 − class_hours − trips·commute_min/60)` |

**Index** `I = Σ wᵢ·cᵢ` with weights non-negative and normalised to sum to 1 (default equal ¼ each). **It is withheld (`null`, `status = insufficient_data`) unless all four components exist**; `missing_components` explains each gap and `contributions` shows each weighted term.

Also returned: `study_time_conflict` (does the chosen hour/duration overlap a class on that date), `available_study_hours`, `commute_rule`, `recommended_window_count`, and the full `fatigue_estimate` and `workload_metrics` used.

**Explicit disclaimers carried by the API:** the index is a *transparent equal-weight scenario index, not a trained delayed-retention model*; it does not establish causation; and **workload and commute deviation influence the index twice** (once inside the subject score forecasts and again as components T and C) — this overlap is documented but **not calibrated**.

| ID | Requirement | Status |
|---|---|---|
| FR-INDEX-01 | Never present the index as measured retention | `[IMPL]` |
| FR-INDEX-02 | Show per-component values, weights, contributions, missing reasons | `[IMPL]` |
| FR-INDEX-03 | Validate the index against measured delayed-quiz outcomes | `[ABSENT]` |
| FR-INDEX-04 | Remove or calibrate the double-counting of workload/commute | `[ABSENT]` |

### 8.15 Model registry and lifecycle status

`ml_registry.record_model_run(...)` appends to `model_registry` on every score/delayed prediction request. `GET /api/model-status[?subject=]` returns, for each of `next_quiz_score`, `delayed_retention`, `fatigue`: status, human label, model name and version, schema version, sample counts and thresholds, latest metrics and baselines, per-subject status for the score model (including calibration sample count and whether calibration is active), and the 25 most recent runs.

| Registry status | UI label | Meaning |
|---|---|---|
| `active` | personal model active | Enough eligible data; last fit succeeded |
| `insufficient_data` | not enough labeled data | Below the threshold |
| `pretrained_shared` | using shared pretrained model | Fatigue model present |
| `failed` | model unavailable | Fit/load error (next request refits from scratch) |

Limitations: the registry logs *runs*, not stored model binaries; there is no activation/rollback concept and no retention policy for old rows.

### 8.16 Textbook meaning-preservation checker

**Purpose.** Given a simplified explanation and source textbook passages, flag claims whose meaning may have drifted.
**Endpoints.** `POST /api/check-meaning`, `POST /api/revise-simplification` (Gemini rewrites flagged text, returning `revised_text` + `changes_summary`). **UI:** `MeaningCheckerPanel` inside Quiz setup.

**Pipeline (`meaning_checker.check_meaning_preservation`):**

1. **Split claims**: sentence segmentation aware of abbreviations (Dr., Fig., e.g., …) into atomic claims.
2. **Source sentences**: from supplied passages, or retrieved from the student's indexed PDFs (limit 12; TF-IDF fallback if embeddings fail).
3. **Align** each claim to its top-2 source sentences by TF-IDF cosine; compute stem-level content-token overlap.
4. **Rule checks (always run)** — each yields flags with severity `warning` or `contradiction`:
   - **Numbers, units and dates** (quantities with unit patterns, standalone numbers, years; tolerance-based comparison)
   - **Negation / polarity flips**
   - **Dropped or distorted conditions and exceptions** (conditional, restrictive, hedge and universal-quantifier cues)
   - **Technical-term / symbol drift** (chemical formulas, acronyms, Big-O, technical suffixes)
5. **Base label**: if no source sentence aligns (similarity < 0.06) → `insufficiently_supported`; else NLI (`cross-encoder/nli-deberta-v3-small`, if installed and cached) assigns the label; otherwise a deterministic lexical rule: `supported` if (alignment ≥ 0.28 ∧ overlap ≥ 0.45) or (overlap ≥ 0.62 ∧ alignment ≥ 0.20), else `insufficiently_supported`.
6. **Combine**: any `contradiction` flag forces `contradicted` (confidence ≥ 0.88); a `warning` downgrades `supported` to `insufficiently_supported`.
7. **Output**: per-claim label, confidence, evidence sentences with page/file, flags and reason; summary counts; `overall_status`; `engine_used` (`nli:<model>+rules` or `tfidf_rules_fallback`); and a mandatory **advisory notice** ("does not guarantee perfect factual verification").

| ID | Requirement | Status |
|---|---|---|
| FR-MEAN-01 | Output is advisory, never a verdict | `[IMPL]` |
| FR-MEAN-02 | Works without NLI weights | `[IMPL]` |
| FR-MEAN-03 | Evaluate precision/recall against human-labelled simplification pairs | `[ABSENT]` |
| FR-MEAN-04 | Student can report an incorrect check (`content_reports`, type `meaning_check`) | `[IMPL]` |

### 8.17 Dashboard, analytics and UI behaviour

| Page (route) | Function (verified against `frontend-react/src/`) |
|---|---|
| Landing `/`, Login `/login`, Register `/register` | Public landing overview, sign-in, and pseudonymous registration |
| Dashboard `/dashboard` | Model-status summary banner, PDF upload/drag-drop with subject confirmation modal, subject folders, saved summaries library, study-window recommendations (`today` / `tomorrow` / `week` 7-day view), workload/fatigue/commute cards, recent quiz score chart (`/api/dashboard-stats`), and `DelayedQuizPanel` (due / pending / completed / missed). **Does not render candidate session confirmation** |
| Study log `/log` | **Pending auto-captured candidate sessions** (confirm with editable subject/topic/duration or dismiss), manual session capture (duration, optional sleep, optional manual fatigue inputs & self-label), recent confirmed sessions drawer, and quiz-linked flow |
| Study tools `/quiz-setup` | Choose subject/files/topic, generate summary or quiz, save summaries, report inaccurate summaries, select pending score forecast to link, and run the `MeaningCheckerPanel` |
| Quiz `/quiz` | Take MCQ quiz, reveal answers, report individual questions, submit with perceived difficulty, resolve an optional forecast, and optionally schedule a delayed quiz (`QuizCheckPage` is exported in `pages/` for post-quiz summary display, though `/quiz` renders its completion summary inline and `App.jsx` has no route for `QuizCheckPage`) |
| What-if planner `/simulator` | Subject score forecast with 80 % interval, SHAP/linear attributions, forecast recording, and 08:00–22:00 hour sweep; delayed-retention forecast and 1/3/7/14-day interval curve; overall scenario index with configurable weights; forecast-vs-actual ledger and model status badges |
| Analytics `/analytics` | Calls **only `GET /api/quiz-history?limit=all`**; renders subject & quiz-type (`all` / `immediate` / `delayed`) filters, summary KPI cards (total, overall average, immediate average, delayed average, best/latest/trend), Chart.js chronological `Line` chart, 5-bin score distribution `Bar` chart, and attempt history table (up to 30 rows) |
| Timetable `/timetable` | Upload PDF/image, variant choice, weekly grid, editable rows, confirm/replace, term dates (`effective_from`/`to`), manual event CRUD |
| Commute `/commute` | Locations with geocoding, interactive Leaflet map, route ETA, weekday summary with return-departure planning, manual trip records, webhook documentation |
| Settings `/settings` | Profile (`timezone`, `institution`, `semester`), commute opt-in/pause toggles, `HealthConnectionPanel` (mock/Health Connect/Google stub), JSON data export, account deletion modal |

**Design language and typography (verified in `public/index.html` and `src/App.css`):** dark olive/charcoal background (`#11140e`, glass panels `#282b24` at 40 % opacity with blur), muted sage-green (`#bfcd8f` / `#dbe9a9`) and warm sand (`#d7c3b0` / `#f4dfcb`) accents. `index.html` loads `DM Sans`, `DM Serif Display`, `Newsreader`, and `Material Symbols Outlined` from Google Fonts. `App.css` sets base body/control font rules to `'Manrope', sans-serif` (note: `Manrope` is not in the Google Fonts `<link>`, so it falls back to system sans-serif unless installed locally) and base headings to `'Newsreader', serif`, with later stylesheet rules and component overrides using `'DM Serif Display', 'Newsreader', Georgia, serif` for `h1`–`h4`/brand/commute headings and `'DM Sans'` (with `'Manrope'` fallback) for navigation, buttons, and tables. Includes visible focus rings, `@media (prefers-reduced-motion: reduce)` handling, and horizontally scrollable compact navigation below 1080 px.

### 8.18 Privacy and data-subject features

| ID | Requirement | Status |
|---|---|---|
| FR-PRIV-01 | Student can export all personal data as JSON (profile + 15 tables) | `[IMPL]` |
| FR-PRIV-02 | Student can delete the account; files, vectors and rows are removed; session cleared | `[IMPL]` |
| FR-PRIV-03 | Commute tracking is opt-in, pausable, correctable and deletable; raw GPS never stored | `[IMPL]` |
| FR-PRIV-04 | Health connection is explicit; disconnect deletes imports by default | `[IMPL]` |
| FR-PRIV-05 | No mood, stress or diary data is collected anywhere | `[IMPL]` |
| FR-PRIV-06 | PDF text, passages and prompts are sent to Google Gemini; timetable images are sent to Gemini Vision. This is disclosed in documentation, but there is **no in-product consent screen** for it | `[PARTIAL]` |
| FR-PRIV-07 | Pseudonymous identifiers only (no e-mail/name required) | `[IMPL]` |

### 8.19 Demo data and test fixtures

`backend/seed_demo.py` creates a **disposable, clearly labelled synthetic database** (default `backend/demo_cognisync.db`, never the real DB unless `--db` says so): a `demo_student` (`DemoPass123!`) with study sessions, immediate and delayed quizzes, a confirmed timetable and commute/health fixtures, so thresholds and the full pipeline can be exercised without real data. Tests include a seeded-database check (`test_seed_demo.py`).

---

## 9. Full API reference

### 9.1 Conventions and authentication

- **Base URL:** `http://localhost:5000` (CRA dev proxy forwards `/register`, `/login`, `/logout`, and `/api/*` from `:3000`).
- **Authentication:** Flask signed session cookie (`session['user_id']`). Except for `/register`, `/login`, `/logout`, and `/api/me`, every endpoint requires an authenticated session and returns `401 {"error": "Unauthorized"}` otherwise.
- **Content types:** `/register` and `/login` accept `application/x-www-form-urlencoded` / `multipart/form-data` (`request.form`) or JSON; file uploads use `multipart/form-data`; all other endpoints accept JSON.
- **Route count:** 58 Flask route decorators across 57 unique URL rules (30 in `backend/app.py`, 28 across 6 blueprints; 71 HTTP method+path endpoints).

### 9.2 Authentication, profile, and data-subject lifecycle (7 routes)

| Method & Path | Source | Inputs | Success & Key Errors |
|---|---|---|---|
| `POST /register` | `app.py` | `student_id`, `password`, optional `confirm_password` | `200` `{success, message}` (sets session); `400` missing/mismatch/duplicate |
| `POST /login` | `app.py` | `student_id`, `password` | `200` `{success, message}` (upgrades legacy SHA-256 hash); `401` generic invalid credentials |
| `GET, POST /logout` | `app.py` | — | `200` `{success}` (clears session) |
| `GET /api/me` | `app.py` | — | `200` `{authenticated: false}` or `{authenticated: true, id, student_id, timezone, institution, semester, home/college_location, home/college_lat|lng, commute_tracking_opt_in, commute_paused, google_health_connected}` |
| `GET, PUT /api/profile` | `routes_profile.py` | `PUT`: `timezone` (≤64), `institution` (≤160), `semester` (≤80), `home_location`, `college_location` (≤240), `home/college_lat` ∈ [−90,90], `home/college_lng` ∈ [−180,180], `commute_tracking_opt_in`, `commute_paused` | `200` `{profile}` / `{success, profile}`; `400` invalid coords/strings (`google_health_connected` is read-only) |
| `GET /api/export-data` | `routes_profile.py` | — | `200` JSON `{exported_at, format_version, profile, study_sessions, health_records, academic_schedules, academic_events, commute_records, quiz_attempts, quiz_questions, score_predictions, delayed_quiz_schedules, syllabuses, saved_summaries, study_events, candidate_sessions, content_reports, model_registry}` |
| `DELETE /api/account` | `routes_profile.py` | — | `200` `{success, message, cleanup_warnings}` (deletes vectors, files, 15 child tables, user row; clears session) |

### 9.3 Dashboard and quiz history (3 routes)

| Method & Path | Source | Inputs | Success & Key Errors |
|---|---|---|---|
| `GET /api/dashboard-meta` | `app.py` | Query: `window_days` (1–7, default 1), `date` (`YYYY-MM-DD`, today to +13 days) | `200` `{student_id, best_time, log_count, progress_percentage, fatigue_estimate, workload_metrics, commute_status, window_days, view_date, recommended_windows}` (≤4/day); `400` out-of-range date |
| `GET /api/dashboard-stats` | `app.py` | Query: `limit` (`all` or 1–500, default 7) | `200` `{labels[], scores[], attempts[]}` (chronological) |
| `GET /api/quiz-history` | `app.py` | Query: `subject`, `type` (`all`\|`immediate`\|`delayed`), `limit` (`all` or 1–1000) | `200` `{attempts[], history[], total, subjects[]}` (newest-first, includes `stored_question_count`) |

### 9.4 Study workspace, PDF ingestion, summaries, and quizzes (10 routes)

| Method & Path | Source | Inputs | Success & Key Errors |
|---|---|---|---|
| `POST /api/upload-syllabus` | `app.py` | Multipart `file` (`.pdf`) | `202` `{success, job_id, status: "processing", stage}`; `400` missing/non-PDF |
| `GET /api/upload-jobs/<job_id>` | `app.py` | Path `job_id` | `200` `{status, stage, progress, display_name, suggested_subject?, subject?, chunk_count?, error?}`; `404` unknown/unowned |
| `POST /api/upload-jobs/<job_id>/subject` | `app.py` | JSON `{action: "confirm"\|"cancel", subject}` | `200` `{success, action, subject}`; `400` empty subject; `404`; `409` not `awaiting_subject` |
| `GET /api/syllabuses` | `app.py` | — | `200` `{syllabuses: [{filename, display_name, category, subject, subject_slug, folder}]}` (`study_pdf` only) |
| `POST /api/delete-single-syllabus` | `app.py` | JSON `{filename}` | `200` `{success, message, index_cleanup_warning}`; `404`; `409` file locked on disk |
| `POST /api/delete-syllabus` | `app.py` | — | `200` `{success, message, index_cleanup_warning}` (deletes all user `syllabuses`, files, vectors) |
| `POST /api/generate-quiz` | `app.py` | JSON `{topic, subject, selected_files[], quantity (1..20), difficulty (easy\|medium\|hard), description?}` | `200` `{questions[], topic, subject, difficulty, source_count}`; `400`; `422` 0 valid questions; `502`/`503` Gemini |
| `POST /api/summarize-material` | `app.py` | JSON `{selected_files[], topic?, subject}` | `200` `{title, summary, sources[], subject, source_files[]}`; `400`; `422`; `502`/`503` Gemini |
| `GET, POST /api/summaries` | `app.py` | `POST`: `{title, subject, summary, topic?, source_files[]}` | `GET`: `200` `{summaries[]}`; `POST`: `200` `{success, message}`; `400` missing fields |
| `DELETE /api/summaries/<int:summary_id>` | `app.py` | Path `summary_id` | `200` `{success}`; `404` |

### 9.5 Study sessions, activity capture, and content reports (6 routes)

| Method & Path | Source | Inputs | Success & Key Errors |
|---|---|---|---|
| `GET, POST /api/study-sessions` | `app.py` | `POST`: `subject`, `duration_min` (1–600), optional `topic`, `sleep_hours` (0–18), `subject_difficulty` (1–5), manual fatigue inputs & `fatigue_label_code` (0–4) | `GET`: `200` `{sessions[]}` (latest 15); `POST`: `200` `{success, session_id, message}`; `400` validation |
| `POST /api/study-events` | `routes_activity.py` | JSON `{event_type (9 types), subject?, topic?, document_filename?, metadata?, timestamp?, active_seconds/min?, idle_seconds/min?}` | `200` `{success, event_id, candidate_session, created_new_candidate}`; `400` |
| `GET /api/candidate-sessions` | `routes_activity.py` | Query `status` (`pending`\|`confirmed`\|`dismissed`\|`all`, default `pending`) | `200` `{candidate_sessions[], sessions[]}` (latest 30) |
| `POST /api/candidate-sessions/<int:cid>/confirm` | `routes_activity.py` | JSON `{subject, topic?, duration_min (1..600)?, sleep_hours (0..18)?}` | `200` `{success, candidate_id, session_id, subject, topic, duration_min, message}`; `400`; `404`; `409` already processed |
| `POST /api/candidate-sessions/<int:cid>/dismiss` | `routes_activity.py` | Path `cid` | `200` `{success, candidate_id, message}`; `404` |
| `GET, POST /api/content-reports` | `routes_activity.py` | `POST`: `{content_type (summary\|quiz_question\|meaning_check\|other), reason, subject?, topic?, reference_id?, content_excerpt?, details?}` | `GET`: `200` `{reports[]}` (latest 50); `POST`: `201` `{success, report}`; `400` |

### 9.6 Quiz submission, delayed retention, forecasting, and model status (11 route decorators / 10 paths)

| Method & Path | Source | Inputs | Success & Key Errors |
|---|---|---|---|
| `POST /api/submit-quiz-score` | `app.py` | JSON `{score (0..100), total_questions (≥1), topic, difficulty, subject?, study_session_id?, study_session?, score_prediction_id?, perceived_difficulty (1..5)?, schedule_delayed_days (0..90)?, questions[]}` | `200` `{success, quiz_attempt_id, new_score, linked_study_id, subject, saved_questions_count, delayed_schedule_id, delayed_scheduled_for, forecast_feedback, message}`; `400`/`404` |
| `POST /api/predict-instant` | `app.py` | JSON `{subject, study_duration?, study_hour?, subject_difficulty?, feature_snapshot?, record_prediction?}` | `200` score prediction payload (§8.11.3) or `{status: "insufficient_data", ...}`; `400` |
| `POST /api/retention-scenario` | `app.py` | JSON `{study_hour (0..23)?, study_duration (0.25..8)?, subject_difficulty (1..5)?, commute_duration_min (0..600)?, commute_trips_per_day (0..4)?, reference_date?, weights?}` | `200` `{status: "scenario_index"\|"insufficient_data", retention_index, components, weights, contributions, missing_components, commute_rule, score_model_subjects, fatigue_estimate, workload_metrics, study_time_conflict, method, warning, ...}`; `400` |
| `GET /api/score-predictions` | `app.py` | Query `subject?` | `200` `{predictions[] (≤50), metrics: {resolved_count, mae, mean_error}, calibration_minimum}` |
| `GET /api/delayed-quizzes` | `routes_retention.py` | — (auto-expires >14-day overdue pending items to `missed`) | `200` `{schedules[], due[], pending[], completed[], missed[], summary}` |
| `POST /api/delayed-quizzes` | `routes_retention.py` | JSON `{subject, topic, interval_days ∈ {1,3,7,14}, source_quiz_attempt_id?, source_study_session_id?, initial_score?, source_files[]?, scheduled_for?}` | `201` `{success, id, schedule, message}`; `400`/`404` |
| `POST /api/delayed-quizzes/<int:schedule_id>/dismiss` | `routes_retention.py` | JSON `{status?: "dismissed"\|"missed"}` | `200` `{success, schedule}`; `400`/`404`/`409` |
| `POST /api/delayed-quizzes/<int:schedule_id>/generate` | `routes_retention.py` | JSON `{quantity (1..20)?, difficulty?}` | `200` `{schedule_id, subject, topic, difficulty, delay_interval_days, initial_score, source_count, deduplicated_against, questions[]}`; `404`/`409`/`422`/`502`/`503` |
| `POST /api/delayed-quizzes/<int:schedule_id>/submit` | `routes_retention.py` | JSON `{score (0..100), total_questions?, topic?, subject?, difficulty?, perceived_difficulty?, questions[]}` | `200` `{success, quiz_attempt_id, delayed_schedule_id, delayed_score, initial_score, retention_delta, delay_interval_days, schedule}`; `400`/`404`/`409` |
| `POST /api/predict-delayed-retention` | `routes_retention.py` | JSON `{delay_interval_days (0.5..90), subject?, initial_score?, study_duration_hrs?, subject_difficulty?, workload_score?, readiness_score?}` | `200` `{status, score, predicted_retention_score, expected_retention_drop, prediction_interval, feature_attributions, interval_curve, evaluation_metrics, baseline_metrics, registry_run_id, ...}`; `400` |
| `GET /api/model-status` | `routes_retention.py` | Query `subject?` | `200` `{models: {next_quiz_score, delayed_retention, fatigue}, subject_filter, subjects[], recent_runs[] (≤25)}` |

### 9.7 Timetable and academic calendar (7 routes)

| Method & Path | Source | Inputs | Success & Key Errors |
|---|---|---|---|
| `GET, POST /api/academic-events` | `app.py` | `POST`: `{title, subject?, event_type, day_of_week?, event_date?, start_time?, end_time?}` | `GET`: `200` `{events[]}`; `POST`: `200` `{success, event_id, message}`; `400` |
| `PUT, DELETE /api/academic-events/<int:event_id>` | `app.py` | `PUT`: event fields | `200` `{success, message}`; `400` overlap on active schedule; `404` |
| `POST /api/upload-schedule` | `app.py` | Multipart `file` (PDF/PNG/JPG/JPEG/WEBP, ≤25 MB), `category` (`timetable`\|`calendar`), `title?`, `effective_from?`, `effective_to?` | `200` `{success, schedule_id, title, category, filename, variants[], warnings[], message}`; `400`/`413` |
| `GET /api/academic-schedules` | `app.py` | — | `200` `{schedules[] (with events, variants, active_variant), events[]}` |
| `POST /api/academic-schedules/<int:schedule_id>/events` | `app.py` | JSON event fields + `variant?` | `200` `{success, event_id, message}`; `400` overlap; `404` |
| `PUT, DELETE /api/academic-schedules/<int:schedule_id>` | `app.py` | `PUT`: `{title?, effective_from?, effective_to?}` | `200` `{success, message}`; `400`/`404` |
| `POST /api/academic-schedules/<int:schedule_id>/confirm` | `app.py` | JSON `{variant}` | `200` `{success, message}`; `400` missing variant or `{issues[]}` conflicts; `404` |

### 9.8 Commute and routing (7 routes)

| Method & Path | Source | Inputs | Success & Key Errors |
|---|---|---|---|
| `GET, POST /api/commute` | `app.py` | `POST`: `{direction, expected_duration_min (0..480], actual_duration_min (0..480], trip_date?, departure_time?}` | `GET`: `200` `{records[] (≤10)}`; `POST`: `200` `{success, message, deviation_min}`; `400` |
| `GET /api/commute/geocode` | `routes_commute.py` | Query `q` (2–200 chars) | `200` `{query, geocoder, results[]}`; `400`/`429` quota/`502` |
| `GET, POST /api/commute/locations` | `routes_commute.py` | `POST`: `{home_location?, college_location?, home_lat?, home_lng?, college_lat?, college_lng?, commute_tracking_opt_in?, commute_paused?}` | `200` `{locations, provider_info}`; `400` invalid coords |
| `GET /api/commute/weekday-summary` | `routes_commute.py` | — | `200` `{weekdays[] (Mon–Fri classes, first/last times, commute avg/trips), provider_info}` |
| `POST /api/commute/estimate` | `routes_commute.py` | JSON `{direction?, departure_time?, origin/destination lat/lng?}` | `200` `{direction, expected_duration_min, distance_km, provider, traffic_aware, route_metadata, disclaimer}`; `400`/`429`/`502` |
| `POST /api/commute/event` | `routes_commute.py` | JSON `{direction, departure_time?, arrival_time?, actual_duration_min?, expected_duration_min?, trip_date?, confidence (0..1)?, idempotency_key?, fetch_route_estimate?}` | `201` `{success, deduplicated: false, record}` or `200` `{deduplicated: true, record}`; `400`/`403` (`tracking_disabled`/`tracking_paused`)/`429`/`502` |
| `PUT, DELETE /api/commute/<int:record_id>` | `routes_commute.py` | `PUT`: `{trip_date?, direction?, expected_duration_min?, actual_duration_min?, departure_time?, arrival_time?, is_confirmed?}` | `200` `{success, record}` / `{success, deleted_id}`; `400`/`404` |

### 9.9 Wearable and health data sync (5 routes)

| Method & Path | Source | Inputs | Success & Key Errors |
|---|---|---|---|
| `GET /api/health/status` | `routes_health.py` | — | `200` `{connected, provider, connected_at, last_sync_at, last_sync_status, records_count, latest_record_date, providers}` |
| `POST /api/health/connect` | `routes_health.py` | JSON `{provider}` (`mock` \| `health_connect` \| `google`) | `200` `{success, ...status}`; `400` unknown; `403` mock disabled; `409` another connected; `501` `google` |
| `POST /api/health/sync` | `routes_health.py` | JSON `{days (1..90, default 14)}` | `200` `{success, days_requested, records_returned, inserted, updated, ...status}`; `400`/`409` not connected or push provider/`501` |
| `POST /api/health/push` | `routes_health.py` | JSON `{days: [{record_date, steps[], heart_rate[], resting_heart_rate?, sleep_sessions[]}]}` (1–31 days, unique dates, within 90 days) | `200` `{success, inserted, updated, features_computed, ...status}`; `400`/`409` Health Connect not connected |
| `POST /api/health/disconnect` | `routes_health.py` | JSON `{delete_imported?: true\|false}` (default true) | `200` `{success, deleted_records, ...status}` |

### 9.10 Textbook meaning-preservation checker (2 routes)

| Method & Path | Source | Inputs | Success & Key Errors |
|---|---|---|---|
| `POST /api/check-meaning` | `routes_meaning.py` | JSON `{simplified_text, source_passages? OR (subject?, topic?, selected_files[]?)}` | `200` `{advisory_notice, engine_used, nli_available, overall_status, summary_counts, claims[], source_passages_used}`; `400`/`404` |
| `POST /api/revise-simplification` | `routes_meaning.py` | JSON `{simplified_text, topic?, flagged_claims?, source_passages? OR (subject?, selected_files[]?)}` | `200` `{revised_text, changes_summary, original_check, revised_check, source_passages_used, advisory_notice}`; `400`/`502`/`503` |

---

## 10. ML methodology and measured results

> **Scope discipline:** Only two model families in this repository have empirical evaluation artefacts on real datasets: (1) the **offline OULAD next-assessment benchmark** (`score_model/docs/benchmarks/*`) and (2) the **shared wearable fatigue classifier** (`fatigue_model/docs/*`). Per-student CogniSync score and delayed-retention models have **no real CogniSync cohort evaluation** (`[TBD]` until pilot data exists).

### 10.1 Next-quiz score model and offline OULAD benchmark

#### 10.1.1 Production per-student model vs offline OULAD benchmark

The runtime `predict_subject_score` (`backend/models.py`) fits per student and per subject on a 9-feature vector (`SCORE_FEATURES`) once `n ≥ 10` linked immediate attempts exist, selecting among `Ridge`, `RandomForestRegressor`, and (for `n ≥ 15`) `XGBRegressor` using chronological expanding-window MAE. Because no real student cohort exists in the repo, the model family and leakage-free point-in-time feature design were benchmarked offline on the Open University Learning Analytics Dataset (OULAD) in `score_model/src/oulad_benchmark.py`.

#### 10.1.2 OULAD benchmark protocol (`score_model/docs/benchmarks/evaluation_protocol.md`)

- **Rows:** 173,912 raw attempt rows → 171,831 scored, non-banked attempts → **139,204 benchmark rows** after requiring ≥ 1 prior attempt (target mean 75.82, SD 18.81).
- **Prediction instant:** fixed `deadline − 7 days` per target attempt; only strictly earlier submissions (`date_submitted < deadline − 7`) of *other* assessments enter features; target attempt is always excluded.
- **Chronological student-disjoint splits:**
  - **Train (`2013B`, `2013J`):** 70,615 rows, 9,783 students.
  - **Validation (`2014B`):** 30,477 rows, 4,631 students (2,158 overlapping rows dropped to preserve student disjointness).
  - **Test (`2014J`):** 38,112 rows, 6,757 students (4,673 overlapping rows dropped).
- **Excluded inputs:** `final_result`, `vle.csv`, and any mood/stress/fatigue signals. Two variants were run: **core (history + metadata, 36 features)** and **with VLE engagement (`+vle`, 41 features)** adding 5 pre-horizon `studentVle.csv` click features.
- **Uncertainty:** 1,000 student-clustered bootstrap resamples (seed 42) for 95 % CIs; per-assessment-type 80 % split-conformal intervals calibrated on validation (`2014B`).

#### 10.1.3 Measured OULAD test results (`2014J`, n = 38,112 attempts, 6,757 unseen students)

**Core feature set (history + metadata — `oulad_results.json`):**

| Model | MAE (95 % CI) | RMSE (95 % CI) | R² | Bias | Selected hyperparameters (val MAE) |
|---|---|---|---|---|---|
| Historical mean | 12.769 [12.585, 12.976] | 18.431 [18.151, 18.710] | −0.090 | +1.325 | — |
| Last score | 12.979 [12.776, 13.198] | 19.157 [18.839, 19.500] | −0.178 | +0.335 | — |
| Ridge | 11.326 [11.187, 11.469] | 15.528 [15.339, 15.731] | 0.226 | −0.816 | `alpha=0.03` (10.707) |
| Random Forest | 10.162 [10.034, 10.296] | 14.055 [13.886, 14.238] | 0.366 | −0.852 | `n_estimators=300, min_samples_leaf=20` (10.038) |
| **XGBoost** | **9.886** [9.763, 10.004] | **13.610** [13.433, 13.786] | **0.406** | −0.308 | `max_depth=6, best_iteration=160` (10.003) |

- **Pre-registered gate (beat last-score MAE by ≥ 3 %):** **PASS** (+23.83 % reduction for XGBoost: 9.886 vs 12.979).
- **With VLE engagement (`oulad_results_vle.json`):** XGBoost (`max_depth=4, best_iteration=317`) achieves MAE **9.878** [9.753, 10.001], RMSE **13.610** [13.442, 13.780], R² **0.406**, bias −0.475 (+23.89 % vs last score); Random Forest improves slightly from 10.162 to **10.016** [9.892, 10.145]; Ridge from 11.326 to **11.262** [11.128, 11.404].

**80 % split-conformal prediction intervals on `2014J` test (core / no-VLE):**

| Model | Overall coverage (mean width) | CMA (n=13,626) half-width / cov | Exam (n=1,648) half-width / cov | TMA (n=22,838) half-width / cov |
|---|---|---|---|---|
| Historical mean | 77.5 % (32.58) | 20.60 / 87.9 % | 19.00 / 70.9 % | 17.00 / 71.7 % |
| Last score | 83.6 % (36.71) | 21.00 / 85.4 % | 23.00 / 78.7 % | 22.00 / 82.9 % |
| Ridge | 77.0 % (30.24) | 16.73 / 85.8 % | 21.16 / 85.8 % | 15.17 / 71.1 % |
| Random Forest | 77.6 % (28.09) | 14.71 / 86.5 % | 19.56 / 82.7 % | 14.31 / 71.9 % |
| XGBoost | 78.5 % (28.06) | 14.66 / 86.3 % | 20.29 / 84.7 % | 14.32 / 73.4 % |

*(With VLE features, XGBoost overall coverage is 78.5 % at mean width 27.98; TMA coverage rises slightly to 73.6 %.)*
**Distribution-shift note:** `2014J` introduces unseen module `CCC` (n=6,092; XGBoost MAE 10.462) and shifts module `BBB` from many low-weight 2013 items to four weighted TMAs (causing negative R² on `BBB` for all models and under-coverage on TMAs).

### 10.2 Delayed-retention model

- **Implementation:** `models.predict_delayed_retention` fits median-imputed, standardised `Ridge(alpha=1.0)` on 6 features (`DELAYED_RETENTION_FEATURES`) once `n ≥ 6` completed delayed attempts exist, evaluated via chronological expanding window (`t ∈ [max(3, n−40), n)`) against immediate-score and running-delayed-mean baselines.
- **Measured real-student performance:** **`[TBD]`** — not yet evaluated on real student delayed quizzes; verified only via synthetic fixtures in `backend/tests/test_ml_retention.py` and `seed_demo.py`.

### 10.3 Shared wearable fatigue classifier

#### 10.3.1 Dataset and split (`fatigue_model/`)

- **Source:** Zenodo/Evidation daily wearable activity + one-click surveys (`day_activity_features.csv` + `daily_surveys_one_click_responses.csv`).
- **Join rule:** Each survey's `tired_yesterday` response (submitted on `survey_date`) is inner-joined to the participant's wearable day `survey_date − 1 day`. All mood/stress/pain/depression columns are excluded.
- **Engineered dataset:** **5,326 rows**, **16 features** (`fatigue_model/docs/eda/eda_report.txt`), zero missing cells after preprocessing-stage training-median imputation.
- **Target class distribution (5,326 rows total):**

| Code | Label | Total count (%) | Test split count (n = 1,052, 40 participants) |
|---|---|---|---|
| `0` | `not_at_all` | 1,162 (21.8 %) | 226 (21.5 %) |
| `1` | `a_little_bit` | 1,864 (35.0 %) | 366 (34.8 %) |
| `2` | `somewhat` | 1,019 (19.1 %) | 205 (19.5 %) |
| `3` | `quite_a_bit` | 835 (15.7 %) | 167 (15.9 %) |
| `4` | `very_much` | 446 (8.4 %) | 88 (8.4 %) |

- **Split:** `StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)` grouped by `user_id`; first fold held out (**1,052 test rows across 40 unseen participants**; 0 participant overlap).

#### 10.3.2 Measured held-out participant results (`fatigue_model/docs/`)

| Model | Accuracy | Balanced accuracy | Macro precision | Macro recall | Macro F1 | Weighted F1 |
|---|---|---|---|---|---|---|
| Majority-class baseline (`a_little_bit`, class 1) | 34.8 % | 20.0 % | — | — | — | — |
| Logistic Regression (`train_logistic_regression.py`) | 37.4 % | 23.7 % | 20.4 % | 23.7 % | 18.3 % | 26.6 % |
| **Random Forest — unweighted (shipped)** | **35.1 %** | **25.5 %** | **30.6 %** | **25.5 %** | **24.2 %** | **30.6 %** |
| Random Forest — balanced (`class_weight='balanced'`) | 28.8 % | 24.8 % | 24.9 % | 24.8 % | 24.7 % | 28.6 % |

**Per-class performance and confusion matrix for shipped unweighted Random Forest (`random_forest_metrics.json`, n = 1,052):**

| True \ Pred | `0 not_at_all` | `1 a_little_bit` | `2 somewhat` | `3 quite_a_bit` | `4 very_much` | Support | Class F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| `0 not_at_all` | **79** | 96 | 31 | 20 | 0 | 226 | 0.370 |
| `1 a_little_bit` | 64 | **245** | 30 | 25 | 2 | 366 | 0.485 |
| `2 somewhat` | 26 | 133 | **25** | 20 | 1 | 205 | 0.161 |
| `3 quite_a_bit` | 24 | 109 | 14 | **17** | 3 | 167 | 0.132 |
| `4 very_much` | 8 | 62 | 6 | 9 | **3** | 88 | 0.062 |

**Top 5 Gini feature importances (`random_forest_feature_importance.csv`):** `peak_activity_intensity` (0.0784), `sedentary_minutes` (0.0764), `sleep_duration_min` (0.0745), `hr_mean_bpm` (0.0714), `total_steps` (0.0711) — importances are nearly uniform across all 16 features (range 0.0371–0.0784), confirming no strong single physiological predictor of self-reported next-day fatigue in this dataset.

### 10.4 Leakage and conformal verification

- **OULAD leakage suite (`oulad_results.json` / `oulad_results_vle.json`):**
  - Point-in-time audit: **PASS** (0 ordering violations; `target_score_in_features=false`, `final_result_in_frame=false`, 0 infinite values).
  - Independent spot recomputation (100 rows): **PASS** (`max_prior_n_diff=0`, `max_prior_mean_diff=0.0`, `max_prior_last_diff=0.0`).
  - Future-row invariance (60 % future strip, 80,470 comparable rows): **PASS** (`max_numeric_abs_diff=0.0`, `categoricals_identical=true`).
  - Negative controls: target-score probe flagged (R² = 1.0000); future-mean probe flagged (R² = 0.5790 / 0.5821).
- **Conformal interval self-check (`score_model/tests/test_intervals.py`):** Verifies group-wise coverage in (0.78, 0.82) on heteroscedastic synthetic groups (n = 20,000), pooled fallback for rare groups, and [0, 100] clipping.
- **Backend leakage tests (`test_context_builder.py`, `test_ml_retention.py`):** Verify future rows do not alter snapshots, submitted attempts exclude themselves, and chronological expanding-window fits never read future rows.

---

## 11. Frontend specification

### 11.1 Application shell and routing (`frontend-react/src/App.jsx`)

- **Framework:** React 18.2 (`react-scripts` 5.0.1), React Router v6 (`Routes`), axios 1.7 with `withCredentials: true` (`src/api.js`), `AuthContext` polling `GET /api/me` on boot.
- **Public routes:** `/` (`LandingPage`), `/login` (`LoginPage`), `/register` (`RegisterPage`).
- **Protected routes (`AuthGuard`):** `/dashboard` (`DashboardPage`), `/log` (`StudyLogPage`), `/quiz-setup` (`QuizSetupPage`), `/quiz` (`QuizPage`), `/simulator` (`SimulatorPage`), `/analytics` (`AnalyticsPage`), `/timetable` (`TimetablePage`), `/commute` (`CommutePage`), `/settings` (`SettingsPage`). Fallback `*` redirects to `/`. *(Note: `QuizCheckPage.jsx` exists in `pages/` but is not mounted in `App.jsx`; `QuizPage` renders its completion summary directly.)*

### 11.2 Global study activity tracker (`components/StudyActivityTracker.jsx`)

Mounted globally inside `App.jsx` for authenticated users:
- **Tracked routes for background pings:** `['/quiz-setup', '/quiz', '/dashboard']`.
- **Idle & ping timers:** `IDLE_TIMEOUT_MS = 120,000` (2 min), `PING_INTERVAL_MS = 60,000` (60 s), `STUDY_CHECKIN_THRESHOLD_SEC = 180` (3 min), polling tick every 5 s while `document.visibilityState === 'visible'`.
- **Check-in modal flow:** Prompts once per `sessionStorage` (`cognisync_checkin_prompted`) with `'initial'` → `'log'` (logs directly via `POST /api/study-sessions` + `study_check_confirmed` event and schedules a continuation prompt after the chosen duration) → `'continue'` / `'continue_log'`, or logs `study_check_declined` / `study_continuation_declined`.
- **Implementation detail:** The component also calls `GET /api/candidate-sessions` into local state and defines `handleConfirm` / `handleDismiss`, but its JSX renders only the check-in modal overlay and toast pill — active candidate session confirmation UI lives on `StudyLogPage` (`/log`).

### 11.3 Page and component inventory

| File | Responsibility & backend calls |
|---|---|
| `pages/DashboardPage.jsx` | Calls `/api/dashboard-stats`, `/api/dashboard-meta`, `/api/syllabuses`, `/api/summaries`, `/api/model-status`. Displays model status summary, study windows (`today`/`tomorrow`/`week`), context cards, PDF drag-drop upload + job polling + subject confirmation dialog, saved summaries, and `DelayedQuizPanel`. |
| `pages/StudyLogPage.jsx` | Calls `/api/dashboard-meta`, `/api/study-sessions`, `/api/candidate-sessions`, `/api/syllabuses`. Renders pending candidate session confirmation/dismissal, manual study-session & optional sleep/fatigue-input form, session review modal, and link to `/quiz-setup`. |
| `pages/QuizSetupPage.jsx` | Calls `/api/syllabuses`, `/api/score-predictions`, `/api/summarize-material`, `/api/summaries`, `/api/generate-quiz`, `/api/content-reports`. Hosts subject/file selector, summary generator & saver, quiz generator, pending forecast picker, and `MeaningCheckerPanel`. |
| `pages/QuizPage.jsx` | Renders MCQ questions from router `location.state`, answer reveal, per-question reporting (`/api/content-reports`), score submission (`/api/submit-quiz-score` or `/api/delayed-quizzes/<id>/submit`), perceived difficulty, and optional delayed quiz scheduling. |
| `pages/SimulatorPage.jsx` | Calls `/api/dashboard-meta`, `/api/syllabuses`, `/api/quiz-history`, `/api/study-sessions`, `/api/score-predictions`, `/api/predict-instant`, `/api/retention-scenario`, `/api/predict-delayed-retention`, `/api/model-status`. Displays subject score simulator + 80 % interval + SHAP/linear diverging bar chart + 08:00–22:00 Chart.js line sweep, delayed retention simulator + 1/3/7/14-day curve, and overall 4-component scenario index with weight controls. |
| `pages/AnalyticsPage.jsx` | Calls **only `/api/quiz-history?limit=all`**. Displays KPI cards, subject & immediate/delayed filters, Chart.js chronological `Line` chart, 5-bin score `Bar` chart, and latest-30 attempt table. |
| `pages/TimetablePage.jsx` | Calls `/api/academic-schedules`, `/api/upload-schedule`, `/api/academic-schedules/<id>/confirm|events`, `/api/academic-events/<id>`. Weekly timetable grid, draft variant selector, inline row editor with conflict feedback, term date range, manual event creation. |
| `pages/CommutePage.jsx` | Calls `/api/commute/*`, `/api/commute`. Interactive Leaflet map (home/college pins + route line), Photon/Nominatim/TomTom geocoding search, ETA estimator, Mon–Fri return-departure planner, trip history CRUD, webhook snippet. |
| `pages/SettingsPage.jsx` | Calls `/api/profile`, `/api/export-data`, `/api/account`. Profile/timezone/privacy toggles, `HealthConnectionPanel`, JSON export download, account deletion confirmation modal. |
| `components/DelayedQuizPanel.jsx` | Lists due/pending/completed/missed delayed quizzes (`/api/delayed-quizzes`), schedules new checks, generates de-duplicated quizzes (`/generate`), dismisses items. |
| `components/HealthConnectionPanel.jsx` | Displays provider status (`mock`, `health_connect`, `google` 501 notice), connect/sync/disconnect controls, and feature coverage. |
| `components/MeaningCheckerPanel.jsx` | Calls `/api/check-meaning` and `/api/revise-simplification`; displays advisory notice, claim-level badges (`supported`, `contradicted`, `insufficiently_supported`), rule flags, source evidence, and content reporting. |
| `components/Navbar.jsx`, `AuthGuard.jsx`, `LoadingSpinner.jsx`, `NoiseOverlay.jsx` | Responsive top nav (horizontal scroll < 1,080 px), route protection, loading indicator, subtle grain overlay. |

---

## 12. Test inventory

### 12.1 Backend test suite (`backend/tests/`, 15 modules, 66 test cases)

| Module | Cases | What it verifies |
|---|---:|---|
| `test_activity_reports.py` | 2 | Event stream ingestion, 20-min gap & subject-conflict sessionisation, confirm/dismiss, content reports CRUD |
| `test_auth_profile.py` | 6 | Werkzeug hashing, legacy SHA-256 auto-upgrade, cross-user isolation, profile/export/account deletion, in-place SQLite migrations, vector cleanup failure tolerance |
| `test_commute_meaning.py` | 5 | Photon + Nominatim fallback geocoding, OSRM & TomTom ETA + key redaction, commute webhook opt-in/pause/idempotency/CRUD, deterministic meaning checker rules, check + revise endpoints |
| `test_context_builder.py` | 5 | Point-in-time `as_of` filtering, immediate same-subject filtering, future-row invariance, profile timezone `study_hour`, self-exclusion at submission, 3-day health / 14-day commute staleness |
| `test_forecast_closure.py` | 1 | Forecast resolved at most once, `prediction_error` direction, `scenario_snapshot` audit |
| `test_health_connect.py` | 9 | Raw Health Connect → 16-feature derivation (`5` parametrized invalid payloads + full-day, missing-stays-null, push lifecycle, pull-provider rejection) |
| `test_health_sync.py` | 6 | Mock gated by env, `google` returns 501, auth required, idempotent sync & NULL preservation, days validation, disconnect cleanup & isolation, profile cannot spoof connection |
| `test_ml_retention.py` | 5 | Score baselines/intervals/attributions/legacy snapshot, chronological leakage protection, calibration parity between `/api/predict-instant` and `/api/retention-scenario`, delayed retention workflow & `model_registry`, quiz submission persistence |
| `test_retention_index.py` | 9 | Equal weights & normalisation (`6` parametrized invalid weight cases), missing component explanations, per-trip commute rule, full index calculation on demo DB (**skips if fatigue `.joblib` is missing**) |
| `test_retraining.py` | 4 | `SCORE_MIN_SAMPLES` threshold (`9/10/11` parametrized), failed fit registration & recovery |
| `test_seed_demo.py` | 1 | CLI demo seeder & end-to-end API exercise on seeded DB (**fails on a fresh clone if fatigue `.joblib` is missing** because it asserts `fatigue_estimate.status == "prediction"`) |
| `test_study_windows.py` | 4 | Commute blocking around first/last class, day isolation, `window_days` & future `date` validation |
| `test_timetable_bugs.py` | 3 | Sunday (`day_of_week=6`) classes & manual events, overlap rejection on active schedule, retention scenario weekday/date conflict filtering |
| `test_upload_subject.py` | 3 | Background PDF upload + student subject rename, cancellation cleanup, indexing failure compensating cleanup |
| `test_vector_store.py` | 3 | User-scoped ChromaDB indexing/retrieval/per-file delete, embedding dimension mismatch rejection, separate collection per `(model, dims)` (**skipped via `importorskip("chromadb")` if `chromadb` is absent**) |

### 12.2 Standalone ML verification

- `score_model/tests/test_intervals.py`: Deterministic synthetic check of split-conformal half-widths, group fallback, empirical 80 % coverage, and [0, 100] clipping.
- `score_model/src/pipeline.py::run_leakage_suite`: Executed inside `oulad_benchmark.py` (audit, 100-row spot check, future-row invariance, student disjointness, target-score & future-mean negative probes).

---

## 13. Non-functional requirements

### 13.1 Performance and scalability

| Aspect | Current state | Target / consideration |
|---|---|---|
| Per-request model fitting | `predict_subject_score` refits up to 3 candidates across ≤40 chronological windows on *every* prediction request; `/api/retention-scenario` loops across all eligible subjects | Acceptable for single-user local histories (tens of rows); latency scales as $O(\text{subjects} \times \min(n, 40) \times \text{fit\_cost})$ for large histories |
| Embedding batching | Batches of 64 chunks to Gemini API; PDFs capped at 50 pages | Bounded upload latency per document |
| Timetable extraction | Up to 12 PDF pages rendered to PNG for Gemini Vision | Files capped at 25 MB |
| Database concurrency | SQLite per-request connection without WAL mode or connection pooling | Single-user local prototype; concurrent writes can encounter `SQLITE_BUSY` |

### 13.2 Security and deployment hardening

| Control | As-built state | Risk & required hardening before deployment |
|---|---|---|
| Flask debug server | `app.run(host='0.0.0.0', port=5000, debug=True)` | **Critical:** exposes Werkzeug debugger on all interfaces; disable `debug=True`, bind `127.0.0.1` or serve behind Gunicorn/Waitress + TLS reverse proxy |
| Session secret key | Falls back to literal `'local-development-key-change-before-deployment'` | **High:** forged session cookies if `COGNISYNC_SECRET_KEY` is unset; fail-closed on startup in production |
| Cookie flags | `HttpOnly=True`, `SameSite=Lax`, `Secure=False` | Set `Secure=True` under HTTPS |
| CSRF & brute-force protection | **Absent** (no CSRF token validation; no rate limit on `/login` or `/register`) | Add CSRF protection for cookie-authenticated state-changing routes and login rate limiting |
| Password policy | No minimum length or complexity enforcement | Enforce minimum password length (e.g., ≥ 8 chars) |
| Path traversal & secret redaction | **Implemented:** `os.path.commonpath` upload guard; TomTom key redacted from routing errors | Maintain in all future file/provider routes |
| SQLite FK integrity | Foreign keys declared in DDL, `PRAGMA foreign_keys` not enabled | Enable `PRAGMA foreign_keys = ON` per connection |

### 13.3 Reliability and fault tolerance

- **In-memory upload jobs (`upload_jobs`):** Background thread state and `threading.Event` objects live in process memory only; server restart loses active jobs and leaves staging PDFs orphaned.
- **External API degradation:** Gemini errors return structured 502/503 responses; `/api/check-meaning` falls back to TF-IDF + deterministic rules when embeddings or local DeBERTa NLI weights are unavailable; routing calls are bounded by `_QuotaGuard` (30/min, 500/day, 8 s timeout).
- **Atomic transactions & cleanup:** `submit-quiz-score` executes in one SQLite transaction; PDF indexing failures execute compensating cleanup of files, DB rows, and ChromaDB vectors.

### 13.4 Privacy and data governance

- **Data minimisation:** Pseudonymous `student_id` only; no email, real name, mood, stress, or raw GPS traces stored.
- **User agency:** Opt-in/pause for commute tracking; explicit connect/disconnect (with record deletion) for wearables; full JSON export; cascading account + vector deletion.
- **External data disclosure gap:** PDFs and timetable images are transmitted to Google Gemini without an in-UI pre-upload consent banner (documented in `README.md`/`CogniSync_PRD_v1.2.md` only).

### 13.5 Maintainability and observability

- **Dependency hygiene:** `SQLAlchemy>=2.0.0` in `requirements.txt` is unused (`sqlite3` is used directly).
- **Model governance:** `model_registry` logs every score/delayed prediction run, metrics, baselines, and versions (`score-model-v2`, `delayed-retention-v1`), though without artefact persistence or pruning.

---

## 14. Limitations and technical debt

| ID | Category | Limitation / Technical Debt | Impact |
|---|---|---|---|
| **LIM-01** | ML / Empirical | **No real CogniSync student data.** Per-student score models, delayed-retention models, conformal intervals, bias calibration, and the retention scenario index have never been evaluated on real students. | Paper cannot claim real-student predictive accuracy or learning gains. |
| **LIM-02** | ML / Fatigue | **Weak shared fatigue model.** On 1,052 held-out rows (40 unseen participants), accuracy is 35.1 % (vs ≈34.8 % majority baseline) and balanced accuracy is 25.5 % (vs 20 % chance). When only manual sleep is entered, 15/16 features are median-imputed. | Downstream `readiness_score` (in `SCORE_FEATURES`, `DELAYED_RETENTION_FEATURES`, and the scenario index) carries weak signal. |
| **LIM-03** | ML / Unwired | **Per-student fatigue personalisation is unwired.** `models.predict_personal_fatigue` exists and `StudyLogPage` collects `fatigue_label_code`, `total_steps`, and `sedentary_minutes`, but no route calls `predict_personal_fatigue`. | Self-reported fatigue labels are stored in `study_sessions` without driving any inference. |
| **LIM-04** | ML / Composite | **Double-counting in retention scenario index.** `workload_score` and `commute_deviation` enter the per-subject score forecasts (`score_model_context`) and also enter directly via `timetable_availability` and `commute_time_availability`. | Uncalibrated weighting; explicitly disclaimed in the API `method` string. |
| **LIM-05** | ML / Semantics | **Delayed-retention train/serve mismatch.** Training snapshots record `workload_score` and `readiness_score` at the *delayed test submission* timestamp, whereas `/api/predict-delayed-retention` defaults them to *current* values at forecast time. | Feature attributions for workload/readiness at future horizons should be interpreted cautiously. |
| **LIM-06** | ML / Unvalidated | **Deterministic & heuristic modules lack validation.** Workload weights (8 / 20 / 12), meaning-checker precision/recall, and Gemini Vision timetable extraction accuracy have not been evaluated against human ground truth. | Must be reported as unvalidated heuristics/prototypes. |
| **LIM-07** | Backend / API | **Delayed-quiz interval mismatch.** `POST /api/delayed-quizzes` restricts `interval_days` to `{1, 3, 7, 14}`, whereas `POST /api/submit-quiz-score` accepts any `schedule_delayed_days ∈ (0, 90]`. | Inconsistent API constraints across two scheduling entry points. |
| **LIM-08** | Backend / Time | **UTC vs server-local date boundaries.** `as_of` and `created_at` are UTC strings (`YYYY-MM-DD HH:MM:SS`), while `calculate_workload_metrics`, `dashboard_meta`, `retention_scenario`, `health_sync`, and `DashboardPage.planParams` use local `date.today()` / browser `Date`. | Off-by-one-day boundary drift can occur near midnight UTC in non-UTC timezones. |
| **LIM-09** | Backend / State | **In-memory upload jobs & dev server.** `upload_jobs` and `_QUOTA_GUARD` live in process memory; `app.py` runs Flask `debug=True` on `0.0.0.0` with a fallback development `SECRET_KEY`, no CSRF, and no login throttling. | Unsuitable for multi-worker or public deployment without hardening (§13.2). |
| **LIM-10** | Backend / Concurrency | **On-request refitting & SQLite defaults.** Models refit on every forecast request; `PRAGMA foreign_keys` is not enabled; `SQLAlchemy` is in `requirements.txt` but unused. | Request latency grows with history; orphaned references are prevented only by application logic. |
| **LIM-11** | Frontend | **Minor UI/font inconsistencies.** `App.css` references `Manrope` without loading it in `index.html`; `StudyActivityTracker` polls candidate sessions into unused local state while confirmation happens on `/log`; `QuizCheckPage.jsx` is unrouted. | Visual fallback to system sans-serif; minor dead frontend code. |
| **LIM-12** | Integrations | **Absent companion & cloud health.** Android companion app (Health Connect push + geofence commute), Google Health OAuth/pull (`501`), and effectiveness-ranked study windows remain unbuilt. | Hardware/mobile telemetry flows are tested only via API mocks and contracts. |

---

## 15. Roadmap

### 15.1 Near-term (hardening and closing existing gaps)

1. **Productionise Flask & auth:** Require `COGNISYNC_SECRET_KEY` in non-dev environments, remove `debug=True`, add CSRF protection and login rate limiting, enable `PRAGMA foreign_keys = ON` and SQLite WAL mode, and remove unused `SQLAlchemy` from `requirements.txt` (or adopt it).
2. **Persist upload job state & align intervals:** Move `upload_jobs` state to SQLite so server restarts do not orphan uploads; unify delayed-quiz interval validation across `/api/delayed-quizzes` and `/api/submit-quiz-score`; validate IANA timezones in `/api/profile` via `zoneinfo.available_timezones()`.
3. **Wire or gate personal fatigue calibration:** Either expose `models.predict_personal_fatigue` behind a dedicated evaluation/status path once a student logs ≥ 10 complete labelled observations, or document clearly that fatigue labels are data-collection-only.
4. **In-product Gemini consent:** Add an explicit disclosure/consent notice before transmitting PDFs or timetable images to Gemini APIs.

### 15.2 Medium-term (companion apps and empirical validation)

5. **Consented pilot study:** Collect longitudinal CogniSync data (study logs, immediate/delayed quizzes, timetables, optional wearables/commute) under ethics/consent review and populate all `[TBD]` cohort metrics in `evaluation_protocol.md`.
6. **Android companion app:** Build the Health Connect reader pushing to `/api/health/push` and the background geofence client posting derived trips to `/api/commute/event`.
7. **Google Health API integration:** Complete OAuth/scope PoC and implement the `google` branch in `health_provider.py`.
8. **Benchmark meaning checker & timetable parser:** Evaluate `meaning_checker.py` (rule-only vs DeBERTa NLI) on human-annotated simplification pairs, and benchmark `schedule_engine.py` across diverse university timetable formats.

### 15.3 Long-term (model improvements)

9. **Replace or redesign readiness signal:** Investigate whether longitudinal within-student wearable deltas or self-reported energy baselines outperform the 5-class cross-sectional fatigue model; retrain or remove readiness if H4 confirms zero gain.
10. **Calibrate/replace composite retention index:** Fit a unified empirical model once sufficient delayed-quiz outcomes mature, eliminating the workload/commute double-counting.
11. **Effectiveness-ranked study-window recommender:** Implement and evaluate the ranking model drafted in `score_model/docs/plans/recommender_plan.md` against time-of-day and soonest-free-slot baselines.

---

## 16. Research claims register

This register states explicitly what a technical report, thesis, or research paper derived from this repository **can** and **cannot** claim as of commit `b60affd`.

| Topic | What CAN be claimed (with evidence) | What CANNOT be claimed |
|---|---|---|
| **Architecture & system** | CogniSync implements an end-to-end local full-stack study workspace (React 18, Flask, 16-table SQLite, 58 route decorators, ChromaDB RAG, Gemini Vision timetable parser, canonical point-in-time `context_builder`). | Cannot claim production scalability, multi-tenant hardening, or live Android/Google Health end-to-end operation. |
| **Point-in-time & leakage control** | Training and serving share `context_builder.build_score_context`, freezing `feature_snapshot` at submission time; automated backend tests and the OULAD leakage suite (0 violations, 0.0 diff on spot recomputation and 80,470-row future-invariance check, negative probes flagged) verify zero temporal leakage. | Cannot claim immunity to upstream timestamp-timezone edge cases near UTC midnight without timezone-aware date alignment. |
| **Next-quiz score model** | On the offline OULAD benchmark (`n = 38,112` test attempts, 6,757 unseen students), leakage-free XGBoost achieves MAE 9.886 [9.763, 10.004] vs 12.979 for last-score (+23.8 % reduction), passing the ≥ 3 % gate; split-conformal 80 % intervals achieve 78.5 % overall test coverage. In CogniSync, per-student expanding-window model selection, 80 % conformal intervals, SHAP/fallback attributions, and residual bias calibration are implemented and unit-tested. | **Cannot claim** that OULAD accuracy transfers to CogniSync students, **cannot claim** any real-student CogniSync MAE/RMSE/coverage, and **cannot claim** causal effects from SHAP attributions. |
| **Delayed-retention model** | Scheduling, de-duplicated delayed question generation (Jaccard ≥ 0.78 filter), delayed attempt persistence, and per-student `Ridge` forecasting (`n ≥ 6`) with 1/3/7/14-day curves are implemented and exercised on synthetic data. | **Cannot claim** empirical retention-prediction accuracy or superiority over immediate-score/mean baselines on real learners. |
| **Fatigue / readiness model** | A 16-feature Random Forest trained on 5,326 wearable+survey rows achieves 35.1 % accuracy and 25.5 % balanced accuracy across 40 held-out participants (1,052 rows), and is surfaced with explicit coverage reporting and an experimental flag. | **Cannot claim** accurate or clinically valid fatigue detection; accuracy is nearly indistinguishable from the 34.8 % majority-class baseline. |
| **Retention scenario index** | Provides a transparent, configurable 4-component composite (`0–100`) that withholds output when components are missing and explicitly flags workload/commute double-counting. | **Cannot claim** that the index is a trained delayed-retention predictor or that counterfactual changes causally improve retention. |
| **Meaning checker & timetable extraction** | Rule-plus-NLI meaning checking (`meaning_checker.py`) and multimodal timetable extraction (`schedule_engine.py`) are implemented with deterministic unit tests for rules/fallbacks/conflicts. | **Cannot claim** precision/recall, F1, or extraction accuracy benchmarks without human-labelled evaluation datasets. |
| **Privacy & exclusions** | Schema, APIs, and ML pipelines collect no mood, stress, or raw GPS traces, and implement JSON export and cascading account/vector deletion. | Cannot claim formal HIPAA/GDPR/FERPA compliance audit or in-UI consent for Gemini API data transmission. |

---

## 17. Documentation vs code reconciliation

During code inspection, significant drift was observed between legacy documentation (`README.md`, `HANDOFF.md`, `CogniSync_PRD_v1.2.md`) and the actual repository implementation at commit `b60affd`:

| Capability / Detail | What legacy docs (`README.md` / `HANDOFF.md` / `PRD v1.2`) state | What the code actually implements |
|---|---|---|
| **Score model family** | `README.md` & `HANDOFF.md` describe a "Ridge regression model". | `models.predict_subject_score` (`score-model-v2`) selects chronologically among **Ridge, RandomForestRegressor, and (for n ≥ 15) XGBRegressor**, with 80 % conformal intervals and SHAP/fallback attributions. |
| **Delayed-retention workflow & model** | `HANDOFF.md` §2 states the app "does not have a complete delayed-quiz collection/training/evaluation workflow". | Fully implemented in `routes_retention.py` and `models.predict_delayed_retention` (`delayed-retention-v1`), including de-duplicated generation and 1/3/7/14-day curves. |
| **Meaning-preservation checker** | `CogniSync_PRD_v1.2.md` lists it as planned/specified; `HANDOFF.md` omits it. | Implemented in `meaning_checker.py` (1,081 lines), `routes_meaning.py`, and `MeaningCheckerPanel.jsx` with 4 deterministic rule families + optional DeBERTa-v3 NLI + Gemini revision. |
| **Commute routing provider** | `HANDOFF.md` & `PRD v1.2` specify Google Maps Routes API and say `/api/commute` only stores client durations. | Implemented zero-key **Photon + Nominatim** geocoding and **OSRM** routing (plus optional **TomTom** live traffic), webhook `/api/commute/event`, quota guard, and Leaflet map (`routes_commute.py`, `routing_provider.py`, `CommutePage.jsx`). Google Maps is not used. |
| **Wearable / Health Connect sync** | `README.md` says "Wearable/Google Health sync is not connected." | `routes_health.py`, `health_provider.py`, and `health_features.py` implement `mock` (dev-gated) and **Android Health Connect push** (`/api/health/push` with server-side 16-feature derivation); only the `google` provider returns `501` and the Android app itself is absent. |
| **In-app activity capture** | `HANDOFF.md` §3 implies manual logging only. | `StudyActivityTracker.jsx` + `routes_activity.py` implement 9 event types, 20-minute gap sessionisation, and candidate session confirmation on `StudyLogPage`. |
| **Frontend fonts & Analytics** | `HANDOFF.md` mentions DM Sans + DM Serif Display UI pass. | `App.css` mixes `Newsreader`, `DM Serif Display`, `DM Sans`, and `Manrope` (unlinked in `index.html`); `AnalyticsPage.jsx` queries only `/api/quiz-history`. |
| **Fatigue personalisation** | `HANDOFF.md` says not implemented. | `models.predict_personal_fatigue` exists and `StudyLogPage` collects inputs, but **no route invokes it**. |
| **ORM (`SQLAlchemy`)** | Listed in `requirements.txt`. | Never imported; all DB operations use raw `sqlite3`. |

---

## Appendix A: Feature dictionaries, mathematical formulas, and constants

### A.1 Score and delayed-retention feature dictionaries

**Next-quiz score model (`SCORE_FEATURES`, `score_v2`, 9 features, ordered):**

| # | Feature | Type / Range | Source & Missingness |
|---|---|---|---|
| 1 | `study_duration_hrs` | float ∈ (0, 10] | Linked/latest `study_sessions.duration_min / 60`; **required** |
| 2 | `study_hour` | int ∈ [0, 23] | Profile-timezone local hour of session start (or `as_of`); **required** |
| 3 | `subject_difficulty` | float ∈ [1, 5] | Quiz difficulty (`easy=1, medium=3, hard=5`) or session difficulty or `3.0`; **required** |
| 4 | `sleep_hours` | float ∈ [0, 18] \| `NaN` | Linked session manual `sleep_hours`; optional |
| 5 | `readiness_score` | float ∈ {0, 25, 50, 75, 100} \| `NaN` | `100·(4 − fatigue_code)/4` from latest wearable/manual sleep ≤ 3 days before `as_of` |
| 6 | `workload_score` | float ∈ [0, 100] | Deterministic schedule workload on `as_of` date |
| 7 | `commute_deviation` | float (min) \| `NaN` | Latest confirmed `actual − expected` ≤ `as_of` within 14 days |
| 8 | `prior_subject_score` | float ∈ [0, 100] \| `NaN` | Mean score of prior immediate attempts for same user & subject with `created_at ≤ as_of` |
| 9 | `prior_perceived_difficulty` | float ∈ [1, 5] \| `NaN` | Mean `perceived_difficulty` of those prior attempts |

**Delayed-retention model (`DELAYED_RETENTION_FEATURES`, `delayed_v1`, 6 features, ordered):**
1. `initial_score` (float ∈ [0, 100]; **required**)
2. `delay_interval_days` (float ∈ [0.5, 90]; **required**)
3. `study_duration_hrs` (from snapshot; forecast defaults to latest session or `1.5`)
4. `subject_difficulty` (from snapshot; forecast defaults to `3.0`)
5. `workload_score` (from snapshot at delayed submission; forecast defaults to today's workload)
6. `readiness_score` (from snapshot at delayed submission; forecast defaults to current readiness)

### A.2 Wearable fatigue classifier features (`FATIGUE_FEATURES`, 16 features)

From `fatigue_model/docs/engineered_feature.md` and `fatigue_model/docs/eda/eda_report.txt` (n = 5,326):

| # | Feature | Unit / Range | Training source definition | Dataset Mean ± SD (Median) |
|---|---|---|---|---|
| 1 | `sleep_duration_min` | min | `sleep__total_asleep_minutes` | 423.6 ± 114.7 (432.0) |
| 2 | `sleep_efficiency_pct` | % [0–100] | `sleep__main_efficiency` (`asleep / in_bed × 100`) | 89.4 ± 12.7 (94.0) |
| 3 | `sleep_fragmentation_index` | ratio [0–1] | `really_awake / (total_asleep + really_awake)` | 0.013 ± 0.017 (0.009) |
| 4 | `sleep_onset_latency_min` | min | `sleep__loop_main_until_sleep_minutes` | 3.1 ± 5.5 (2.0) |
| 5 | `total_steps` | steps | `steps__sum` | 8,663 ± 6,090 (7,184.5) |
| 6 | `active_minutes` | min | `light_activity + mvpa` (≥ 50 steps/min) | 58.7 ± 49.5 (41.0) |
| 7 | `mvpa_minutes` | min | `steps__mvpa__sum` (> 100 steps/min) | 23.5 ± 32.1 (13.0) |
| 8 | `sedentary_minutes` | min | `steps__sedentary__sum` (< 50 steps/min while worn) | 210.9 ± 90.2 (202.0) |
| 9 | `peak_activity_intensity` | steps / 30 min | `steps__max_rolling_30` | 1,670.6 ± 1,206.8 (1,201.5) |
| 10 | `resting_hr_bpm` | bpm | `heart_rate__resting_heart_rate` | 66.8 ± 7.8 (66.0) |
| 11 | `hr_mean_bpm` | bpm | `heart_rate__mean` (minutes with HR > 0) | 77.0 ± 8.8 (76.3) |
| 12 | `hr_range_bpm` | bpm | `perc_95th − perc_5th` | 40.5 ± 11.9 (41.0) |
| 13 | `hr_elevation_ratio` | ratio | `hr_mean_bpm / resting_hr_bpm` | 1.155 ± 0.073 (1.156) |
| 14 | `hr_high_intensity_frac` | fraction [0–1] | Share of HR minutes > `1.5 × resting_hr_bpm` | 0.066 ± 0.065 (0.048) |
| 15 | `hr_temporal_consistency` | correlation [−1, 1] | `heart_rate__autocorr10min` | 0.677 ± 0.134 (0.698) |
| 16 | `fitbit_wear_fraction` | fraction [0–1] | `active_fitbit__sum / 1440` | 0.905 ± 0.173 (0.984) |

### A.3 Health Connect server-side derivation formulas (`backend/health_features.py`)

- **Day & missingness rule:** `MINUTES_PER_DAY = 1440`. Minutes are bucketed in each timestamp's local offset; sleep belongs to the date it ends. Any unsupported metric is `None` (`NULL`), never `0`.
- **Steps (`_steps_features`):**
  - `total_steps` = sum of `steps[].count` (each ∈ [0, 100000]) starting on `record_date`.
  - Per-minute intensity is computed **only if every interval ≤ `MAX_STEP_INTERVAL_MIN = 5` min** (steps spread uniformly per minute):
    - `SEDENTARY_MAX_SPM = 50`, `LIGHT_MAX_SPM = 100`.
    - `mvpa_minutes` = count of minutes with `steps/min > 100`.
    - `active_minutes` = count of minutes with `steps/min ≥ 50`.
    - `sedentary_minutes` = count of worn minutes with `steps/min < 50`.
    - `peak_activity_intensity` = $\max(\text{per\_minute} * \mathbf{1}_{30})$ (valid 30-minute rolling sum).
- **Heart rate (`_hr_features`):**
  - `resting_hr_bpm` = direct `resting_heart_rate` ∈ [25, 150] (else `None`).
  - Samples (`bpm ∈ [25, 250]`) are averaged per minute. Requires **`has_hr.sum() ≥ MIN_HR_MINUTES = 60`**; otherwise all derived HR features stay `None`.
  - `hr_mean_bpm` = mean of populated minute HRs; `hr_range_bpm` = $P_{95} - P_5$.
  - If `resting_hr_bpm` present: `hr_elevation_ratio = hr_mean_bpm / resting`, `hr_high_intensity_frac = mean(minute_hr > 1.5 * resting)`.
  - `hr_temporal_consistency` = Pearson correlation between `minute_hr[:-10]` and `minute_hr[10:]` over pairs where both minutes have HR (requires ≥ 60 valid pairs and non-zero std).
- **Sleep (`_sleep_features`):**
  - Allowed stages: `ASLEEP_STAGES = {light, deep, rem, sleeping}`, `AWAKE_STAGES = {awake, awake_in_bed}`, plus `{out_of_bed, unknown}`.
  - Without stage breakdowns across sessions: only `sleep_duration_min` (sum of session lengths) is returned.
  - With stages: `sleep_duration_min` = total asleep minutes; `sleep_fragmentation_index = awake / (asleep + awake)`; on the longest (`main`) session, `in_bed = length - out_of_bed_min`, `sleep_efficiency_pct = 100 * main_asleep / in_bed`, and `sleep_onset_latency_min = max(0, (first_sleep_start - session_start))`.
- **Wear fraction:** `fitbit_wear_fraction = worn_minutes / 1440`, where `worn_minutes` is the union of minutes with any HR sample or step interval.

### A.4 Mathematical formulas (models, intervals, workload, scenario index)

1. **Bias-corrected score prediction:**
   $$\hat{y}_{\text{corr}} = \operatorname{clip}_{[0,100]}\!\left(\hat{y}_{\text{raw}} + b\right), \quad b = \begin{cases} -\frac{1}{k}\sum_{i=1}^{k}(\hat{y}_i - y_i), & k \ge 5 \\ 0, & k < 5 \end{cases}$$
   where $k$ is the count of resolved `score_predictions` for the same student and subject.
2. **80 % split-conformal prediction interval (`_conformal_prediction_interval`):**
   Given $m$ chronological out-of-sample absolute residuals $\{|r_t|\}_{t=1}^m$ of the selected model and nominal coverage $\alpha_{\text{cov}} = 0.80$:
   $$q = \min\!\left(1.0,\; \frac{\lceil (m + 1)\cdot 0.80 \rceil}{m}\right), \quad w = \text{Quantile}_{q,\text{ method="higher"}}(|r_1|, \dots, |r_m|)$$
   $$\text{PI}_{80} = \left[\max(0,\, \hat{y} - w),\; \min(100,\, \hat{y} + w)\right]$$
3. **Workload score (`calculate_workload_metrics`):**
   Let $H_{\text{class}}$ be the union duration (hours) of active confirmed `class` intervals on `reference_date`, $E_7$ the count of confirmed exam/assessment events in $[d, d+6]$, and $D_7$ the count of confirmed deadline/project events in $[d, d+6]$:
   $$\text{workload\_score} = \min\!\left(100,\; 8 H_{\text{class}} + 20 E_7 + 12 D_7\right)$$
   $$\text{scheduled\_free\_hours\_day} = \max\!\left(0,\; 16 - H_{\text{class}} - \frac{\text{commute\_min}}{60}\right)$$
4. **Overall retention scenario index (`/api/retention-scenario`):**
   $$S = \frac{1}{|J|}\sum_{j \in J} \hat{y}_j, \quad R = 100 \cdot \frac{4 - c_{\text{fatigue}}}{4}, \quad T = \max(0, 100 - \text{workload\_score}), \quad C = 100 \cdot \frac{\max(0, 16 - H_{\text{class}} - \frac{k_{\text{trips}} \cdot d_{\text{oneway}}}{60})}{16}$$
   $$I = w_S S + w_R R + w_T T + w_C C \quad \left(\sum w_i = 1,\; w_i \ge 0,\; \text{default } w_i = 0.25\right)$$
   Withheld (`null`) unless all four components $(S, R, T, C)$ are defined.

### A.5 Meaning-preservation checker constants and OULAD feature summary

- **Meaning checker (`meaning_checker.py`):**
  - Alignment blend: $\text{sim}_{\text{comb}} = 0.72 \cdot \text{TF-IDF}_{\text{1-2gram}} + 0.28 \cdot \text{stem\_overlap}$; minimum alignment `0.06` (below → `insufficiently_supported`).
  - Secondary evidence sentence kept only if rank = 0 or ($\text{sim}_{\text{comb}} \ge 0.14$ and $\text{sim}_{\text{comb}} \ge 0.55 \cdot \text{best}$).
  - Numeric closeness tolerance: $|a - b| \le \max(10^{-6}, 10^{-4}\max(|a|, |b|))$.
  - Deterministic fallback `supported` gate (when NLI unavailable): $(\text{sim}_{\text{comb}} \ge 0.28 \land \text{overlap} \ge 0.45) \lor (\text{overlap} \ge 0.62 \land \text{sim}_{\text{comb}} \ge 0.20)$.
  - Override rules: any `contradiction` flag forces `contradicted` with $\text{confidence} \ge 0.88$; any `warning` flag downgrades `supported` to `insufficiently_supported` (confidence clamped to $[0.68, 0.84]$).
  - NLI defaults: `cross-encoder/nli-deberta-v3-small` (fallback `MoritzLaurer/DeBERTa-v3-small-mnli-fever-docnli-ling-2c`), `max_length=512`, local-cache-only unless `MEANING_NLI_ALLOW_DOWNLOAD=1`.
- **OULAD offline benchmark features (`score_model/src/pipeline.py`, 36 core + 5 VLE = 41):**
  - *Same-module prior history (15):* `prior_n`, `prior_mean`, `prior_std`, `prior_min`, `prior_max`, `prior_last`, `prior_weighted_mean`, `prior_slope`, `prior_delta_last2`, `prior_mean_same_type`, `prior_n_same_type`, `prior_late_rate`, `prior_mean_lateness`, `days_since_last_sub`, `prior_mean_gap`.
  - *Cross-module prior history (3):* `prior_n_all`, `prior_mean_all`, `prior_other_n`.
  - *Assessment/enrolment metadata (9 numeric + 9 categorical):* `assessment_weight`, `assessment_day`, `assessment_index_frac`, `module_n_assessments`, `days_since_registration`, `module_presentation_length`, `unregistered_before_pred`, `num_of_prev_attempts`, `studied_credits`; `assessment_type`, `code_module`, `code_presentation`, `gender`, `region`, `highest_education`, `imd_band`, `age_band`, `disability`.
  - *VLE engagement group (5, optional):* `vle_clicks_total`, `vle_clicks_7d`, `vle_clicks_14d`, `vle_active_days_14d`, `vle_days_since_last_click`.
