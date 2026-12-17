# CogniSync (Personalized Digital Twin) — Technical Product Requirements Document

| Field | Value |
|---|---|
| **Document version** | 2.1 — *as-built* technical and research PRD |
| **Document date** | 17 December 2026 |
| **Repository** | `github.com/mins-code/Personalized-Digital-Twin` |
| **Code baseline** | Commit [`622bcc55b3dcd1c2dfe1bb32772bd0f7af5f623a`](https://github.com/mins-code/Personalized-Digital-Twin/commit/622bcc55b3dcd1c2dfe1bb32772bd0f7af5f623a), `main`, verified 17 Dec 2026 |
| **Product name in code** | **CogniSync** (the repository is named *Personalized-Digital-Twin*) |
| **Project type** | Student-focused learning-analytics prototype and research system |
| **Status** | Working prototype; local single-user-per-browser deployment; not production hardened |
| **Supersedes / relates to** | `CogniSync_PRD_v2.0.md` (baseline `b60affd`), `CogniSync_PRD_v1.2.md` (planning PRD), `HANDOFF.md`, `README.md`, `RUNNING_GUIDE.md`, `score_model/docs/*` |

---

## 0. How to read and reuse this document

### Contents

- [Executive summary](#1-executive-summary)
- [Problem statement and research framing](#2-problem-statement-and-research-framing)
- [Goals and success criteria](#3-goals-non-goals-and-success-criteria)
- [Users and use cases](#4-users-and-use-cases)
- [Student digital twin conceptual model](#5-conceptual-model-the-student-digital-twin)
- [System architecture](#6-system-architecture) / [Data architecture](#7-data-architecture)
- [Functional requirements](#8-functional-requirements-as-built) / [API reference](#9-full-api-reference)
- [Measured ML results](#10-ml-methodology-and-measured-results)
- [Frontend](#11-frontend-specification) / [Test inventory](#12-test-inventory)
- [Non-functional requirements](#13-non-functional-requirements) / [Limitations and debt](#14-limitations-and-technical-debt)
- [Roadmap](#15-roadmap) / [Research claims register](#16-research-claims-register) / [Reconciliation](#17-documentation-vs-code-reconciliation)
- [Research evaluation protocol](#18-research-evaluation-protocol-and-publication-plan-proposed-unless-explicitly-reported)
- [Literature review and references](#19-literature-review-research-gap-and-preliminary-references)
- [Paper and report content pack](#20-paperreport-content-pack-and-figure-specifications)
- [Feature dictionaries and formulas](#appendix-a-feature-dictionaries-mathematical-formulas-and-constants)

### 0.1 Purpose

This PRD describes CogniSync **as implemented at the pinned repository revision**, and separately specifies research-validation and engineering work that remains. Version 2.1 retains the detailed v2.0 source-based specifications and reconciles them with the four later commits. It includes a research framing, source-linked literature seed set, reproducibility requirements, evaluation plan, and a claims register to support a project report, thesis, or paper. This revision does not change the application code, rerun training, or independently verify live integrations.

### 0.2 Evidence and status conventions

Every capability carries a status tag and, where useful, a source reference.

| Tag | Meaning |
|---|---|
| `[IMPL]` | Implementation verified by source inspection and/or existing automated tests; not a claim that tests were rerun for v2.1 |
| `[IMPL-UNVALIDATED]` | Implemented, but no empirical validation of its output quality exists in the repository |
| `[PARTIAL]` | Some of the capability exists; the gap is stated |
| `[MOCK]` | Works only with generated demonstration data |
| `[PLANNED]` | Designed in a document but no code exists |
| `[ABSENT]` | Neither code nor a complete design exists |
| `[REPORTED]` | Measured result from a named committed artefact; not independently rerun in this revision |
| `[REQUIRED]` | Proposed technical or research change; not implemented at the pinned revision |

Source references use the form `backend/models.py` or `backend/models.py::predict_subject_score`. Numeric results quoted in §10 come from committed artefacts (`score_model/docs/benchmarks/*`, `fatigue_model/docs/*`, `meaning_eval/*`), not from new experiments, unless explicitly stated as "verified in this review".

### 0.3 Verification scope and revision history

| Check | Result |
|---|---|
| Current repository revision | `main` = `622bcc5`; four commits ahead of `b60affd`. [Comparison](https://github.com/mins-code/Personalized-Digital-Twin/compare/b60affd...622bcc5) |
| Current source inspection | Reviewed changed files, new task routes/table, OCR pipeline, ranking, context builder, privacy routes, fatigue preprocessing/training, evaluation reports, and README/HANDOFF. |
| Historical test evidence (v2.0, not current results) | v2.0 reports 64 passed, 1 failed, 1 skipped with dependencies installed but fatigue artefact absent; 66 passed after training the artefact. |
| New tests | Six test functions added in `test_tasks_ocr_ranking.py`; existing study-window tests modified. 16 backend test modules now exist. Exact current collection/pass count is **[TBD — rerun]**. |
| Current test/build/live validation | Not independently executed for v2.1. Current meaning-checker, OULAD and fatigue metrics are committed reported results. |
| Research-source verification | Bibliographic sources in §19 were checked against publisher, proceedings, dataset or DOI records; this is a starting literature synthesis, not a systematic review. |

### 0.3.1 Change log

- Added scanned-study-PDF OCR fallback, provenance and limits.
- Added pending-task CRUD, workload contribution and historical filtering; identified export/deletion gap.
- Added model-ranked multi-day study windows and transparent availability fallback.
- Added structured 56-claim meaning checker benchmark (rule-only).
- Corrected current schema, API, test, source and capability inventories.
- Added methodological cautions, prioritized engineering requirements, evaluation/pilot protocol, research references and paper/report evidence mapping.
- Left current model and application implementation unchanged; proposed fixes remain explicitly labelled.

### 0.4 A note on terminology: "digital twin"

The repository name uses *Personalized Digital Twin*; the product and code use *CogniSync*. In this document **"digital twin" means an event-updated, per-student computational representation** of academic, behavioural, physiological and logistical state used to forecast outcomes and to run associational "what-if" scenarios. It is *not* a physics-based or real-time sensor-synchronised twin in the manufacturing sense (see the student-twin framework in §19, ref. [1]). §5 formalises the twin as a state vector and maps every component of that vector to code.

---

## 1. Executive summary

### 1.1 One-paragraph abstract

CogniSync is a personalised study workspace that links what a student studies (uploaded course PDFs, AI-generated summaries and quizzes), when and how long they study (confirmed study sessions), how they perform (quiz scores), and the surrounding context in which they study (sleep and activity from wearables, class/exam load from a timetable, commute time). From these records it builds a per-student, per-subject predictive model of the *next quiz score* and of *delayed topic retention*, attaches nominal 80% residual-based prediction intervals and feature attributions, lets the student run associational what-if scenarios (different study hour, duration, difficulty, commute), and ranks conflict-free study windows by predicted score when enough data exists. A Gemini-backed retrieval-augmented generation (RAG) pipeline provides grounded summaries and quizzes, and a separate rule-plus-NLI "meaning-preservation checker" flags factual drift in AI-simplified explanations. The system is explicit about what it does *not* know: models refuse to predict below data thresholds, composite indices are labelled experimental, and explicitly recorded forecasts can later be compared with linked real outcomes. Scanned PDFs use local OCR fallback; pending tasks contribute to workload. On the external OULAD benchmark the core XGBoost model reduces MAE by 23.83% versus last-score prediction; real-student CogniSync accuracy remains unmeasured.

### 1.2 Capability inventory (as built)

| # | Capability | Status | Core technique |
|---|---|---|---|
| 1 | Account, session auth, profile, data export, account deletion | `[PARTIAL]` | Flask sessions, Werkzeug password hashing; new pending-task rows omitted from export/deletion |
| 2 | Text/scanned PDF ingestion, subject classification and confirmation | `[IMPL]` | PyMuPDF, local RapidOCR/Tesseract fallback, background job, Gemini JSON-schema output |
| 3 | RAG: chunking, embeddings, vector search | `[IMPL]` | `gemini-embedding-001` (3072-d), ChromaDB cosine HNSW |
| 4 | Grounded summaries and 4-option MCQ generation with source page references | `[IMPL]` | Gemini constrained JSON, post-generation validation |
| 5 | In-app study-activity capture and session candidates awaiting confirmation | `[IMPL]` | Event stream, 20-minute gap sessionisation |
| 6 | Quiz result storage linked to a study session and per-question records | `[IMPL]` | Transactional write with point-in-time feature snapshot |
| 7 | Timetable / academic-calendar import from PDF or image with review workflow | `[IMPL-UNVALIDATED]` | Gemini Vision, draft/confirm lifecycle, conflict detection |
| 8 | Academic workload score and conflict-free 2-hour study windows | `[IMPL-UNVALIDATED]` | Deterministic rules, pending task points, model-ranked windows with chronological fallback |
| 9 | Commute: geocoding, route ETA, trip webhook, manual records | `[PARTIAL]` | Photon/Nominatim + OSRM (zero-key), optional TomTom |
| 10 | Wearable ingestion: demo provider and Health Connect push endpoint | `[PARTIAL]` / `[MOCK]` | Server-side feature derivation from raw records |
| 11 | Canonical point-in-time context builder shared by training and serving | `[IMPL]` | Time-filtered SQL, staleness cut-offs, missingness audit |
| 12 | Per-student per-subject next-quiz score model | `[IMPL]` | Chronological model selection among Ridge / RF / XGBoost; nominal 80% residual interval; SHAP |
| 13 | Forecast-vs-actual closure and bias calibration | `[IMPL]` | Residual feedback loop |
| 14 | Delayed-retention quizzes (scheduling, generation, submission) | `[IMPL]` | Interval scheduler, de-duplicated question generation |
| 15 | Per-student delayed-retention model | `[IMPL]` | Ridge, min. 6 delayed outcomes, interval curve |
| 16 | Wearable-trained fatigue/readiness classifier (shared) | `[IMPL]` — **weak evidence** | Random forest, 16 features, 5-level self-report target |
| 17 | Per-student fatigue personalisation | `[PARTIAL]` | Function exists, **not wired to any route** |
| 18 | What-if simulator and overall "retention scenario index" | `[IMPL-UNVALIDATED]` | Weighted 4-component composite (explicitly not a trained model) |
| 19 | Model registry and lifecycle status API | `[IMPL]` | `model_registry` table, status vocabulary |
| 20 | Meaning-preservation checker and AI revision | `[IMPL]` / `[REPORTED]` | TF-IDF + rules; 56-claim structured benchmark; optional NLI not evaluated |
| 21 | Synthetic demo-data seeder | `[IMPL]` | Disposable SQLite database |
| 22 | Offline OULAD benchmark with leakage test suite | `[IMPL]` | Point-in-time features, student-disjoint chronological split |
| 23 | Google Health API integration | `[ABSENT]` | Provider stub returns HTTP 501 |
| 24 | Android companion app (geofence commute, Health Connect reader) | `[ABSENT]` | Only the server contracts exist |
| 25 | Pending tasks (CRUD, progress and effort estimates) | `[IMPL]` | User-scoped `pending_tasks` table, REST routes and shared panel; privacy lifecycle gap |
| 26 | Score-ranked study-window recommendation | `[IMPL-UNVALIDATED]` | Select eligible subject, score candidates using fitted model; no prospective effectiveness trial |

### 1.3 Most important findings and research boundaries

1. **Strongest measured evidence:** the offline OULAD benchmark (38,112 assessment attempts, 6,757 unseen students) reports XGBoost MAE 9.886 vs last score 12.979 (23.83% reduction), but uses different features, labels and populations than the runtime model. No claim of transfer is warranted.
2. **Runtime personalization and retention:** no consented student cohort is available in-repository. Implemented, mechanically tested and demo-exercised models remain unvalidated on real CogniSync outcomes.
3. **Fatigue readiness:** reported RF accuracy 35.1% vs 34.8% majority; balanced accuracy 25.5%. Upstream preprocessing uses a different participant partition from the final evaluation, so leakage through imputation statistics is a risk and a clean rerun is required. This signal must remain optional/experimental.
4. **Meaning checking:** committed rule-only benchmark achieved 56/56 on a structured suite; independent external labels and NLI comparison are still required.
5. **Latest implementation:** OCR, pending tasks, ranked study windows and manual class overlap rejection are present. README and HANDOFF were also revised; this PRD documents the as-built state and remaining evaluation needs.

---

## 2. Problem statement and research framing

### 2.1 Problem

Students (a) do not know which free windows in their week are suitable for effective study, (b) cannot easily estimate how they will perform on an upcoming quiz, and (c) cannot estimate how much of a studied topic they will still know after a delay. The design hypothesis is that combining study content, study context and outcome feedback within one student-controlled workspace can support more useful predictions. Whether existing systems omit these combinations and whether they improve outcomes must be established through related-work analysis and prospective evaluation (§18–19).

### 2.2 Research questions

| ID | Research question | Where the system supports it |
|---|---|---|
| RQ1 | Does adding study context (timing, duration, sleep/readiness, workload, commute) to prior-score history reduce next-quiz prediction error relative to history-only baselines? | `predict_subject_score` baselines vs candidates; OULAD benchmark with/without VLE engagement as a separate proxy experiment (not a test of CogniSync context) |
| RQ2 | Can a per-student, per-subject model with very small samples (n ≥ 10) beat naive baselines under strictly chronological evaluation? | Expanding-window evaluation in `models.py` |
| RQ3 | Can delayed topic retention be predicted from the immediate score, the delay interval and context? | `predict_delayed_retention` vs "immediate score" and "delayed mean" baselines |
| RQ4 | Does closing the loop (storing forecasts and comparing them with outcomes) enable useful per-student bias correction? | `score_predictions` table, calibration after 5 matched outcomes |
| RQ5 | Can rule-based plus NLI checks detect meaning drift (numbers, negation, dropped conditions, term drift) in AI-simplified textbook explanations? | `meaning_checker.py` and the structured 56-claim benchmark; independent human labels and NLI evaluation pending |
| RQ6 | Can sleep/activity wearables estimate self-reported fatigue well enough to act as a readiness feature? | Fatigue model; current reported evidence is weak (§10.3) |
| RQ7 | Does model-ranked scheduling improve recommendation acceptance and study completion relative to feasible-window heuristics? | `rank_study_windows`; prospective evaluation pending |

### 2.3 Hypotheses (to be tested, not asserted)

- **H1.** A context-aware model has lower MAE than last-score and subject-mean baselines once n ≥ 15–40 linked attempts exist.
- **H2.** Bias correction from matched forecasts reduces mean signed error after ≥ 5 resolved forecasts.
- **H3.** The delay interval is the dominant predictor of delayed retention, with immediate score second.
- **H4.** Readiness from the current fatigue model may not add measurable predictive value to the score model; test with paired ablation.
- **H5.** Model-ranked study opportunities outperform chronological availability on a pre-defined acceptance/completion metric.
- **H6.** Rules + NLI outperform individual components on an independently annotated, held-out meaning-checker dataset. All hypotheses except the separate OULAD comparator remain untested in CogniSync.

---

## 3. Goals, non-goals and success criteria

### 3.1 Product goals

| ID | Goal |
|---|---|
| G1 | Help a student see, in one place, study material, study history, quiz results and academic schedule context |
| G2 | Predict the next quiz score for a subject with an uncertainty range, and refuse to do so when data is insufficient |
| G3 | Predict delayed retention of a topic from the immediate result and the chosen delay |
| G4 | Let a student explore associational scenarios (study hour, duration, difficulty, commute) without altering stored records |
| G5 | Recommend conflict-free study windows around classes, exams, deadlines and commute |
| G6 | Generate summaries and quizzes grounded in the student's own PDFs with page-level provenance |
| G7 | Flag potential meaning drift in simplified explanations |
| G8 | Be transparent: every estimate shows its method, data coverage, model version and non-causal disclaimer |
| G9 | Give the student control: confirm sessions, review extracted timetables, export all data, delete the account and its vectors |

### 3.2 Explicit non-goals

- No runtime stress or mood measurement, structured storage, modelling or logging; v1.2 specifies this exclusion. Raw source datasets may contain excluded survey fields—do not retain them in working research extracts unless appropriately justified and authorized.
- No clinical, diagnostic or mental-health claims; fatigue output is a non-clinical, experimental context signal.
- No causal claims ("changing commute improves retention") and no grade guarantees.
- No iOS / Apple HealthKit support; no mandatory wearable.
- No automatic calendar edits without confirmation.
- No transfer claim from OULAD to CogniSync users; OULAD is an offline benchmark only.
- No guarantee that OCR recognizes every language, equation, diagram, table, or low-quality scan; OCR is bounded and optional. Timetables use Gemini Vision.

### 3.3 Success criteria

| Criterion | Target | Current evidence |
|---|---|---|
| Pipeline correctness | Automated tests green on clean checkout | Historical v2.0: 66/66 with artefact; latest revision results [TBD — rerun] |
| Leakage control | Zero violations in tested source-time invariants | OULAD suite reported PASS; full runtime historical replay and fatigue preprocessing alignment remain required |
| Score model usefulness (OULAD, offline) | ≥ 3 % MAE gain over last score | +23.8 % (XGBoost) — **gate passed** |
| Score model usefulness (CogniSync, real students) | MAE below baselines at chronological hold-out | **Not measurable yet** — no real data |
| Interval calibration | Empirical coverage ≈ 80 % | OULAD test: 77–78 % overall for the learned models (slight under-coverage; TMA assessments 71–73 %) |
| Honest uncertainty | No fabricated personalised output below thresholds | Enforced in code (`insufficient_data` status) |
| Fatigue model | Meaningfully beat the majority-class baseline at participant-level hold-out | **Not met** (≈ baseline; split correction required) |
| Study-window ranking | Compare against soonest-free and time-of-day baselines | Model ranking implemented; [TBD] prospective effectiveness |
| Meaning checker | Held-out macro-F1 and false-alarm rate; independent label review | 56-claim development benchmark: 1.00 macro-F1; no external evaluation |
| Data rights | Export and delete all user-owned records | [PARTIAL] pending tasks omitted; vector/file cleanup best effort |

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
| UC6 | See workload, pending tasks, effort estimates, and commute-adjusted model-ranked study windows | §8.6, §8.7, §8.20 |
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
  L  logistics          : timetable and calendar events, derived workload, pending tasks and effort estimates, commute records (expected, actual, deviation)
  M  models             : per-subject score model, delayed-retention model, shared fatigue model, bias calibration, registry
```

### 5.2 Twin operations

| Operation | Definition | Implementation |
|---|---|---|
| **Sense** | Ingest new records with provenance | Forms, PDFs, in-app events, Health Connect push, commute webhook |
| **Snapshot** | Build a point-in-time feature vector `x(u,t)` using only records with timestamp ≤ *t* | `context_builder.build_score_context` |
| **Predict** | `ŷ = f_{u,subject}(x)` with interval and attribution | `predict_subject_score`, `predict_delayed_retention` |
| **Simulate** | Override selected features of `x` (study hour, duration, difficulty, commute) without writing to the store | `/api/predict-instant`, `/api/retention-scenario` |
| **Recommend** | Enumerate feasible windows from `L`; rank by predicted subject score when enough history exists | `recommend_study_windows`, `rank_study_windows` |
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
    BP7[routes_tasks<br/>pending tasks CRUD]
  end

  subgraph Domain["Domain / ML modules"]
    CTX[context_builder<br/>point-in-time snapshot]
    MOD[models.py<br/>score, delayed, fatigue,<br/>workload, windows]
    REG[ml_registry]
    SCH[schedule_engine<br/>Gemini Vision extraction]
    RAG[rag_engine<br/>text/OCR, chunk, embed, retrieve, generate]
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
  CORE --- BP1 & BP2 & BP3 & BP4 & BP5 & BP6 & BP7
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
  CORE & BP1 & BP2 & BP3 & BP4 & BP6 & BP7 --> SQL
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
| PDF parsing / rendering / OCR | PyMuPDF, `rapidocr-onnxruntime>=1.3.0`, optional pytesseract/Tesseract binary | ≤ 50 study pages, ≤ 20 image-only pages attempted via 200 dpi OCR; ≤ 12 timetable pages rendered |
| ML | scikit-learn ≥ 1.4, XGBoost ≥ 2.0, SHAP ≥ 0.44, NumPy, pandas, SciPy, joblib | XGBoost and SHAP are optional at runtime (graceful fallback) |
| Retrieval fallback | scikit-learn `TfidfVectorizer` + cosine similarity | Used when vectors/embeddings are unavailable |
| NLI (optional) | `cross-encoder/nli-deberta-v3-small` via `transformers` + torch/onnxruntime | Fallback model `MoritzLaurer/DeBERTa-v3-small-mnli-fever-docnli-ling-2c`; rule checks run without it |
| Routing | Photon + Nominatim (geocoding), OSRM (ETA), optional TomTom Search/Routing | Zero API keys by default |
| Frontend | React 18.2, React Router 6.14, axios 1.7, Chart.js 4.4 + react-chartjs-2 5.2, Leaflet 1.9 | Create React App 5, dev proxy to `:5000` |
| Tests | pytest ≥ 8 | 16 backend modules; count/results to be rerun; OULAD interval self-check and meaning benchmark |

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
| `backend/app.py` | App factory, auth, dashboard, schedules, study sessions, forecast & scenario, PDF/RAG routes, quiz submission, blueprint registration |
| `backend/db.py` | Schema, in-place column migrations, indexes, password hashing helpers |
| `backend/models.py` | Score and delayed-retention models, fatigue inference, workload, study windows, attribution, conformal intervals |
| `backend/context_builder.py` | Canonical point-in-time feature snapshot |
| `backend/ml_registry.py` | Model-run logging and status queries |
| `backend/rag_engine.py` | PDF chunking, embeddings, ChromaDB, summaries, quizzes, subject classification |
| `backend/schedule_engine.py` | Gemini Vision timetable/calendar extraction and conflict checks |
| `backend/meaning_checker.py` | Claim splitting, alignment, rule checks, NLI |
| `backend/routes_*.py` | Blueprints: retention, activity, commute, health, meaning, profile, tasks |
| `backend/routing_provider.py` | Geocoding and ETA providers with quota guard and secret redaction |
| `backend/health_provider.py`, `health_features.py`, `HEALTH_CONNECT.md` | Wearable provider registry, raw-record → 16-feature derivation, push contract |
| `backend/seed_demo.py` | Synthetic demo database generator |
| `backend/tests/` | 16 test modules, including new task/OCR/ranking tests |
| `meaning_eval/` | Labelled claims JSON, evaluation harness, committed report and metrics |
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
  users ||--o{ pending_tasks : manages
  academic_schedules ||--o{ academic_events : contains
  study_sessions ||--o{ quiz_attempts : "linked_study_id"
  quiz_attempts ||--o{ quiz_questions : contains
  quiz_attempts ||--o| score_predictions : "resolves"
  quiz_attempts ||--o| delayed_quiz_schedules : "source / completed"
  candidate_sessions }o--o| study_sessions : "confirmed_session_id"
```

### 7.2 Table dictionary (17 tables)

| Table | Key columns | Notes |
|---|---|---|
| `users` | `student_id` (unique, pseudonymous), `password_hash`, `timezone`, `institution`, `semester`, `home/college_location\|lat\|lng`, `commute_tracking_opt_in`, `commute_paused`, `health_provider`, `health_connected_at`, `health_last_sync_at\|status`, `google_health_connected` (legacy flag) | No e-mail or real name is collected |
| `study_sessions` | `subject`, `topic`, `start_time`, `duration_min`, `source` (`student_confirmed` \| `in_app_observed`), `sleep_hours`, `subject_difficulty`, optional manual fatigue-feature columns, `fatigue_label_code` (0–4) | `sleep_quality` and `rested_rating` columns remain but are always written as `NULL` (legacy) |
| `health_records` | `record_date`, the 16 fatigue features, `source` (`mock` \| `health_connect` \| legacy `wearable`), `provider_record_id`, `synced_at` | Unique `(user_id, source, provider_record_id)` gives idempotent upserts; missing measurements are `NULL`, never 0 |
| `academic_schedules` | `title`, `category` (`timetable` \| `calendar`), `filename`, `effective_from\|to`, `is_active` | One document import = one schedule |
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
| `pending_tasks` | `user_id`, `title`, optional `subject`, `due_date`, `estimated_effort_hours`, `status` (pending/completed), `completed_at`, `created_at` | User-managed; effort 0.25–200 h when present; no full edit/state history. Foreign key declared but not enforced by default. |

Indexes: `pending_tasks(user_id, status)`; `score_predictions(user_id, subject, id)`; `study_events(user_id, created_at)`; `candidate_sessions(user_id, status, end_time)`; `quiz_questions(user_id, subject, topic)` and `(quiz_attempt_id)`; `content_reports(user_id, created_at)`; `delayed_quiz_schedules(user_id, status, scheduled_for)`; `model_registry(user_id, model_type, subject, id)`; plus the two unique indexes above.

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
    "pending_task_count": 2,
    "estimated_pending_effort_hours": 3.0,
    "missing": []
  }
}
```

Because the snapshot is frozen at submission time, later edits to the timetable, deleted health records or changed commute data cannot retroactively alter historical training rows — an explicit reproducibility safeguard for stored snapshots; historical reconstruction is not fully point-in-time safe because editable sources are not versioned, and snapshots are taken at submission rather than necessarily at forecast issuance.

### 7.5 Data lifecycle and governance

| Event | Behaviour |
|---|---|
| Health disconnect | `delete_imported` (default true) deletes `health_records` for that provider and clears connection fields |
| PDF deletion | Row deleted, file removed, vectors deleted by `(user_id, filename)` filter |
| Failed upload | Compensating cleanup: vectors, `syllabuses` row and stored file removed |
| Export (`GET /api/export-data`) | Profile plus 15 user-scoped tables; **pending_tasks omitted** as of baseline. |
| Account deletion (`DELETE /api/account`) | Removes vectors and files (best effort, never 500s), then deletes rows child-before-parent across 15 existing child tables and the user, then clears the session. **pending_tasks omitted**, leaving orphan rows because foreign keys are not enabled |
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
| FR-AUTH-04 | `/api/me` always returns HTTP 200 with `authenticated: true\|false` so the SPA can bootstrap without error noise; every other API route returns HTTP 401 JSON when unauthenticated. | `[IMPL]` |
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
  J->>J: extract_pdf_chunks (≤50 pages; OCR ≤20 blank-text pages)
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
| FR-RAG-01 | Extract text page-by-page with PyMuPDF, cap **50 pages**. Image-only pages trigger lazy RapidOCR (ONNX) or optional pytesseract fallback, rendered at 200 dpi; at most **20** OCR attempts per PDF extraction. If OCR unavailable/fails and no text results, no chunks for that page. | `[IMPL]` |
| FR-RAG-02 | **Chunking**: whitespace-normalise; windows of **1,400 characters** with **180-character overlap**; the cut is moved back to the last `". "` found after half the window when possible. Each chunk records `page_number`, a running `chunk_index` and `ocr_used` (true only when OCR returns non-empty text). | `[IMPL]` |
| FR-RAG-03 | **Subject classification**: Gemini returns `{subject, confidence}` under a JSON schema from the first 16,000 characters; the label is whitespace-normalised and truncated to 80 characters. Classification failure falls back to `Unclassified`. | `[IMPL]` |
| FR-RAG-04 | The **student must confirm or edit** the subject before the file is stored (human-in-the-loop). The job waits up to **1,800 s**; timeout fails the job. The student may cancel. | `[IMPL]` |
| FR-RAG-05 | **Storage layout**: `uploads/<user_id>/<subject_slug>/<job_id>_<clean_name>`; `subject_slug` from `secure_filename`. All reads go through a path-traversal guard (`os.path.commonpath` against the upload root). | `[IMPL]` |
| FR-RAG-06 | **Embedding**: `gemini-embedding-001`, task type `RETRIEVAL_DOCUMENT`, output dimensionality from config (default 3072), batches of **64**; every vector's length is validated and the whole document is rejected on mismatch or incomplete batch. | `[IMPL]` |
| FR-RAG-07 | **Vector record**: id = `sha256("<user_id>:<filename>:<chunk_index>")`; metadata `{user_id, filename, subject, page_number, chunk_index, ocr_used}`; collection `cognisync-pdf-<model-slug>-<dims>` with cosine HNSW. Upserts are idempotent. | `[IMPL]` |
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
| FR-ACT-01 | The SPA mounts a global `StudyActivityTracker`. It posts events of 9 allowed types: `pdf_view`, `summary_request`, `quiz_start`, `quiz_submit`, `study_ping`, `study_check_confirmed\|declined`, `study_continuation_confirmed\|declined`. Events may carry `active_seconds`/`active_delta_min` and `idle_seconds`/`idle_delta_min`. | `[IMPL]` |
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
| FR-SCH-02 | Gemini returns a JSON schema containing `title`, `effective_from/to`, `variants[]` (e.g. sections/classrooms, each with `events[]`), `events[]`, `warnings[]`; each event has `title, subject, event_type, day\|event_date, start_time, end_time, variant, page, confidence, notes`. Times accept 12/24-hour forms and are normalised to `HH:MM`; dates accept `YYYY-MM-DD`, `DD/MM/YYYY`, `DD-MM-YYYY`, `MM/DD/YYYY`. | `[IMPL]` |
| FR-SCH-03 | Extracted rows are **drafts** with source page, confidence and notes. They do not affect workload or windows until the student confirms a variant. | `[IMPL]` |
| FR-SCH-04 | Allowed event types: `class`, `internal_assessment`, `semester_exam`, `exam`, `assignment_deadline`, `project_deadline`, `deadline`, `holiday`, `other`. A class needs a weekday or a date; other events need a date; start/end must be both set or both blank with start < end. | `[IMPL]` |
| FR-SCH-05 | **Pre-activation checks** flag missing weekday/date, duplicates, missing class times and same-day overlaps. Edits to an active schedule and manual additions to its confirmed variant reject conflicting periods. | `[IMPL]` |
| FR-SCH-06 | Only confirmed events from **active** schedules (or manual events with no schedule) feed downstream computations (`load_academic_events`). | `[IMPL]` |
| FR-SCH-07 | Extraction accuracy across diverse institutional formats has not been measured. | `[IMPL-UNVALIDATED]` |

### 8.6 Academic workload engine (deterministic)

`calculate_workload_metrics(events, reference_date, commute_duration_min, pending_tasks)` returns, for the reference day:

| Output | Definition |
|---|---|
| `class_hours_day` | Union (not sum) of that day's class intervals, so overlapping/duplicate rows do not inflate time |
| `class_count_day` | Unique `(weekday, start, end, normalised title)` classes |
| `exam_count_next_7d/14d`, `deadline_count_next_7d/14d` | Counts of exam/assessment and deadline/project events in the window |
| `days_to_next_exam`, `days_to_nearest_deadline` | Minimum day offsets within 14 days |
| `scheduled_free_hours_day` | `max(0, 16 − class_hours − commute_hours)` (16 = assumed waking hours) |
| `academic_event_load_next_7d` | `8·class_hours + 20·exams₇ + 12·deadlines₇` |
| `academic_event_load_next_14d` | `8·class_hours + 16·exams₁₄ + 8·deadlines₁₄` |
| **`workload_score`** | `min(100, 8·class_hours + 20·exams₇ + 12·deadlines₇ + pending_tasks_points)` |
| `load_level` | `High` if score > 60, `Moderate` if > 30, else `Light` |
| `workload_contributors` | Class, exam, deadline and pending-task point breakdown |
| `confirmed_pending_task_count`, `estimated_pending_effort_hours` | Count of open tasks, sum of known estimated hours; null for unknown effort if open tasks have no estimate |
| `pending_tasks_points` | With any known estimates: min(25, 3 × sum of known effort hours); otherwise min(15, 3 × open-task count). Zero if no open tasks. |

**Status:** `[IMPL-UNVALIDATED]`. Class/exam/deadline and pending-effort weights are design defaults, not fitted effects. Open tasks contribute regardless of due date in the current implementation. Mixed known/unknown effort counts only known effort when any estimate exists. Duplicate tasks already represented as calendar deadlines may be double-counted; pilot calibration and deduplication are required.

### 8.7 Study-window recommender (feasibility + model-based ranking)

**Stage A — feasibility:** `recommend_study_windows(events, reference_date, days, commute_one_way_min)` enumerates hourly two-hour windows from 08:00 to 21:00 over 1–7 days, excluding confirmed active academic intervals and, on class days, commute blocks before first class and after last class. Returns chronological candidates with date, start/end, duration and reason. Each window is independently feasible; overlapping candidate windows are alternatives, not a jointly executable study schedule.

**Stage B — ranking:** `rank_study_windows` in `backend/models.py`:

1. Filter each subject to eligible immediate linked score records (minimum 10).
2. Prefer requested eligible subject; otherwise choose highest eligible sample count, tie-break by subject name.
3. Fit the winning model once using chronological expanding-window model selection (§8.11).
4. For each candidate, override study hour and duration in the base scenario; optionally apply subject bias correction once at least five forecasts are resolved.
5. Predict score and nominal 80% interval; sort descending on score, then earliest date/time. Mark as `model_ranked` with ranked subject and model; fallback to `availability_fallback` with null forecast when insufficient history or fitting fails.
6. `GET /api/dashboard-meta?window_days=1..7&date=YYYY-MM-DD&subject=...` returns up to four candidate alternatives per day and metadata. Date requested must be within today to +13 days; query days are clamped to 1–7.

**As-built limitation:** `dashboard_meta` builds a single base scenario with workload for the viewed date and passes it to the ranker for the entire horizon. Date-specific future workload is not recomputed for each candidate. Same-day windows can include elapsed times unless filtered elsewhere; verify and filter before deployment. Context may be derived from a different subject when raw eligibility and valid-record eligibility differ. Scores are predictions of quiz performance under assumed conditions, not causal study-effectiveness recommendations. Ranking uses the best learned candidate even when simple baselines win.

**Status:** feasibility `[IMPL]`; prediction-based ordering `[IMPL-UNVALIDATED]`; demonstrated recommendation effectiveness `[ABSENT]`. Required: date-specific candidate context, eligibility parity, baseline gating, non-overlapping schedule optimization only if later in scope, and prospective comparison (§18).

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
| FR-HEALTH-01 | `/api/health/status\|connect\|sync\|disconnect` manage connection state, last-sync time and status. Sync window ≤ **90** days (`MAX_SYNC_DAYS`); push ≤ **31** days per request (`MAX_PUSH_DAYS`); a record date must lie within the last 90 days and ≤ tomorrow. | `[IMPL]` |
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
| `workload_score` | `calculate_workload_metrics(...)` for the date of `as_of`, including open pending tasks filtered by creation/completion timestamps |
| `commute_deviation` | Latest *confirmed* commute `deviation_min` created ≤ `as_of`, trip date within **14 days** |
| `prior_subject_score` | Mean score of earlier **immediate** attempts for the subject with `created_at ≤ as_of` |
| `prior_perceived_difficulty` | Mean perceived difficulty of those attempts |

**Staleness rules:** wearable record must be within **3 days** before `as_of`; commute within **14 days**; otherwise the feature is `NULL`. Manual sleep within 3 days fills only `sleep_duration_min` of the fatigue input (tagged `"manual sleep duration"`). A `context_meta` block records the schema version (`context_v1`), `as_of_utc`, timezone, number of prior attempts used, source dates and the list of missing features. `context_meta` also records pending-task count and known estimated effort. The function asserts `tuple(features) == SCORE_FEATURES` binds the builder to the model's feature order.

Status: `[IMPL]`; existing tests in `test_context_builder.py` and `test_tasks_ocr_ranking.py`. Historical replay is partial: schedule activity/edits and backfilled health rows are not constrained by availability timestamp; pending task edits, deletion and reopen history are not reconstructed. A saved snapshot is immutable with respect to later source edits, but that is not proof every input existed at the intended prediction instant.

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
6. **Selection (current implementation):** lowest chronological MAE among learned candidates only, even if baselines are better; ties (|ΔMAE| ≤ 10⁻⁶) broken by lower RMSE; Ridge preferred on a full tie.
7. **Final fit** of the selected pipeline on all `n` rows; predict the scenario feature vector; clip to [0, 100] → `raw_score`.
8. **Bias correction:** `bias = −mean(prediction_error)` over this subject's resolved forecasts (`prediction_error = predicted − actual`); applied **only if ≥ 5 resolved forecasts exist**; `score = clip(raw_score + bias, 0, 100)`.
9. **Nominal 80 % prediction interval** (conformal-style on chronological residuals; not independently calibrated): `q = min(1, ⌈(m+1)·0.8⌉ / m)` over the `m` out-of-sample absolute residuals of the *selected* model; half-width `w = quantile(|r|, q, method="higher")`; interval `[score − w, score + w]` clipped to [0, 100]. Reported with `calibration_residuals = m`, `method = "chronological_conformal_residuals"`.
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
| FR-SCORE-09 | Baselines eligible to win; use learned model only if out-of-sample gain clears pre-registered gate | `[REQUIRED]` |
| FR-SCORE-10 | Separate candidate selection, calibration and final temporal evaluation; measure calibrated interval coverage | `[REQUIRED]` |

At n=10 there are only five expanding-window evaluation residuals; n=6 delayed outcomes yield only three. Reusing the model-selection residuals for intervals and recentering raw-model residuals after bias correction does not establish nominal coverage. Use the term *nominal 80% chronological residual interval* until an independent temporal calibration/evaluation protocol is completed.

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
| Outputs | `score` (= `predicted_retention_score`), `expected_retention_drop = initial − predicted`, nominal 80 % residual interval, attributions, and an **interval curve** (predictions at 1, 3, 7, 14 days with other inputs fixed) |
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

Overrides: `study_duration`, `study_hour`, `subject_difficulty` (and any `feature_snapshot` keys). All other features are filled from the canonical context. Forecast/outcome records are written only if `record_prediction = true`; model-run registry entries can still be appended on prediction requests.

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
   - **Negation / polarity and antonym flips** — token-level antonym pairs, negation parity, local negation scope check to avoid cancelling unrelated double flips (heuristic, not full logical parsing).
   - **Dropped or distorted conditions and exceptions** (conditional, restrictive, hedge and universal-quantifier cues; added exclusivity is a warning, a dropped condition with universal language or hedge-to-universal shift is a contradiction)
   - **Technical-term / symbol drift** (chemical formulas, acronyms, Big-O, technical suffixes)
5. **Base label**: if no source sentence aligns (similarity < 0.06) → `insufficiently_supported`; else NLI (`cross-encoder/nli-deberta-v3-small`, if installed and cached) assigns the label; otherwise a deterministic lexical rule: `supported` if (alignment ≥ 0.28 ∧ overlap ≥ 0.45) or (overlap ≥ 0.62 ∧ alignment ≥ 0.20), else `insufficiently_supported`.
6. **Combine**: any `contradiction` flag forces `contradicted` (confidence ≥ 0.88); a `warning` downgrades `supported` to `insufficiently_supported`.
7. **Output**: per-claim label, confidence, evidence sentences with page/file, flags and reason; summary counts; `overall_status`; `engine_used` (`nli:<model>+rules` or `tfidf_rules_fallback`); and a mandatory **advisory notice** ("does not guarantee perfect factual verification").

| ID | Requirement | Status |
|---|---|---|
| FR-MEAN-01 | Output is advisory, never a verdict | `[IMPL]` |
| FR-MEAN-02 | Works without NLI weights | `[IMPL]` |
| FR-MEAN-03 | Structured evaluation of seven categories | `[REPORTED]` — 56/56 rule-only in `meaning_eval/evaluation_report.md` |
| FR-MEAN-05 | Independent human-annotated held-out evaluation and NLI-only/rules-only/hybrid comparison | `[REQUIRED]` |
| FR-MEAN-04 | Student can report an incorrect check (`content_reports`, type `meaning_check`) | `[IMPL]` |

### 8.17 Dashboard, analytics and UI behaviour

| Page (route) | Function (verified against `frontend-react/src/`) |
|---|---|
| Landing `/`, Login `/login`, Register `/register` | Public landing overview, sign-in, and pseudonymous registration |
| Dashboard `/dashboard` | Model-status summary banner, PDF upload/drag-drop with subject confirmation modal, subject folders, saved summaries library, study-window recommendations (`today` / `tomorrow` / `week` 7-day view), workload/fatigue/commute cards, recent quiz score chart (`/api/dashboard-stats`), and `DelayedQuizPanel` (due / pending / completed / missed); `PendingTasksPanel` and model-ranked windows with fallback. **Does not render candidate session confirmation** |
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
| FR-PRIV-01 | Student can export all personal data as JSON | `[PARTIAL]` — existing profile + 15 tables; pending_tasks excluded |
| FR-PRIV-02 | Student can delete account and related records | `[PARTIAL]` — pending_tasks omitted and vector/file cleanup is best effort; regression test required |
| FR-PRIV-03 | Commute tracking is opt-in, pausable, correctable and deletable; raw GPS never stored | `[IMPL]` |
| FR-PRIV-04 | Health connection is explicit; disconnect deletes imports by default | `[IMPL]` |
| FR-PRIV-05 | Runtime application does not intentionally collect mood, stress or diary data; excluded fields in original research dataset are not model features | `[IMPL]` |
| FR-PRIV-06 | PDF text, passages and prompts are sent to Google Gemini; timetable images are sent to Gemini Vision. This is disclosed in documentation, but there is **no in-product consent screen** for it | `[PARTIAL]` |
| FR-PRIV-07 | Pseudonymous identifiers only (no e-mail/name required) | `[IMPL]` |

### 8.19 Demo data and test fixtures

`backend/seed_demo.py` creates a **disposable, clearly labelled synthetic database** (default `backend/demo_cognisync.db`, never the real DB unless `--db` says so): a `demo_student` (`DemoPass123!`) with study sessions, immediate and delayed quizzes, a confirmed timetable, pending tasks and commute/health fixtures, so thresholds and the full pipeline can be exercised without real data. Tests include a seeded-database check (`test_seed_demo.py`).


### 8.20 Pending task management

| ID | Requirement | Status |
|---|---|---|
| FR-TASK-01 | Authenticated, user-scoped CRUD via `GET/POST /api/tasks` and `PUT/DELETE /api/tasks/<id>` | `[IMPL]` |
| FR-TASK-02 | Title required (max 180 chars); subject optional (max 100); due date optional ISO date; effort optional 0.25–200 h, rounded to two decimals | `[IMPL]` |
| FR-TASK-03 | Pending/completed status, UTC completion timestamp; reopening clears completion timestamp | `[IMPL]` |
| FR-TASK-04 | Pending-task panel on Dashboard and Timetable, summary and workload contribution | `[IMPL]` |
| FR-TASK-05 | Point-in-time context excludes tasks created after cutoff and treats tasks completed after cutoff as open | `[PARTIAL]` — later edits/deletion/reopen not replayable |
| FR-TASK-06 | Include pending tasks in export and account deletion; preserve user isolation and integrity | `[REQUIRED]` |

The route returns pending count and estimated known effort; no estimate is not interpreted as zero when pending tasks exist. Current workload uses the sum of known task effort and does not schedule individual tasks automatically. See §8.6 and §7.

---

## 9. Full API reference

### 9.1 Conventions and authentication

- **Base URL:** `http://localhost:5000` (CRA dev proxy forwards `/register`, `/login`, `/logout`, and `/api/*` from `:3000`).
- **Authentication:** Flask signed session cookie (`session['user_id']`). Except for `/register`, `/login`, `/logout`, and `/api/me`, every endpoint requires an authenticated session and returns `401 {"error": "Unauthorized"}` otherwise.
- **Content types:** `/register` and `/login` accept `application/x-www-form-urlencoded` / `multipart/form-data` (`request.form`) or JSON; file uploads use `multipart/form-data`; all other endpoints accept JSON.
- **Route count:** 60 Flask route decorators across 59 unique URL rules (30 in `backend/app.py`, 30 across 7 blueprints; 75 HTTP method+path endpoints, based on original inventory plus two task decorators/four methods). Reconfirm with Flask URL map in release verification.

### 9.2 Authentication, profile, and data-subject lifecycle (7 routes)

| Method & Path | Source | Inputs | Success & Key Errors |
|---|---|---|---|
| `POST /register` | `app.py` | `student_id`, `password`, optional `confirm_password` | `200` `{success, message}` (sets session); `400` missing/mismatch/duplicate |
| `POST /login` | `app.py` | `student_id`, `password` | `200` `{success, message}` (upgrades legacy SHA-256 hash); `401` generic invalid credentials |
| `GET, POST /logout` | `app.py` | — | `200` `{success}` (clears session) |
| `GET /api/me` | `app.py` | — | `200` `{authenticated: false}` or `{authenticated: true, id, student_id, timezone, institution, semester, home/college_location, home/college_lat\|lng, commute_tracking_opt_in, commute_paused, google_health_connected}` |
| `GET, PUT /api/profile` | `routes_profile.py` | `PUT`: `timezone` (≤64), `institution` (≤160), `semester` (≤80), `home_location`, `college_location` (≤240), `home/college_lat` ∈ [−90,90], `home/college_lng` ∈ [−180,180], `commute_tracking_opt_in`, `commute_paused` | `200` `{profile}` / `{success, profile}`; `400` invalid coords/strings (`google_health_connected` is read-only) |
| `GET /api/export-data` | `routes_profile.py` | — | `200` JSON `{exported_at, format_version, profile, study_sessions, health_records, academic_schedules, academic_events, commute_records, quiz_attempts, quiz_questions, score_predictions, delayed_quiz_schedules, syllabuses, saved_summaries, study_events, candidate_sessions, content_reports, model_registry}` |
| `DELETE /api/account` | `routes_profile.py` | — | `200` `{success, message, cleanup_warnings}` (deletes vectors, files, 15 child tables, user row; clears session) |

### 9.3 Dashboard and quiz history (3 routes)

| Method & Path | Source | Inputs | Success & Key Errors |
|---|---|---|---|
| `GET /api/dashboard-meta` | `app.py` | Query: `window_days` (1–7, default 1), `date` (`YYYY-MM-DD`, today to +13 days), optional `subject` | `200` `{student_id, best_time, log_count, progress_percentage, fatigue_estimate, workload_metrics, commute_status, window_days, view_date, recommended_windows}` (≤4/day; ranked or availability fallback); `400` out-of-range date |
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


### 9.11 Pending tasks (2 route decorators, 4 HTTP methods)

| Method & Path | Source | Inputs | Success & Key Errors |
|---|---|---|---|
| `GET /api/tasks` | `routes_tasks.py` | `status=all\|pending\|completed` | `200` tasks and summary; `400` invalid filter |
| `POST /api/tasks` | `routes_tasks.py` | title; optional subject, due_date, estimated_effort_hours | `201` task_id, task, summary; `400` invalid input |
| `PUT /api/tasks/<int:task_id>` | `routes_tasks.py` | Partial title/subject/due date/effort/status update | `200` task, summary; `400` invalid input; `404` other user/nonexistent |
| `DELETE /api/tasks/<int:task_id>` | `routes_tasks.py` | — | `200` deleted_id, summary; `404` not found |

All require authentication (`401` otherwise). Summary keys: pending_count, confirmed_pending_task_count, estimated_pending_effort_hours.

---

## 10. ML methodology and measured results

> **Scope discipline:** OULAD and fatigue reports concern external real-world datasets; the meaning checker has a separate constructed 56-claim benchmark. All metrics here are committed **[REPORTED]** results, not independent v2.1 reruns. Per-student score, delayed retention and ranking have no real CogniSync cohort evaluation.

### 10.1 Next-quiz score model and offline OULAD benchmark

#### 10.1.1 Production per-student model vs offline OULAD benchmark

The runtime `predict_subject_score` (`backend/models.py`) fits per student and per subject on a 9-feature vector (`SCORE_FEATURES`) once `n ≥ 10` linked immediate attempts exist, selecting among `Ridge`, `RandomForestRegressor`, and (for `n ≥ 15`) `XGBRegressor` using chronological expanding-window MAE. Because no real student cohort exists in the repo, a related score-prediction task with different features and temporal audit was benchmarked offline on the Open University Learning Analytics Dataset (OULAD) in `score_model/src/oulad_benchmark.py`.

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
**Calibration/availability caveat:** prior score availability is approximated by submission date, and validation residuals from a train-only model are used with a train+validation refit on test. These nominal ranges require empirical coverage checks; they are not mathematical guarantees for each student.

**Distribution-shift note:** `2014J` introduces unseen module `CCC` (n=6,092; XGBoost MAE 10.462) and shifts module `BBB` from many low-weight 2013 items to four weighted TMAs (causing negative R² on `BBB` for all models and under-coverage on TMAs).

### 10.2 Delayed-retention model

- **Implementation:** `models.predict_delayed_retention` fits median-imputed, standardised `Ridge(alpha=1.0)` on 6 features (`DELAYED_RETENTION_FEATURES`) once `n ≥ 6` completed delayed attempts exist, evaluated via chronological expanding window (`t ∈ [max(3, n−40), n)`) against immediate-score and running-delayed-mean baselines.
- **Measured real-student performance:** **`[TBD]`** — not yet evaluated on real student delayed quizzes; verified only via synthetic fixtures in `backend/tests/test_ml_retention.py` and `seed_demo.py`.

### 10.3 Shared wearable fatigue classifier

#### 10.3.1 Dataset and split (`fatigue_model/`)

- **Source:** repository documentation identifies Zenodo/Evidation daily wearable activity + one-click surveys; likely record [Di Lascio et al., Zenodo 8018238](https://zenodo.org/records/8018238), based on cohort and modalities. Exact raw filenames, dataset version/checksum and redistribution licence must be verified against original archive before publication (`day_activity_features.csv` + `daily_surveys_one_click_responses.csv`).
- **Join rule:** Each survey's `tired_yesterday` response (submitted on `survey_date`) is inner-joined to the participant's wearable day `survey_date − 1 day`. All mood/stress/pain/depression columns are excluded.
- **Engineered dataset:** **5,326 rows**, **16 features** (`fatigue_model/docs/eda/eda_report.txt`), zero missing cells in the committed engineered data after upstream imputation. The final benchmark must be rerun after split-aligned preprocessing (see below).
- **Target class distribution (5,326 rows total):**

| Code | Label | Total count (%) | Test split count (n = 1,052, 40 participants) |
|---|---|---|---|
| `0` | `not_at_all` | 1,162 (21.8 %) | 226 (21.5 %) |
| `1` | `a_little_bit` | 1,864 (35.0 %) | 366 (34.8 %) |
| `2` | `somewhat` | 1,019 (19.1 %) | 205 (19.5 %) |
| `3` | `quite_a_bit` | 835 (15.7 %) | 167 (15.9 %) |
| `4` | `very_much` | 446 (8.4 %) | 88 (8.4 %) |

- **Split:** `StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)` grouped by `user_id`; first fold held out (**1,052 test rows across 40 unseen participants**; 0 participant overlap in that final split).

**Methodological defect [REQUIRED]:** `fatigue_model/src/preprocessing.py` drops missing labels, samples 80% participants and imputes using those participants, then recombines splits before feature engineering. `train_random_forest.py` creates a different StratifiedGroupKFold split. Some final held-out participants may have contributed to upstream imputation medians. This is a leakage risk despite final participant disjointness. Redo from raw joined data with missing values intact; freeze final group split first, fit all imputers/feature-selection operations using train folds only, and use validation only for selection. Do not treat the existing figures as a clean independent estimate until rerun. `dataset_schema.md` is also stale: code drops missing labels and orders somewhat before quite_a_bit; reconcile against survey dictionary. The likely source includes adult clinical and healthy subgroups, not a verified student cohort; report domain shift and optional input coverage.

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

**Top 5 Gini feature importances (`random_forest_feature_importance.csv`):** `peak_activity_intensity` (0.0784), `sedentary_minutes` (0.0764), `sleep_duration_min` (0.0745), `hr_mean_bpm` (0.0714), `total_steps` (0.0711) — importances are nearly uniform across all 16 features (range 0.0371–0.0784), showing dispersed model importance; impurity importance alone does not establish absence of a true predictor, nor a causal effect. The target is retrospective same-day tiredness linked to the following day’s survey, not a validated prospective readiness target.

### 10.4 Leakage and conformal verification

- **OULAD leakage suite (`oulad_results.json` / `oulad_results_vle.json`):**
  - Point-in-time audit: **PASS** (0 ordering violations; `target_score_in_features=false`, `final_result_in_frame=false`, 0 infinite values).
  - Independent spot recomputation (100 rows): **PASS** (`max_prior_n_diff=0`, `max_prior_mean_diff=0.0`, `max_prior_last_diff=0.0`).
  - Future-row invariance (60 % future strip, 80,470 comparable rows): **PASS** (`max_numeric_abs_diff=0.0`, `categoricals_identical=true`).
  - Negative controls: target-score probe flagged (R² = 1.0000); future-mean probe flagged (R² = 0.5790 / 0.5821).
- **Conformal interval self-check (`score_model/tests/test_intervals.py`):** Verifies group-wise coverage in (0.78, 0.82) on heteroscedastic synthetic groups (n = 20,000), pooled fallback for rare groups, and [0, 100] clipping.
- **Backend leakage tests (`test_context_builder.py`, `test_ml_retention.py`):** Verify future rows do not alter snapshots, submitted attempts exclude themselves, and chronological expanding-window fits never read future rows.

---

### 10.5 Meaning-preservation benchmark

Source: `meaning_eval/evaluation_report.md` and `evaluation_results.json` (committed run 2026-12-16T10:25:14Z).

| Metric | Reported result |
|---|---:|
| Claims | 56 (8 per category, seven categories) |
| Engine | TF-IDF + deterministic rules fallback |
| 3-class accuracy | 100% (56/56) |
| Macro precision / recall / F1 | 1.00 / 1.00 / 1.00 |
| False alarm rate on supported claims | 0/8 (0%) |
| Binary issue-detection F1 | 1.00 |

Confusion matrix (actual rows, predicted columns):

| Actual | Supported | Contradicted | Insufficiently supported |
|---|---:|---:|---:|
| Supported | 8 | 0 | 0 |
| Contradicted | 0 | 30 | 0 |
| Insufficiently supported | 0 | 0 | 18 |

The seven categories: supported, contradicted, insufficiently supported, number/unit change, negation change, condition change, technical-term change. The local NLI model was unavailable (torch missing); **this is not a 100% result for the hybrid engine**. Structured development claims cover targeted rules and may be correlated with implementation choices; do not report the result as external textbook generalization or independently human-annotated accuracy. Run rules-only, NLI-only and combined on a frozen independently annotated set (§18).

### 10.6 Evidence boundaries at a glance

| Component | Evidence class | Research conclusion |
|---|---|---|
| OULAD | External retrospective test; student-disjoint, chronological cohorts | Strong relative MAE improvement for this dataset/task only; VLE increment small |
| Shared fatigue RF | External reported participant holdout, preprocessing split inconsistency | Weak signal; corrected evaluation required; no student or clinical validation |
| Meaning checker | Constructed 56-claim development benchmark, rule-only | All benchmark labels matched; external/NLI validation pending |
| Runtime score/retention/ranking | Source, automated tests and synthetic fixtures | Implementation feasibility only; no real cohort performance result |
| OCR/RAG/timetable | Code and deterministic integration tests | Functional capability; extraction/groundedness quality and latency [TBD] |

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
| `pages/DashboardPage.jsx` | Calls `/api/dashboard-stats`, `/api/dashboard-meta`, `/api/syllabuses`, `/api/summaries`, `/api/model-status`. Displays model status summary, ranked/fallback study windows (`today`/`tomorrow`/`week`), PendingTasksPanel, context cards, PDF drag-drop upload + job polling + subject confirmation dialog, saved summaries, and `DelayedQuizPanel`. |
| `pages/StudyLogPage.jsx` | Calls `/api/dashboard-meta`, `/api/study-sessions`, `/api/candidate-sessions`, `/api/syllabuses`. Renders pending candidate session confirmation/dismissal, manual study-session & optional sleep/fatigue-input form, session review modal, and link to `/quiz-setup`. |
| `pages/QuizSetupPage.jsx` | Calls `/api/syllabuses`, `/api/score-predictions`, `/api/summarize-material`, `/api/summaries`, `/api/generate-quiz`, `/api/content-reports`. Hosts subject/file selector, summary generator & saver, quiz generator, pending forecast picker, and `MeaningCheckerPanel`. |
| `pages/QuizPage.jsx` | Renders MCQ questions from router `location.state`, answer reveal, per-question reporting (`/api/content-reports`), score submission (`/api/submit-quiz-score` or `/api/delayed-quizzes/<id>/submit`), perceived difficulty, and optional delayed quiz scheduling. |
| `pages/SimulatorPage.jsx` | Calls `/api/dashboard-meta`, `/api/syllabuses`, `/api/quiz-history`, `/api/study-sessions`, `/api/score-predictions`, `/api/predict-instant`, `/api/retention-scenario`, `/api/predict-delayed-retention`, `/api/model-status`. Displays subject score simulator + 80 % interval + SHAP/linear diverging bar chart + 08:00–22:00 Chart.js line sweep, delayed retention simulator + 1/3/7/14-day curve, and overall 4-component scenario index with weight controls. |
| `pages/AnalyticsPage.jsx` | Calls **only `/api/quiz-history?limit=all`**. Displays KPI cards, subject & immediate/delayed filters, Chart.js chronological `Line` chart, 5-bin score `Bar` chart, and latest-30 attempt table. |
| `pages/TimetablePage.jsx` | Calls `/api/academic-schedules`, `/api/upload-schedule`, `/api/academic-schedules/<id>/confirm\|events`, `/api/academic-events/<id>`. Weekly timetable grid, draft variant selector, inline row editor with conflict feedback, term date range, manual event creation, PendingTasksPanel. |
| `pages/CommutePage.jsx` | Calls `/api/commute/*`, `/api/commute`. Interactive Leaflet map (home/college pins + route line), Photon/Nominatim/TomTom geocoding search, ETA estimator, Mon–Fri return-departure planner, trip history CRUD, webhook snippet. |
| `pages/SettingsPage.jsx` | Calls `/api/profile`, `/api/export-data`, `/api/account`. Profile/timezone/privacy toggles, `HealthConnectionPanel`, JSON export download, account deletion confirmation modal. |
| `components/DelayedQuizPanel.jsx` | Lists due/pending/completed/missed delayed quizzes (`/api/delayed-quizzes`), schedules new checks, generates de-duplicated quizzes (`/generate`), dismisses items. |
| `components/HealthConnectionPanel.jsx` | Displays provider status (`mock`, `health_connect`, `google` 501 notice), connect/sync/disconnect controls, and feature coverage. |
| `components/PendingTasksPanel.jsx` | Shared task list/create/edit/complete/reopen/delete UI; calls task API and shows counts/known effort. |
| `components/MeaningCheckerPanel.jsx` | Calls `/api/check-meaning` and `/api/revise-simplification`; displays advisory notice, claim-level badges (`supported`, `contradicted`, `insufficiently_supported`), rule flags, source evidence, and content reporting. |
| `components/Navbar.jsx`, `AuthGuard.jsx`, `LoadingSpinner.jsx`, `NoiseOverlay.jsx` | Responsive top nav (horizontal scroll < 1,080 px), route protection, loading indicator, subtle grain overlay. |

---

## 12. Test inventory

### 12.1 Backend test suite (`backend/tests/`, 16 modules)

The counts below for the original 15 modules are from the v2.0 inventory, not a current pytest collection. Six new test functions have been added. Run `pytest --collect-only backend/tests` and then the full suite to establish the pinned revision result.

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
| `test_tasks_ocr_ranking.py` | 6 functions | Task CRUD/isolation, point-in-time tasks, workload, model-ranked/fallback windows, demo/dashboard data, scanned OCR (conditional real engine) and meaning harness |
| `test_vector_store.py` | 3 | User-scoped ChromaDB indexing/retrieval/per-file delete, embedding dimension mismatch rejection, separate collection per `(model, dims)` (**skipped via `importorskip("chromadb")` if `chromadb` is absent**) |

### 12.2 Standalone ML verification

- `meaning_eval/evaluate_meaning_checker.py`: generates JSON and Markdown report for the 56 claims, compares rule-only with combined when optional NLI is available.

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

- **Data minimisation:** Pseudonymous `student_id`; no email or real name required and no intentional runtime mood/stress or raw GPS trace collection; precise home/college pins, health records and free-text documents remain sensitive.
- **User agency:** Opt-in/pause for commute tracking; explicit connect/disconnect (with record deletion) for wearables; JSON export and account/vector deletion with known pending-task omission and best-effort file/vector cleanup. Fix before pilot.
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
| **LIM-06** | ML / Unvalidated | **Deterministic & heuristic modules lack validation.** Workload weights (8 / 20 / 12), independent meaning-checker generalization, and Gemini Vision timetable extraction accuracy have not been evaluated against external human ground truth. | Must be reported as unvalidated heuristics/prototypes. |
| **LIM-07** | Backend / API | **Delayed-quiz interval mismatch.** `POST /api/delayed-quizzes` restricts `interval_days` to `{1, 3, 7, 14}`, whereas `POST /api/submit-quiz-score` accepts any `schedule_delayed_days ∈ (0, 90]`. | Inconsistent API constraints across two scheduling entry points. |
| **LIM-08** | Backend / Time | **UTC vs server-local date boundaries.** `as_of` and `created_at` are UTC strings (`YYYY-MM-DD HH:MM:SS`), while `calculate_workload_metrics`, `dashboard_meta`, `retention_scenario`, `health_sync`, and `DashboardPage.planParams` use local `date.today()` / browser `Date`. | Off-by-one-day boundary drift can occur near midnight UTC in non-UTC timezones. |
| **LIM-09** | Backend / State | **In-memory upload jobs & dev server.** `upload_jobs` and `_QUOTA_GUARD` live in process memory; `app.py` runs Flask `debug=True` on `0.0.0.0` with a fallback development `SECRET_KEY`, no CSRF, and no login throttling. | Unsuitable for multi-worker or public deployment without hardening (§13.2). |
| **LIM-10** | Backend / Concurrency | **On-request refitting & SQLite defaults.** Models refit on every forecast request; `PRAGMA foreign_keys` is not enabled; `SQLAlchemy` is in `requirements.txt` but unused. | Request latency grows with history; orphaned references are prevented only by application logic. |
| **LIM-11** | Frontend | **Minor UI/font inconsistencies.** `App.css` references `Manrope` without loading it in `index.html`; `StudyActivityTracker` polls candidate sessions into unused local state while confirmation happens on `/log`; `QuizCheckPage.jsx` is unrouted. | Visual fallback to system sans-serif; minor dead frontend code. |
| **LIM-12** | Integrations | **Absent companion & cloud health.** Android companion app (Health Connect push + geofence commute) and Google Health OAuth/pull (`501`) remain unbuilt; study-window score ranking is implemented but not validated. | Hardware/mobile telemetry flows are tested only via API mocks and contracts. |

---

Additional v2.1 limitations:

| ID | Category | Finding | Impact |
|---|---|---|---|
| LIM-13 | Privacy | Pending tasks omitted from export/delete in `routes_profile.py`; SQLite foreign keys disabled | Incomplete export, orphaned task records on deletion |
| LIM-14 | ML / Leakage | Preprocessing participant split differs from RF/LR final split | Held-out participants may contribute to median imputation; rerun needed |
| LIM-15 | ML / Selection | Learned model chosen even when baseline MAE is lower; selection and interval residuals overlap | Overfitting/optimistic performance and uncertain interval coverage |
| LIM-16 | Ranking | Single base scenario and viewed-date workload used for every candidate; subject eligibility mismatch possible | Multi-day ranks may ignore actual day workload; past slots may remain |
| LIM-17 | Time / Provenance | Schedule/current task state and health backfills not fully versioned; snapshots at quiz submission whereas forecast may be earlier | Historical replay can use later-known context, and evaluation can answer a different horizon |
| LIM-18 | Measurement | Score accepted from client; questions may differ in content/difficulty; delayed quizzes use new items | Not a standardized learning or knowledge-retention measure; verify scoring and comparability |
| LIM-19 | Task workload | Due date not used for point allocation; mixed missing effort ignores unspecified effort; tasks may duplicate deadlines | Heuristic may not represent true burden |
| LIM-20 | External evaluation | OCR, timetable extraction, and RAG quality/latency unmeasured; meaning benchmark small and constructed | Cannot claim robust multimodal/document or semantic accuracy |

---

## 15. Roadmap

### 15.1 P0 — required before formal student pilot

The following are **requirements, not implemented changes** in v2.1. Do not represent them as complete in a paper.

| ID | Change | Acceptance criteria |
|---|---|---|
| FIX-01 | Fatigue leakage-safe data pipeline | Freeze participant IDs and group partitions before imputation/feature selection; drop invalid/missing targets; fit imputer within training folds only; export manifest, overlap=0, rerun all baseline models, confusion matrices and CIs on held-out groups. Reconcile dataset licence/source. |
| FIX-02 | Baseline eligibility and safe output | Same chronological evaluation rows for baselines and learned candidates; allow last/subject/topic-mean to win; publish source, decision metric and sample counts. If improvement gate not met, serve best baseline (labelled), or withhold personalized output. No false personalized claim. |
| FIX-03 | Data rights and isolation | Add `pending_tasks` to export and deletion; enable FK integrity with tested migration; test two users, export completeness, deletion of all target user records and vectors, no modification to other user. Surface cleanup failures and provide verified retry/reconciliation. |
| FIX-04 | Prediction-time contract | Store prediction instant, target assessment/session identifier, source availability timestamp and immutable snapshot; validate explicit joins. Ensure fields used at serving existed by the same forecast cutoff in historical training. Tests for later schedule edits, task reopen/delete, backfilled health, UTC/Asia-Kolkata day change and equal timestamps. |
| FIX-05 | Delayed score semantics | Capture initial-quiz-time context for forecasts made then; use known future calendar constraints only if available at prediction time. Store actual elapsed delay; compare equivalent topic/assessment difficulty; validate no future outcomes. Align interval API policies. |
| FIX-06 | Intervals and calibration | Separate model-selection and calibration errors from final evaluation in forward-chaining/outer holdout. Apply signed bias correction estimated only from earlier matched forecasts; calibrate on equally corrected predictions. Withhold or label uncertain intervals when evidence too small. Report empirical coverage/width across sample buckets. |
| FIX-07 | Security and consent | Disable exposed debug server; require deployment secret and secure cookies/TLS; CSRF, auth rate limits, password policy; explicit external Gemini consent and independent health/commute opt-ins. Test access revocation and privacy handling; no production or compliance claims. |

### 15.2 P1 — improve reliability and scientific usability

| ID | Change | Acceptance criteria |
|---|---|---|
| FIX-08 | Candidate-specific ranking | Generate future-only feasible windows; compute workload per candidate date from information available now; reuse subject validation; add date-aware tests; retain transparent chronological fallback. Rank alternate windows, not a guaranteed schedule or causal gain. |
| FIX-09 | Scenario index | Relabel as an experimental *study-context suitability index* (not retention), explicitly document overlapping inputs, or remove redundant components; preserve actual delayed-score model separately. Fit weights only on a justified target and independent data. |
| FIX-10 | Readiness gate | Allow score/retention/ranking with readiness absent; show feature coverage and provenance, avoid presenting 1/16-entry predictions as reliable; exclude readiness by default from research model until leakage-corrected evaluation/ablation supports inclusion. |
| FIX-11 | Reliability and model lifecycle | Cache fitted models keyed by data/schema/model revision and subject; invalidate on relevant new/edited records; keep registry and separate calibration provenance. Measure p50/p95 latency and memory; use persistent upload jobs, timeout/recovery, DB WAL and remove unused deps. |
| FIX-12 | Research benchmark expansion | Independent claim labels, OCR CER/WER, timetable field accuracy, RAG groundedness/citation correctness. Seeded data remains demo-only. Record outputs and reproducible versions. |
| FIX-13 | Longitudinal pilot and analysis | Institutional/ethics approval where required, informed consent, protocol lock, participant-level splits and pre-registered comparisons (§18). Report negative/null findings; collect only necessary data. |

### 15.3 P2 — external integrations and longer-term work

- Android companion app for Health Connect and geofence-derived trip events, with real-device testing and consent.
- Google Health OAuth integration after verifying eligibility and scopes. Current provider returns 501.
- Supervised personal fatigue adaptation only if appropriate participant labels and generalization evidence exist; otherwise retire dead code.
- Further prospective efficacy study, validated learning outcome instruments, and scalability/security review. Avoid adding unrelated features until evaluation is completed.

---

## 16. Research claims register

This register states explicitly what a technical report, thesis, or research paper derived from this repository **can** and **cannot** claim as of commit `622bcc5`.

| Topic | What CAN be claimed (with evidence) | What CANNOT be claimed |
|---|---|---|
| **Architecture & system** | CogniSync implements an end-to-end local full-stack study workspace (React 18, Flask, 17-table SQLite, 60 static route decorators, ChromaDB RAG, Gemini Vision timetable parser, canonical point-in-time `context_builder`). | Cannot claim production scalability, multi-tenant hardening, or live Android/Google Health end-to-end operation. |
| **Point-in-time & leakage control** | Training and serving share `context_builder.build_score_context`, freezing `feature_snapshot` at submission time; automated backend tests and the OULAD leakage suite (0 violations, 0.0 diff on spot recomputation and 80,470-row future-invariance check, negative probes flagged) report zero violations in the tested OULAD checks and test cases; this is not proof of all runtime paths. | Cannot claim immunity to timezone, late imports, mutable source states or training-vs-forecast timing mismatches. |
| **Next-quiz score model** | On the offline OULAD benchmark (`n = 38,112` test attempts, 6,757 unseen students), XGBoost (audited point-in-time benchmark) achieves MAE 9.886 [9.763, 10.004] vs 12.979 for last-score (+23.8 % reduction), passing the ≥ 3 % gate; split-conformal 80 % intervals achieve 78.5 % overall test coverage. In CogniSync, per-student expanding-window model selection, 80 % conformal intervals, SHAP/fallback attributions, and residual bias calibration are implemented and unit-tested. | **Cannot claim** that OULAD accuracy transfers to CogniSync students, **cannot claim** any real-student CogniSync MAE/RMSE/coverage, and **cannot claim** causal effects from SHAP attributions. |
| **Delayed-retention model** | Scheduling, de-duplicated delayed question generation (Jaccard ≥ 0.78 filter), delayed attempt persistence, and per-student `Ridge` forecasting (`n ≥ 6`) with 1/3/7/14-day curves are implemented and exercised on synthetic data. | **Cannot claim** empirical retention-prediction accuracy or superiority over immediate-score/mean baselines on real learners. |
| **Fatigue / readiness model** | A 16-feature Random Forest evaluated from a 5,326-row wearable+survey dataset reportedly achieves 35.1 % accuracy and 25.5 % balanced accuracy across 40 held-out participants (1,052 rows), and is surfaced with explicit coverage reporting and an experimental flag. | **Cannot claim** accurate or clinically valid fatigue detection; accuracy is nearly indistinguishable from the 34.8% majority-class baseline; preprocessing split risk must be fixed and metrics rerun. |
| **Retention scenario index** | Provides a transparent, configurable 4-component composite (`0–100`) that withholds output when components are missing and explicitly flags workload/commute double-counting. | **Cannot claim** that the index is a trained delayed-retention predictor or that counterfactual changes causally improve retention. |
| **Meaning checker & timetable extraction** | Rule-plus-optional-NLI checking and multimodal timetable extraction are implemented. The structured rule-only meaning benchmark reports 56/56 and macro-F1 1.00. | Cannot claim external semantic accuracy, NLI results, or timetable extraction accuracy without independent evaluation. |
| **Study-window ranking** | Conflict-free candidate enumeration and score-based ordering with fallback are implemented. | Cannot claim better retention, better study times, recommendation effectiveness or causal effects. |
| **OCR and tasks** | Lazy OCR fallback and user-managed pending-task workload contribution are implemented. | Cannot claim universal scanned-PDF accuracy, optimized task scheduling or validated workload weights. |
| **Privacy & exclusions** | Runtime schema and interfaces do not intentionally collect mood, stress, or raw GPS traces, and implement export and deletion for original user-scoped tables, with pending-task omission and best-effort vector/file cleanup. | Cannot claim complete data erasure/export, formal compliance or in-UI consent for Gemini API data transmission. |

---

## 17. Documentation vs code reconciliation

The previous PRD referenced `b60affd`. Latest main `622bcc5` is four commits ahead; README and HANDOFF substantially reconcile earlier documentation drift. The following changes supersede v2.0 descriptions.

| Area | v2.0 | Current pinned revision |
|---|---|---|
| PDF workspace | Selectable text only for study PDFs | RapidOCR/Tesseract lazy fallback for blank-text pages, bounded OCR, `ocr_used` provenance |
| Pending tasks | Workload placeholder fields | 17th table, `routes_tasks.py`, UI panel, estimated effort and points, context filtering; privacy lifecycle gap |
| Recommendation | Availability only, ranking planned | Score-ranked candidates and chronological fallback; not efficacy-validated |
| Workload | Classes/exams/deadlines | Additional pending-task points; fixed heuristic defaults |
| Meaning checker | No evaluation artefacts | `meaning_eval/`: 56 constructed labelled claims, rule-only benchmark 100%, NLI unavailable |
| Manual timetable addition | Active edit conflict checks | Overlap rejection also on adding a confirmed active-variant period (PR #5) |
| Test suite | 15 modules; historical 66 tests | 16 modules; six new test functions; exact current collection and pass results pending |
| README / HANDOFF | Earlier documents described missing functionality | Updated with task/OCR/ranking/meaning benchmark; source remains authoritative |
| Mobile/Google Health | Absent end-to-end integration | Still absent; server contracts and mock provider only |

Key source anchors: [comparison](https://github.com/mins-code/Personalized-Digital-Twin/compare/b60affd...622bcc5), [models.py](https://github.com/mins-code/Personalized-Digital-Twin/blob/622bcc55b3dcd1c2dfe1bb32772bd0f7af5f623a/backend/models.py), [context_builder.py](https://github.com/mins-code/Personalized-Digital-Twin/blob/622bcc5/backend/context_builder.py), [routes_tasks.py](https://github.com/mins-code/Personalized-Digital-Twin/blob/622bcc5/backend/routes_tasks.py), [routes_profile.py](https://github.com/mins-code/Personalized-Digital-Twin/blob/622bcc5/backend/routes_profile.py), [rag_engine.py](https://github.com/mins-code/Personalized-Digital-Twin/blob/622bcc5/backend/rag_engine.py), [meaning benchmark](https://github.com/mins-code/Personalized-Digital-Twin/blob/622bcc5/meaning_eval/evaluation_report.md).

---

## 18. Research evaluation protocol and publication plan [PROPOSED unless explicitly reported]

This section is an actionable study protocol for reports and paper preparation, not a claim of a completed study. Freeze the protocol, corrected code revision, inclusion rules, primary outcome, comparison gates and analysis plan before looking at held-out outcomes. Negative and inconclusive results are reportable. Refer to the existing `score_model/docs/benchmarks/evaluation_protocol.md` for the earlier workstream protocol and §15 for implementation prerequisites.

### 18.1 Research scope and paper identification

**Proposed primary paper title:** CogniSync: A Context-Aware Personalized Student Digital Twin for Academic Performance Prediction and Adaptive Study Planning.

**Alternative system-oriented title:** CogniSync: An Explainable, Feedback-Driven Student Digital Twin for Learning Analytics and Study Planning.

**Keywords:** student digital twin; educational data mining; learning analytics; personalized score prediction; delayed retention; uncertainty estimation; study-window recommendation; retrieval-augmented generation; point-in-time evaluation.

**Aim:** investigate whether historical academic outcomes combined with contemporaneously available student study context yield useful, calibrated forecasts and actionable feasible-window ordering. The proposed study evaluates prediction and usability; it does not establish a causal benefit of changing study time without a separate controlled intervention.

**Candidate contributions** (novelty to be substantiated through §19):
1. An implemented student-controlled, event-updated representation combining academic, behavioral, scheduling/logistical and optional wearable context, with explicit missingness/provenance.
2. A chronology-aware per-subject forecast-and-feedback loop with baseline comparison, abstention and uncertainty; future work strengthens selection and calibration.
3. A schedule-constrained prediction-based ranking component with cold-start availability fallback and non-causal scenario analysis.
4. Integration of delayed-outcome collection and document-grounded educational content with advisory meaning-preservation checks.
5. A reproducible external score benchmark and a documented separation between external, synthetic, structured development benchmark and real-cohort evidence.

The core paper should emphasize items 1–3. Delayed retention can be a secondary experiment; OCR, RAG and meaning checker are supporting system evidence or a separate paper. Do not claim first-ever educational digital twin or novel ML algorithms: the underlying regression, trees, RAG and attribution methods are established.

### 18.2 Dataset register and data cards

| Dataset / source | Role and granularity | Citation / verification | Current availability and restrictions |
|---|---|---|---|
| OULAD | Assessment attempts, course metadata, historic VLE engagement; rows clustered by student. External offline benchmark | Kuzilek et al. [2]; dataset DOI 10.6084/m9.figshare.5081998.v1; CC BY 4.0 per source | Public. Preserve original attribution. 139,204 eligible attempts, 38,112 held-out attempts in current benchmark; not the CogniSync user population. |
| Wearable activity and one-click tiredness survey | Participant-day, retrospective tiredness category; 16 engineered features | Repository `fatigue_model/docs/dataset_schema.md`; likely Di Lascio et al. [9]. Confirm archive filenames, source/version, licence and permitted public redistribution; do not assert identification as definitive. | Raw/processed files in repository. 5,326 engineered rows. Cohort mismatch and split-alignment risk; not clinical validation. Audit/remove excluded survey fields from redistributed working datasets. |
| Meaning-eval benchmark | Source passage / simplified claim pair; three labels, seven categories | `meaning_eval/labelled_claims.json` + report, pinned commit | 56 constructed cases; annotation origin/reviewer and rights to text must be documented. Development benchmark; independent test pending. |
| CogniSync synthetic demo | Synthetic database, integration checks, screenshots | `backend/seed_demo.py`; RNG/config manifest | Demo only; must not be combined with real outcome metrics or portrayed as empirical student data. |
| Prospective CogniSync cohort | Consented students, timestamped sessions, immediate and delayed quiz outcomes, planned/actual context and recommendations | Protocol identifier, institution, collection dates, consent version and approved data dictionary [TBD] | Not present in repository; restricted, de-identified research extract only; no raw study files, exact pins, identifiers or health histories in public repository. |
| Independent content/timetable test corpus | PDF/scan pages, claims, questions, timetable events and reference transcriptions | Source, permission/licence, domain, annotators, frozen hashes [TBD] | Collect public/licensed or consented materials; keep held-out documents separate from tuning. |

For each dataset deliver a data card containing: source URL/DOI, version/licence, original/eligible cohort counts and attrition, units and label timing, schema, exclusions with reasons, missingness by variable/partition, duplicate treatment, temporal coverage, split parameters, transformations fitted on train only, and limitations. Preserve non-identifying manifest, script revision and data hash. Do not publish sensitive raw rows in Git.

**OULAD population:** the source describes 32,593 learners, 22 course presentations and aggregated VLE records [2]. These are overall dataset counts; the repository's benchmark eligibility and split counts in §10 apply to assessment attempts and subsets, not all original participants.

### 18.3 Pilot design and outcome definitions

Proposed feasibility starting point (not an achieved sample size or statistical power claim): recruit consenting adult higher-education students from willing cohorts; a 4–6 week longitudinal pilot with approximately 20–30 volunteers and regular linked quiz attempts can reveal collection and workflow problems. Aim for at least 10 linked immediate attempts per subject and six matured delayed outcomes among returning participants, but do not force unrealistic quiz burden or imply these thresholds guarantee adequate modelling. Determine formal confirmatory sample size from pilot variance, participant clustering, attrition, effect-size threshold and a power calculation before a larger study. Record actual recruited/consented/active/eligible/completed counts and withdrawal/missingness. Do not exclude cold-start users from the reported system coverage.

**Unit of analysis**: participant for uncertainty and participant-disjoint generalization; repeated assessment attempts nested within participant and subject. Define an immediate outcome as percentage correct on a fixed, verified quiz; define delayed outcome as percentage correct on a parallel, topic-aligned quiz observed after measured elapsed delay. This is an operational recall/retention proxy, not a direct measurement of cognitive state. Evaluate consistency of topic/difficulty and record intervening study exposure. Use standardized question count and validated answer keys where practical; do not confound generated question difficulty with learning.

**Prediction-time schema (required before pilot):**

| Field | Purpose |
|---|---|
| pseudonymous study_id, subject_id, topic_id | Stable joins; identifiers not model predictor by default |
| forecast_id, target_attempt_id / planned quiz id | One forecast → matching intended outcome; avoid nearest-arbitrary quiz closure |
| prediction_at_utc, target_horizon, source_available_at_utc | Explicit timing, consistent train/serve horizon; exclude unavailable records |
| immutable feature vector + version, missingness/provenance | Reproducible inputs; capture before outcome |
| session_id, quiz_form/version, difficulty, item_count | Link forecast to intended assessment and control quiz comparability |
| raw and corrected forecast, chosen model/fallback, interval, calibration sample count | Audit model selection, calibration, coverage and abstention |
| actual score, actual attempt/label release timestamp, delayed elapsed interval | Outcomes only after forecast; actual delay distinct from planned delay |
| candidate window set, rank, policy, eligibility reason, accepted/completed, outcome | Offline replay and prospective ranking study |
| missingness/reason, withdrawal and delete bookkeeping | Attrition reporting and ethical governance |

For the primary score experiment, fix the forecast instant (e.g., before the quiz starts after a confirmed study session). If studying a *planned future* session, define a separate horizon and use only data available when planning. Do not mix it with submission-time features. For delayed predictions issued at the initial quiz, only initial-quiz-time context and known prospective schedule data are allowed. Capture earlier forecasts before any labels are visible.

### 18.4 Splits, leakage and statistical methodology

- **Outer evaluation:** predefine calendar/cohort holdout and participant-disjoint global-model evaluation. For personalization, evaluate within-person chronologically using forward chaining (not random row splits); known earlier attempts may be used for personalization, never later attempts. Hold out students from global model development when assessing cold-start cross-person generalization.
- **Inner model selection:** compare naive baselines and candidate models on identical historical windows; fit scaler/imputer/selection exclusively within each training fold; do not use final held-out data for model or threshold tuning. Track failures as such, not silently as model successes.
- **Calibration:** reserve independent later chronological calibration window (or prospectively defined rolling calibration) with errors from the same final decision and bias-correction procedure. Evaluate on subsequent held-out outcomes. Small calibration sets should yield withheld/qualified ranges rather than guarantees. Exchangeability or stability assumptions must be discussed, especially with sequential learner changes and cohort shift [6].
- **Leakage tests:** (i) target and future-label probes must fail tests, (ii) future-record deletion/mutation leaves earlier snapshots/predictions unchanged, (iii) explicit availability timestamps for schedule/tasks/wearables, (iv) imputer fit partition manifest and zero unintended participant overlap, (v) correct tie handling and timezone boundaries, (vi) duplicated quiz/form detection, (vii) delayed labels only after they mature. Preserve original OULAD leakage suite.
- **OULAD caveat:** original benchmark treats a prior score as available on its submission day, not actual grade release; target horizon is deadline minus seven days, not a study session. Validation residuals are obtained with train-only fit while final test predictions use train+validation refit; report measured coverage, not an exact split-conformal guarantee. Future confirmatory analyses should align label availability and calibration model.
- **Statistics:** report point estimates, n attempts, n participants, group sizes and 95% participant-cluster bootstrap CIs (1,000 or more draws; seed recorded). For comparison use paired bootstrap of baseline-minus-candidate MAE on identical held-out predictions, not overlap of separate CIs. Use participants as resampling clusters; stratify/report early vs mature history, assessment type, domain, modality, coverage and attrition where sufficiently populated. Exploratory subgroup findings should be marked and protected from reidentification. Predefine primary endpoint and secondary analyses; do not cherry-pick statistically favorable seeds.
- **Fairness:** measure errors/coverage across relevant voluntarily provided, approved strata where sample sizes protect privacy; external OULAD demographic predictors are not automatically permissible runtime inputs. Report demographic use in external benchmark; perform without-demographics ablation. Avoid using a sensitive factor as a causal or prescriptive lever.

### 18.5 Experiment matrix and priority

| ID / priority | Question and setup | Baselines / variants | Primary metrics and decision | Status |
|---|---|---|---|---|
| E01 / core | External assessment-score benchmark using OULAD fixed split | History mean, last score, Ridge, RF, XGB | MAE/RMSE/R²/bias, clustered CI, coverage and width; gate ≥3% lower MAE vs last score | [REPORTED] results §10.1, rerun for exact revision |
| E02 / core | Incremental external VLE contribution | Core vs core+VLE on same rows | Paired ΔMAE, RMSE, cost; test whether small increment exceeds uncertainty | Existing metrics reported, paired CI [TBD] |
| E03 / core | Actual CogniSync context ablation | History only, study timing/duration/difficulty, workload/tasks, commute, manual sleep, wearable readiness sequentially | Paired MAE, coverage, missingness; compare best true baseline | [TBD] |
| E04 / core | Personalization and cold start | Last score, topic/subject mean, global model, per-subject personal model, shrinkage/hybrid if measured | MAE by eligible sample bucket and participant; fallback/coverage; global/person unseen vs warm | [TBD] |
| E05 / core | Forecast feedback | Uncorrected vs prior-residual corrected, same frozen forecasts | Signed bias, paired MAE, coverage and width; no fit on held-out outcomes | [TBD] |
| E06 / secondary | Delayed score prediction | Immediate score, running delayed mean, pre-specified simple decay baseline, Ridge | MAE/RMSE by delay, coverage of matured labels; compare on same item-aligned attempts | [TBD] |
| E07 / core/secondary | Candidate recommendation | Soonest feasible, fixed time-of-day heuristic, model score ranking | Offline rank metrics only with defensible relevance labels; prospective acceptance/completion within 24h; conflict violations = 0 | [TBD] |
| E08 / secondary | Fatigue model | Majority, LR, RF unweighted/balanced; sleep-only and full features; ordinal alternative | Balanced accuracy, macro-F1, ordinal absolute error and participant-clustered CIs; evaluate generalization and readiness contribution E03 | Existing weak reports; corrected rerun [REQUIRED] |
| E09 / secondary | Meaning checker | TF-IDF-only, targeted rules-only, NLI-only, combined | 3-class macro-F1, per-category recall, support false-alarm rate, annotator agreement and bootstrap CI by document | Structured suite [REPORTED]; independent test [TBD] |
| E10 / system | Timetable, OCR and RAG quality | Selectable-text vs scan OCR; Gemini extraction vs reference; RAG vs ungrounded control using same tasks | OCR CER/WER, event-field/exact-row precision/recall/F1, factual support, citation precision/recall, answer accuracy; latency/cost/failures | [TBD] |
| E11 / system | Reliability and UX | Local DB and external flows; fixed stress scenarios | p50/p95 latency, failure/recovery, completion, usability survey, data export/deletion completeness | [TBD] |

**Candidate study-window evaluation detail:** retrospective outcomes exist only for windows the student actually chose; no label for whether unchosen windows would have been better. Do not treat absent outcomes as negative rewards. Record candidates, decision policy and actual action prospectively. For causal effectiveness, conduct an approved randomized controlled comparison of recommendation policy against chronological availability with student autonomy preserved, preregister outcomes, and account for repeated measures, carryover and non-compliance. Otherwise describe acceptance and predicted associations only.

### 18.6 Metrics and gates

Primary regression metrics, on the same eligible test rows:
- MAE = mean absolute prediction error in score points.
- RMSE = square root of mean squared error.
- R² = 1 minus residual sum of squares divided by total sum of squares; may be negative on shifted cohorts.
- Bias = mean(predicted minus actual); negative = underestimation.
- Relative gain = 100 × (MAE_baseline − MAE_candidate) / MAE_baseline, defined when baseline MAE > 0.
- Interval coverage = fraction of observed outcomes within [lower, upper]; width = mean(upper − lower); report both and the number of intervals. A nominal 80% prediction interval is not an 80% confidence interval for a mean.
- Prediction availability = eligible outputs / all intended predictions, with cold-start and missing-feature reasons.
- Delayed follow-up coverage = observed matured delayed outcomes / all scheduled outcomes matured by cutoff; not-yet-due schedules excluded from denominator and missed outcomes reported separately.
- Classification: accuracy, balanced accuracy (mean class recall), macro-F1 (mean class F1), confusion matrix, false-alarm rate for supported claims; ordinal error for fatigue codes. NLI confidence is an engine output, not calibrated epistemic certainty.
- OCR: CER = edit distance at character level / number of reference characters; WER similarly at word level. RAG: relevance/Recall@k where labelled retrieval is available, fraction of factual claims supported, citation correctness and educator-rated answer reliability.
- Ranking: candidate coverage, acceptance/completion, NDCG@k/MRR only where a valid relevance judgement exists; do not fabricate unobserved labels. Report worst-case schedule conflict count and elapsed-window exclusion.

**Proposed decision gates (not measured):** preserve original ≥3% improvement vs last-score baseline for OULAD; for actual CogniSync require ≥3% improvement over the *best* prespecified baseline plus paired student-clustered CI of ΔMAE excluding zero, sufficient sample count, and no material coverage loss. If unmet, select baseline/fallback rather than claim personalized superiority. For intervals set an empirical tolerance around 80% before collection (suggest ±5 percentage points overall as a planning target with CI and subgroup/sample size caveats); do not declare pass from tiny buckets. For fatigue require improvement on both participant-level balanced accuracy and macro-F1 versus naive baseline and evidence of incremental score prediction benefit. For independent meaning test set gates before tuning; report supported-class false alarms and error examples, not merely aggregate accuracy. Report all gates including failures.

### 18.7 Ablation and reporting templates

**Runtime context ablation (all proposed; training and test rows held fixed where possible, report additional missingness/coverage separately):**

| Run | Input groups | MAE | RMSE | Bias | 80% coverage / width | Students / attempts | ΔMAE vs best baseline; 95% CI |
|---|---|---|---|---|---|---|---|
| B0 | Last score | TBD | TBD | TBD | TBD | TBD | — |
| B1 | Topic/subject mean | TBD | TBD | TBD | TBD | TBD | — |
| M0 | History only | TBD | TBD | TBD | TBD | TBD | TBD |
| M1 | M0 + timing, duration, difficulty | TBD | TBD | TBD | TBD | TBD | TBD |
| M2 | M1 + workload/tasks | TBD | TBD | TBD | TBD | TBD | TBD |
| M3 | M2 + commute | TBD | TBD | TBD | TBD | TBD | TBD |
| M4 | M3 + manual sleep | TBD | TBD | TBD | TBD | TBD | TBD |
| M5 | M4 + readiness (optional, corrected fatigue pipeline only) | TBD | TBD | TBD | TBD | TBD | TBD |
| M6 | M4/M5 + residual correction (winner selected in inner folds; same frozen test) | TBD | TBD | TBD | TBD | TBD | TBD |

Run candidate model-family comparisons with the same partitions, then test the model-selection policy as a separate pre-specified pipeline. Each report must identify feature/version, thresholds, training history buckets, fit/validation/calibration/test dates and sizes; use **TBD** until observed. For every E01–E11 experiment create JSON/CSV raw predictions (de-identified where applicable), model report, chart reproducibility script, split manifest, and error analysis.

**Independent annotation protocol (E09/E10):** sample diverse domains and documents, including supported low-overlap paraphrases, implicit contradictions, quantities/units, negation, conditions, technical-term changes, and genuinely insufficient evidence. Freeze train/development and test at the document level before rule tuning. Have two independent reviewers use a rubric and adjudicate disagreements; report class distribution, disagreement examples and Cohen's κ or another justified agreement statistic. Evaluate end-to-end retrieval-plus-checking separately from oracle-source checking to isolate retrieval errors. Test NLI-only explicitly; the existing harness compares rules-only and combined when NLI is available, so extend it for the NLI-only baseline.

### 18.8 Ethics, privacy, consent, and participant safety

These are design and research requirements, not a declaration of regulatory compliance:
- Obtain institutional ethics permission as applicable before recruitment or use of student/wearable records; enroll voluntarily with clear purpose and data use, non-coercive withdrawal, no academic penalty, opt-out without loss of basic study tools.
- Consent separately to study analytics, optional sleep/activity/HR processing, commute history and third-party Gemini processing; do not require wearables or location to participate. Explain limitations and experimental model nature before use.
- Use pseudonymous research identifiers separated from contact/consent records; access-control, encrypt transport/storage appropriate to environment, keep private dataset access restricted; no raw GPS traces requested or exact home/college pins, source documents, identifiers or health histories in public research artifacts. Pseudonymization is not anonymization.
- Establish data retention and erasure schedule with institution, including raw files, vectors, snapshots, model-derived records, exports and backups; disclose what can/cannot be withdrawn after aggregate analysis. Patch pending-task rights gap and test deletion before pilot.
- Do not infer or diagnose distress, mood, stress, disease, ability or academic worth. Never use predictions for punitive grading, admission or compulsory study allocation. Student chooses whether to act; low confidence/fallback visible.
- Record permissions for textbook materials and dataset redistribution; avoid uploading third-party restricted or sensitive materials without authority. Report data availability and ethical approval status accurately; no invented approvals.

### 18.9 Reproducibility and release verification

Run from a fresh checkout of the pinned repository, after local setup. Exact package versions and CLI flags should be preserved in the run manifest; install according to repository instructions. These are commands to execute and record, **not new results**.

```bash
git checkout 622bcc55b3dcd1c2dfe1bb32772bd0f7af5f623a
git rev-parse HEAD
python -m venv .venv
# Activate .venv according to platform, then:
python -m pip install -r requirements.txt
python --version
python -m pip freeze > environment-lock.txt
# Historical artefact reproduction only; correct partition defect before reportable rerun.
python fatigue_model/src/train_random_forest.py
python -m pytest --collect-only backend/tests
python -m pytest backend/tests
python score_model/tests/test_intervals.py
python meaning_eval/evaluate_meaning_checker.py
python score_model/src/oulad_benchmark.py --help
# Download licensed OULAD CSVs to score_model/data/raw/oulad/ (or pass --data-dir).
python score_model/src/preprocessing.py
python score_model/src/eda.py
# Output paths below are new scratch artifacts to avoid overwriting committed results.
mkdir -p research_runs
python score_model/src/oulad_benchmark.py --out-json research_runs/oulad_results.json --report research_runs/oulad_report.md --out-preds research_runs/oulad_test_predictions.csv.gz
python score_model/src/oulad_benchmark.py --with-vle --out-json research_runs/oulad_results_vle.json --report research_runs/oulad_report_vle.md --out-preds research_runs/oulad_test_predictions_vle.csv.gz
python backend/seed_demo.py
cd frontend-react
npm ci
npm run build
```

Use documented OULAD input files and flags (see `score_model/README.md`, benchmark script help and report) for both core and VLE configurations, preserving 2013B/2013J train, 2014B validation, 2014J test and seed 42. Retain current committed benchmark artifacts separately before rerunning; perform experimental fixes on a new pinned revision. Configure Gemini key and a unique Flask secret via local environment; never commit credentials. Verify live Gemini/ChromaDB, OCR provider, optional NLI presence, timetable and health contracts independently. Record test collection/pass/fail/skip counts and failure reason, frontend build, environment and actual latency; do not substitute mock test runs for external service evidence.

**Manifest (template):**
```yaml
run_id: TBD
commit_sha: TBD
dataset_id_version_hash: TBD
split_manifest_hash: TBD
prediction_instant: TBD
feature_schema_version: TBD
model_config: TBD
random_seed: 42
train_val_calibration_test_counts: TBD
participant_overlap_audit: TBD
software_hardware_environment: TBD
commands: TBD
metrics_and_ci: TBD
known_failures_and_exclusions: TBD
artifact_paths: TBD
```

**Research deliverables:** dataset cards, experiment logs and versioned configs, aggregate predictions/metrics, publication figures, literature matrix, evaluation protocol, consent/ethics material (restricted), and clean reproducibility instructions. Actual student data stays off the public repo. Use a code licence only after repository owner selects/approves one.

---

## 19. Literature review, research gap and preliminary references

### 19.1 Focused background (verified starting sources, not exhaustive)

**Student digital twins and learner modelling.** Kabashkin [1] describes an AI-enabled student twin framework with dynamic learner representation, competency-oriented pathways and feedback; its simulation uses synthetic students. CogniSync is not the first student digital twin: it differs in scope, using a working local study workspace, quiz-score and delayed-score proxies, contextual features and auditable forecast closure rather than an institution-wide competency ontology. Corbett and Anderson [3] and Piech et al. [4] represent established knowledge-tracing approaches, which model learner mastery/answer patterns from interaction sequences. CogniSync instead predicts subject-level aggregate quiz scores using sparse contextual records. The two tasks are not interchangeable; knowledge tracing is a possible future comparison only if aligned item-level data and skill tags become available.

**Learning analytics and performance modelling.** OULAD [2] provides a benchmark with prior assessments, enrolment and VLE data. Current CogniSync evaluation uses that separate retrospective task to compare score-prediction methods. Exact runtime study context and delayed quizzes require prospective collection, so benchmark success cannot demonstrate added value of sleep, commute, workload or readiness.

**Delayed retention.** Distributed-practice evidence [5] motivates measuring delayed outcomes and spacing, but current 1/3/7/14-day scheduling rules are product design choices, not optimized intervals. The model predicts a delayed quiz score; changes in generated questions and intervening practice can alter it. Study design must control or measure these factors.

**Uncertainty and interpretation.** Conformal prediction [6] provides a formal approach to prediction sets under appropriate assumptions. Chronological residual quantiles here are an implementation inspired by those ideas; sparse non-exchangeable individual histories, selection-residual reuse and bias correction demand empirical calibration. SHAP [7] supplies model attributions, not causal prescriptions or evidence that changing a feature improves outcomes.

**Document grounding and meaning preservation.** RAG [8] combines retrieval with generation to support access to external evidence; CogniSync uses retrieved passages and page references, but grounding is not a guarantee of accuracy. MultiNLI [10] exemplifies evaluation of textual entailment across genres; CogniSync’s claim-level rule/NLI check is advisory and must be independently evaluated on textbook simplification rather than assuming an external NLI benchmark transfers.

**Wearable fatigue.** Candidate dataset [9] describes daily wearable signals and fatigue surveys in adult clinical/healthy participants. Relevance to actual university students is uncertain and the repository’s dataset identity/partition needs independent confirmation. This justifies a conservative optional readiness signal and explicit ablation, not a health diagnosis.

### 19.2 Related-work comparison (scope comparison, not performance ranking)

| Related work | Main representation / task | Relevance and distinction for CogniSync |
|---|---|---|
| Kabashkin [1] | Student digital twin, competencies, pathways, synthetic simulation | Same broad paradigm, different focus: student-controlled local workspace, quiz forecasts, context and audit; not a first-twin claim |
| OULAD [2] | Public learning analytics data: assessments, VLE, metadata | External comparable score task; not a live personalized context or retention system |
| Corbett & Anderson [3]; Piech et al. [4] | Knowledge tracing from learner interactions | Mastery/item-level sequence modelling; CogniSync is currently aggregate subject-score prediction with feasible-window planning |
| Cepeda et al. [5] | Distributed practice/retention synthesis | Motivates delayed tests but does not validate the app's delay schedule or synthetic score curve |
| Angelopoulos & Bates [6]; Lundberg & Lee [7] | General predictive uncertainty and feature attribution | Established methods that CogniSync applies; no new fundamental conformal/SHAP method claimed |
| Lewis et al. [8]; Williams et al. [10] | Retrieval-grounded generation and NLI resources | Foundation for document tools and semantic checks, not validation of CogniSync's outputs |
| Di Lascio et al. [9] | Wearable + self-report fatigue dataset (possible exact source) | Supports external fatigue context research, not evidence for student readiness prediction |

**Testable research gap:** there is a need to establish, on a temporally valid real-student cohort, whether a sparse personalization approach adding explicit context and forecast closure to prior-score prediction offers incremental predictive value with useful uncertainty and low cold-start failure, while retaining student control and context-aware feasible windows. This is the project’s proposed research question, not a proven absence of existing comparable work. Before submission, expand the literature review with systematic searches in IEEE Xplore, ACM DL, Scopus/Google Scholar or other relevant indexes (student digital twin, learning analytics, academic performance, context-aware student modelling, personalized study recommendations, spaced retrieval). Record queries/date, inclusion/exclusion criteria, deduplication, and exact comparison dimensions; review active and recent relevant literature, including counterexamples.

### 19.3 Preliminary IEEE-style bibliography

Use these verified starting references; confirm final publisher metadata and required conference/journal citation style before submission. Repository-specific results should cite the frozen research artifacts, not the literature as if it produced CogniSync metrics.

[1] I. Kabashkin, “AI-Based Digital Twins of Students: A New Paradigm for Competency-Oriented Learning Transformation,” *Information*, vol. 16, no. 10, art. 846, 2025. https://doi.org/10.3390/info16100846

[2] J. Kuzilek, M. Hlosta, and Z. Zdrahal, “Open University Learning Analytics dataset,” *Scientific Data*, vol. 4, art. 170171, 2017. https://doi.org/10.1038/sdata.2017.171. Data: https://doi.org/10.6084/m9.figshare.5081998.v1

[3] A. T. Corbett and J. R. Anderson, “Knowledge tracing: Modeling the acquisition of procedural knowledge,” *User Modeling and User-Adapted Interaction*, vol. 4, pp. 253–278, DOI: https://doi.org/10.1007/BF01099821 (publisher metadata gives 1994; some copies use 1995).

[4] C. Piech et al., “Deep Knowledge Tracing,” *Advances in Neural Information Processing Systems*, 2015. https://proceedings.neurips.cc/paper/2015/file/bac9162b47c56fc8a4d2a519803d51b3-Paper.pdf

[5] N. J. Cepeda, H. Pashler, E. Vul, J. T. Wixted, and D. Rohrer, “Distributed practice in verbal recall tasks: A review and quantitative synthesis,” *Psychological Bulletin*, vol. 132, no. 3, pp. 354–380, 2006. https://doi.org/10.1037/0033-2909.132.3.354

[6] A. N. Angelopoulos and S. Bates, “Conformal Prediction: A Gentle Introduction,” *Foundations and Trends in Machine Learning*, vol. 16, pp. 494–591, 2023. https://doi.org/10.1561/2200000101

[7] S. M. Lundberg and S.-I. Lee, “A Unified Approach to Interpreting Model Predictions,” *Advances in Neural Information Processing Systems*, vol. 30, 2017. https://proceedings.neurips.cc/paper_files/paper/2017/hash/8a20a8621978632d76c43dfd28b67767-Abstract.html

[8] P. Lewis et al., “Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks,” *Advances in Neural Information Processing Systems*, vol. 33, 2020. https://proceedings.neurips.cc/paper/2020/hash/6b493230205f780e1bc26945df7481e5-Abstract.html

[9] E. Di Lascio, C. Rao, D. Demanse, N. Marshall, M. Sopala, and V. De Luca, “Wearable data and self reported fatigue scores from a remote observational study in Sjogren's disease, SLE and healthy participants,” Zenodo, 2023, v1. https://zenodo.org/records/8018238 (**candidate source**; resolve exact archive/version/licence before citing as repository dataset).

[10] A. Williams, N. Nangia, and S. R. Bowman, “A Broad-Coverage Challenge Corpus for Sentence Understanding through Inference,” *Proceedings of NAACL-HLT*, 2018. https://aclanthology.org/N18-1101/

**Project evidence (pinned commit `622bcc55b3dcd1c2dfe1bb32772bd0f7af5f623a`, 17 Dec 2026):**
- [Repository](https://github.com/mins-code/Personalized-Digital-Twin/tree/622bcc55b3dcd1c2dfe1bb32772bd0f7af5f623a).
- [OULAD core report](https://github.com/mins-code/Personalized-Digital-Twin/blob/622bcc5/score_model/docs/benchmarks/M5_OULAD_report.md) and [VLE report](https://github.com/mins-code/Personalized-Digital-Twin/blob/622bcc5/score_model/docs/benchmarks/M5_OULAD_report_vle.md).
- [Fatigue RF metrics](https://github.com/mins-code/Personalized-Digital-Twin/blob/622bcc5/fatigue_model/docs/random_forest/random_forest_metrics.json).
- [Meaning benchmark](https://github.com/mins-code/Personalized-Digital-Twin/blob/622bcc5/meaning_eval/evaluation_report.md).
- [Evaluation protocol](https://github.com/mins-code/Personalized-Digital-Twin/blob/622bcc5/score_model/docs/benchmarks/evaluation_protocol.md).

---

## 20. Paper/report content pack and figure specifications

### 20.1 Abstract candidate — suitable for system/prototype report

CogniSync is an event-updated student digital twin prototype integrating confirmed study sessions, quiz outcomes, timetable and pending-task workload, commute context, optional wearable data, and document-grounded study tools. It supports per-student, per-subject score forecasting using chronological regression-model selection, nominal uncertainty ranges, feature attributions, forecast closure and score-ranked feasible study windows. A separate model estimates delayed quiz scores; a rule-plus-optional-NLI checker flags potential meaning changes in generated explanations. A related offline assessment-prediction benchmark on the Open University Learning Analytics Dataset reports an XGBoost mean absolute error of 9.886 points on 38,112 test attempts from 6,757 unseen students, a 23.83% reduction from the last-score baseline. A structured rule-only meaning benchmark classified all 56 development claims as expected. These results establish external benchmark performance and limited component validation, not real-student efficacy of CogniSync. Real-cohort calibration, personalized context ablations, delayed-retention and recommendation evaluation remain future work. The system is a research prototype, not a medical or causal learning predictor.

### 20.2 Report-to-PRD mapping

| Paper/report section | Use in this PRD | Evidence / caution |
|---|---|---|
| Abstract & introduction | §§1, 2, 18.1, 19, 20.1 | Include measured external scope and limits |
| Problem statement, objectives and research questions | §§2–4 | RQs and hypotheses are testable, not all answered |
| Literature survey and research gap | §19 | Expand systematic comparison before submitting |
| System design and implementation | §§5–9, 11 | Architecture/ER/sequence diagrams, component sources, API and workflow |
| Mathematical methodology | §§8.6–8.16, Appendix A | Current heuristics vs fitted models; explicitly separate suitability index from retention prediction |
| Data and preprocessing | §§7, 10, 18.2–18.4 | Dataset provenance, horizon, cold starts, split leakage risk |
| Results | §10, source benchmark artifacts | Report OULAD, weak reported fatigue, constructed meaning suite separately; no cross-domain transfer |
| Discussion | §§14–16, 18 | Bias, coverage, measurement limitations, threats to validity and ethical governance |
| Future work | §15 | Engineering fixes, pilot, independent benchmarks, mobile integrations |
| Reproducibility and references | §§18.9, 19.3 | Exact revision, artefacts, source citations |
 
### 20.3 Core conceptual framework and forecast loop

```mermaid
flowchart TD
    A["Student activity + confirmed sessions"] --> S["Event-updated student state"]
    B["Quiz scores + delayed outcomes"] --> S
    C["Timetable + tasks + commute"] --> S
    D["Optional sleep and wearable context"] --> S
    P["Study materials, OCR/RAG, meaning checker"] --> A
    S --> X["Point-in-time feature snapshot"]
    X --> M["Score and delayed-score models"]
    M --> U["Forecast + nominal interval + attribution"]
    C --> F["Feasible study windows"]
    U --> R["Rank feasible candidates / fallback"]
    F --> R
    R --> W["Student chooses and studies"]
    W --> Q["Verified quiz outcome"]
    U --> L["Recorded forecast"]
    Q --> L
    L --> E["Residual error / feedback / registry"]
    E --> S
```

**Figure caption:** Conceptual implemented feedback loop. Forecast closure applies only to recorded, matched forecasts. Proposed corrections to point-in-time availability, independent calibration and evaluation are listed in §15; no causal learning benefit asserted.

### 20.4 Publication-ready figure and table checklist

| ID | Visual / table | Inputs / labels | Evidence type |
|---|---|---|---|
| Fig. 1 | System architecture and data flow | Browser → API → domain modules → SQLite/Chroma/Gemini; optional integrations distinguished | §6, as built |
| Fig. 2 | Digital twin feedback loop | State, snapshot, forecast, student action, observed score, residual calibration | §20.3, as built plus qualified limitations |
| Fig. 3 | ER diagram | All 17 tables, ownership and linkage | §7, as built |
| Fig. 4 | Chronological evaluation diagram | 2013B/2013J train, 2014B val, 2014J test; n attempts/students, no shared students | §10.1, external |
| Fig. 5 | Horizontal point-and-whisker MAE/RMSE comparison | Five models, 95% clustered CIs, last-score baseline, 38,112 attempts / 6,757 students | §10.1, external |
| Fig. 6 | Grouped interval coverage + width by assessment type | Nominal 80% line, achieved coverage and n; separate panels for width | §10.1, external |
| Fig. 7 | Fatigue confusion matrix and baseline comparison | Five ordered classes; accuracy and balanced accuracy; weak evidence and split risk caption | §10.3, historical only until corrected |
| Fig. 8 | Meaning checker confusion matrix | 56 cases, class counts 8/30/18, rules-only engine, no external generalization | §10.5, constructed |
| Fig. 9 | Study-window candidate ranking example | Confirmed schedule/commute blocks, model-ranked vs fallback, dates, interval | Clearly labelled synthetic/illustrative demo, not measured effect |
| Fig. 10 | Prospective pilot ablation and calibration charts | MAE gain with paired CIs; sample buckets, coverage and width | TBD until measured |
| Table 1 | Related-work matrix | Scope, data, comparison and research gap | §19, literature |
| Table 2 | Data and split manifest | Sources, features, eligibility, row/student counts, date cutoffs | §§10, 18.2–18.4 |
| Table 3 | Experiment matrix | Baselines, gates, measured vs TBD | §18.5–18.7 |
| Table 4 | Claims and limitations | Evidence, prohibited overclaims | §§14–16 |

Export charts as SVG/PDF (vector) or readable 300 dpi images for reports, accompanied by source data and generating scripts. Keep axes, units, denominators and confidence intervals clear. Use different visual encodings for measured external, constructed/illustrative and future results. Do not create fabricated real-cohort graphs to fill vacant results sections. Capture frontend screenshots using demo data and label them as illustrative in the report.

### 20.5 Readiness gates and handoff

- **Engineering project report:** usable now after documentation reconciliation; include open limitations and verification scope.
- **System design paper:** suitable to draft from current system, literature, external benchmark and constructed component evaluation; acceptance depends on venue and defensible novelty.
- **Empirical claim that the personalized twin improves predictions/recommendations:** requires FIX-01–07, prospective collection and completed E03–E07 with real data and appropriate comparisons.
- **Claims of improved learning/retention caused by intervention:** require an appropriately approved controlled prospective study beyond current prediction evaluation.
- **Release:** record source pin, exact dependency versions, reproducible tests and evaluation, consent and privacy verification, dataset licences and link final evidence. No new code fixes, model training or live tests were performed while producing this PRD revision.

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
2. **Nominal 80% residual-based interval (`_conformal_prediction_interval`; current implementation, not guaranteed):**
   Given $m$ chronological out-of-sample absolute residuals $\{|r_t|\}_{t=1}^m$ of the selected model and nominal coverage $\alpha_{\text{cov}} = 0.80$:
   $$q = \min\!\left(1.0,\; \frac{\lceil (m + 1)\cdot 0.80 \rceil}{m}\right), \quad w = \text{Quantile}_{q,\text{ method="higher"}}(|r_1|, \dots, |r_m|)$$
   $$\text{PI}_{80} = \left[\max(0,\, \hat{y} - w),\; \min(100,\, \hat{y} + w)\right]$$
3. **Workload score (`calculate_workload_metrics`):**
   Let $H_{\text{class}}$ be the union duration (hours) of active confirmed classes, $E_7$ exams/assessments and $D_7$ deadlines/projects in $[d,d+6]$. Let $P$ denote task points. With known estimated hours $h$, $P=\min(25,3h)$; if all open-task estimates are missing and count is $k$, $P=\min(15,3k)$; if no pending tasks, $P=0$.
   $$\text{workload\_score} = \min\!\left(100,\; 8 H_{\text{class}} + 20 E_7 + 12 D_7 + P\right)$$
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
