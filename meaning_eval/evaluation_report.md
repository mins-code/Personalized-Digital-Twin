# Meaning-Preservation Checker Evaluation Report

> **Advisory Notice (PRD FR-MEAN-05):** Advisory check only — automated meaning-preservation checks help surface potential numeric/unit changes, negation flips, dropped conditions, or technical-term drift, but do not guarantee perfect factual verification. Always verify against the source textbook.

- **Evaluated at (UTC):** `2026-12-16T10:25:14Z`
- **Dataset:** `meaning_eval/labelled_claims.json` (56 labelled textbook claims across 7 PRD §6.14 categories)
- **Primary engine evaluated:** `tfidf_rules_fallback`
- **Local pretrained NLI available:** `False` (transformers/torch unavailable: No module named 'torch')

## 1. Headline Metrics

| Metric | Score |
| --- | ---: |
| Overall 3-class Accuracy | 100.0% (56/56) |
| Macro Precision | 100.0% |
| Macro Recall | 100.0% |
| Macro F1 | 100.0% |
| **False-Alarm Rate** (supported claims wrongly flagged) | **0.0%** (0/8) |
| Binary Issue-Detection Precision | 100.0% |
| Binary Issue-Detection Recall | 100.0% |
| Binary Issue-Detection F1 | 100.0% |

## 2. Per-Class Precision, Recall, and F1

| Class | Precision | Recall | F1 | Support |
| --- | ---: | ---: | ---: | ---: |
| `supported` | 100.0% | 100.0% | 100.0% | 8 |
| `contradicted` | 100.0% | 100.0% | 100.0% | 30 |
| `insufficiently_supported` | 100.0% | 100.0% | 100.0% | 18 |

## 3. 3x3 Confusion Matrix (Actual rows × Predicted columns)

| Actual \\ Predicted | `supported` | `contradicted` | `insufficiently_supported` |
| --- | ---: | ---: | ---: |
| `supported` | 8 | 0 | 0 |
| `contradicted` | 0 | 30 | 0 |
| `insufficiently_supported` | 0 | 0 | 18 |

## 4. Per-Category Breakdown (All 7 PRD §6.14 Categories)

| Category | Total | Exact Label Accuracy | Detection / Acceptance Rate | Expected Rule-Flag Recall |
| --- | ---: | ---: | ---: | ---: |
| `supported` | 8 | 100.0% (8/8) | 100.0% | n/a |
| `contradicted` | 8 | 100.0% (8/8) | 100.0% | 100.0% |
| `insufficiently_supported` | 8 | 100.0% (8/8) | 100.0% | 100.0% |
| `number_unit_change` | 8 | 100.0% (8/8) | 100.0% | 100.0% |
| `negation_change` | 8 | 100.0% (8/8) | 100.0% | 100.0% |
| `condition_change` | 8 | 100.0% (8/8) | 100.0% | 100.0% |
| `technical_term_change` | 8 | 100.0% (8/8) | 100.0% | 100.0% |

## 5. Rule-Only vs Combined NLI + Rules Comparison

Local pretrained NLI weights (`cross-encoder/nli-deberta-v3-small`) and `transformers`/`torch` were not available in the offline evaluation environment (`transformers/torch unavailable: No module named 'torch'`). Only the deterministic TF-IDF + targeted rule engine (`tfidf_rules_fallback`) was executed. Installing `transformers` + `torch` and caching a DeBERTa-v3 MNLI checkpoint enables automatic combined `nli+rules` evaluation via the exact same CLI.

## 6. Error Analysis & Honest Limitations

All 56 benchmark claims were classified with exact expected labels in this run.

### Limitations
- This 56-claim benchmark is a structured evaluation suite covering all 7 PRD §6.14 failure modes, not a substitute for an external human-annotated pilot study across real student textbooks.
- Without a local NLI transformer loaded, subtle semantic paraphrases with low lexical overlap or implicit world-knowledge contradictions that do not trigger numeric, negation, antonym, condition, or technical-term rules may still be misclassified.
- Checker verdicts are strictly advisory (PRD FR-MEAN-05) and must never be presented as guaranteed factual proof.
