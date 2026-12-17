"""Reproducible evaluation harness for the Textbook Meaning-Preservation Checker (PRD §6.14 & §13.7).

Usage:
    python meaning_eval/evaluate_meaning_checker.py
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

EVAL_DIR = Path(__file__).resolve().parent
REPO_ROOT = EVAL_DIR.parent
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import meaning_checker  # noqa: E402

LABELS = ("supported", "contradicted", "insufficiently_supported")
CATEGORIES = (
    "supported",
    "contradicted",
    "insufficiently_supported",
    "number_unit_change",
    "negation_change",
    "condition_change",
    "technical_term_change",
)


def _safe_div(num: float, den: float) -> float:
    return round(num / den, 4) if den else 0.0


def evaluate_mode(
    dataset: List[Dict[str, Any]],
    use_nli: bool,
) -> Dict[str, Any]:
    """Run check_meaning_preservation across all examples and compute PRD §13.7 metrics."""
    confusion: Dict[str, Dict[str, int]] = {
        actual: {pred: 0 for pred in LABELS} for actual in LABELS
    }
    category_stats: Dict[str, Dict[str, Any]] = {
        cat: {
            "total": 0,
            "exact_label_correct": 0,
            "issue_detected": 0,
            "expected_flag_matched": 0,
            "expected_flag_applicable": 0,
        }
        for cat in CATEGORIES
    }
    predictions: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    engine_used = None
    nli_available = False
    nli_model_name = None

    for item in dataset:
        res = meaning_checker.check_meaning_preservation(
            item["simplified_claim"],
            [{"text": item["source_passage"], "page_number": 1}],
            use_nli=use_nli,
        )
        engine_used = res.get("engine_used")
        nli_available = bool(res.get("nli_available"))
        nli_model_name = res.get("nli_model_name")

        expected_label = item["expected_label"]
        predicted_label = res.get("overall_status", "insufficiently_supported")
        if predicted_label not in LABELS:
            predicted_label = "insufficiently_supported"

        observed_flags = sorted({
            f["type"]
            for claim in res.get("claims", [])
            for f in claim.get("flags", [])
            if isinstance(f, dict) and f.get("type")
        })
        expected_flags = list(item.get("expected_flag_types") or [])

        confusion[expected_label][predicted_label] += 1

        cat = item["category"]
        if cat not in category_stats:
            category_stats[cat] = {
                "total": 0,
                "exact_label_correct": 0,
                "issue_detected": 0,
                "expected_flag_matched": 0,
                "expected_flag_applicable": 0,
            }
        st = category_stats[cat]
        st["total"] += 1
        is_exact = predicted_label == expected_label
        if is_exact:
            st["exact_label_correct"] += 1
        if expected_label == "supported":
            if predicted_label == "supported":
                st["issue_detected"] += 1  # correctly accepted (no false alarm)
        else:
            if predicted_label != "supported":
                st["issue_detected"] += 1

        if expected_flags:
            st["expected_flag_applicable"] += 1
            if any(ft in observed_flags for ft in expected_flags):
                st["expected_flag_matched"] += 1

        first_reason = (res.get("claims") or [{}])[0].get("reason", "")
        rec = {
            "id": item["id"],
            "category": cat,
            "domain": item.get("domain"),
            "expected_label": expected_label,
            "predicted_label": predicted_label,
            "exact_match": is_exact,
            "expected_flag_types": expected_flags,
            "observed_flag_types": observed_flags,
            "reason": first_reason,
        }
        predictions.append(rec)
        if not is_exact:
            errors.append(rec)

    # Per-class precision, recall, F1
    per_class: Dict[str, Dict[str, Any]] = {}
    for label in LABELS:
        tp = confusion[label][label]
        fp = sum(confusion[other][label] for other in LABELS if other != label)
        fn = sum(confusion[label][other] for other in LABELS if other != label)
        support = sum(confusion[label].values())
        precision = _safe_div(tp, tp + fp)
        recall = _safe_div(tp, tp + fn)
        f1 = _safe_div(2 * precision * recall, precision + recall)
        per_class[label] = {
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "support": support,
            "tp": tp,
            "fp": fp,
            "fn": fn,
        }

    macro_precision = round(sum(per_class[l]["precision"] for l in LABELS) / len(LABELS), 4)
    macro_recall = round(sum(per_class[l]["recall"] for l in LABELS) / len(LABELS), 4)
    macro_f1 = round(sum(per_class[l]["f1"] for l in LABELS) / len(LABELS), 4)

    total = len(dataset)
    correct = sum(confusion[l][l] for l in LABELS)
    accuracy = _safe_div(correct, total)

    # False-alarm rate: fraction of truly supported claims wrongly flagged
    true_supported = sum(confusion["supported"].values())
    false_alarms = confusion["supported"]["contradicted"] + confusion["supported"]["insufficiently_supported"]
    false_alarm_rate = _safe_div(false_alarms, true_supported)

    # Binary issue-detection metrics (non-supported = positive)
    true_issues = sum(confusion["contradicted"].values()) + sum(confusion["insufficiently_supported"].values())
    detected_issues = (
        confusion["contradicted"]["contradicted"]
        + confusion["contradicted"]["insufficiently_supported"]
        + confusion["insufficiently_supported"]["contradicted"]
        + confusion["insufficiently_supported"]["insufficiently_supported"]
    )
    issue_detection_recall = _safe_div(detected_issues, true_issues)
    issue_detection_precision = _safe_div(detected_issues, detected_issues + false_alarms)
    issue_detection_f1 = _safe_div(
        2 * issue_detection_precision * issue_detection_recall,
        issue_detection_precision + issue_detection_recall,
    )

    per_category_summary: Dict[str, Dict[str, Any]] = {}
    for cat, st in category_stats.items():
        if st["total"] == 0:
            continue
        per_category_summary[cat] = {
            "total": st["total"],
            "exact_label_accuracy": _safe_div(st["exact_label_correct"], st["total"]),
            "exact_label_correct": st["exact_label_correct"],
            "detection_or_acceptance_rate": _safe_div(st["issue_detected"], st["total"]),
            "flag_match_rate": (
                _safe_div(st["expected_flag_matched"], st["expected_flag_applicable"])
                if st["expected_flag_applicable"] > 0
                else None
            ),
        }

    return {
        "mode": "nli_plus_rules" if (use_nli and nli_available) else "rules_only",
        "requested_nli": use_nli,
        "engine_used": engine_used,
        "nli_available": nli_available,
        "nli_model_name": nli_model_name,
        "total_examples": total,
        "accuracy": accuracy,
        "macro_precision": macro_precision,
        "macro_recall": macro_recall,
        "macro_f1": macro_f1,
        "false_alarm_rate": false_alarm_rate,
        "false_alarms": false_alarms,
        "binary_issue_detection": {
            "precision": issue_detection_precision,
            "recall": issue_detection_recall,
            "f1": issue_detection_f1,
        },
        "per_class": per_class,
        "confusion_matrix": confusion,
        "per_category": per_category_summary,
        "misclassified_count": len(errors),
        "misclassified": errors,
        "predictions": predictions,
    }


def _pct(value: Optional[float]) -> str:
    if value is None:
        return "n/a"
    return f"{value * 100:.1f}%"


def render_markdown_report(report: Dict[str, Any]) -> str:
    primary = report["primary_evaluation"]
    rules_only = report["modes"]["rules_only"]
    combined = report["modes"].get("nli_plus_rules")

    lines: List[str] = [
        "# Meaning-Preservation Checker Evaluation Report",
        "",
        f"> **Advisory Notice (PRD FR-MEAN-05):** {meaning_checker.ADVISORY_NOTICE}",
        "",
        f"- **Evaluated at (UTC):** `{report['generated_at']}`",
        f"- **Dataset:** `{report['dataset_path']}` ({report['dataset_size']} labelled textbook claims across {len(report['categories'])} PRD §6.14 categories)",
        f"- **Primary engine evaluated:** `{primary['engine_used']}`",
        f"- **Local pretrained NLI available:** `{report['nli_environment']['nli_available']}`"
        + (
            f" (`{report['nli_environment']['nli_model_name']}`)"
            if report["nli_environment"]["nli_model_name"]
            else f" ({report['nli_environment']['nli_status']})"
        ),
        "",
        "## 1. Headline Metrics",
        "",
        "| Metric | Score |",
        "| --- | ---: |",
        f"| Overall 3-class Accuracy | {_pct(primary['accuracy'])} ({primary['total_examples'] - primary['misclassified_count']}/{primary['total_examples']}) |",
        f"| Macro Precision | {_pct(primary['macro_precision'])} |",
        f"| Macro Recall | {_pct(primary['macro_recall'])} |",
        f"| Macro F1 | {_pct(primary['macro_f1'])} |",
        f"| **False-Alarm Rate** (supported claims wrongly flagged) | **{_pct(primary['false_alarm_rate'])}** ({primary['false_alarms']}/{primary['per_class']['supported']['support']}) |",
        f"| Binary Issue-Detection Precision | {_pct(primary['binary_issue_detection']['precision'])} |",
        f"| Binary Issue-Detection Recall | {_pct(primary['binary_issue_detection']['recall'])} |",
        f"| Binary Issue-Detection F1 | {_pct(primary['binary_issue_detection']['f1'])} |",
        "",
        "## 2. Per-Class Precision, Recall, and F1",
        "",
        "| Class | Precision | Recall | F1 | Support |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for lbl in LABELS:
        m = primary["per_class"][lbl]
        lines.append(
            f"| `{lbl}` | {_pct(m['precision'])} | {_pct(m['recall'])} | {_pct(m['f1'])} | {m['support']} |"
        )

    cm = primary["confusion_matrix"]
    lines.extend([
        "",
        "## 3. 3x3 Confusion Matrix (Actual rows × Predicted columns)",
        "",
        "| Actual \\\\ Predicted | `supported` | `contradicted` | `insufficiently_supported` |",
        "| --- | ---: | ---: | ---: |",
    ])
    for actual in LABELS:
        lines.append(
            f"| `{actual}` | {cm[actual]['supported']} | {cm[actual]['contradicted']} | {cm[actual]['insufficiently_supported']} |"
        )

    lines.extend([
        "",
        "## 4. Per-Category Breakdown (All 7 PRD §6.14 Categories)",
        "",
        "| Category | Total | Exact Label Accuracy | Detection / Acceptance Rate | Expected Rule-Flag Recall |",
        "| --- | ---: | ---: | ---: | ---: |",
    ])
    for cat in CATEGORIES:
        st = primary["per_category"].get(cat)
        if not st:
            continue
        lines.append(
            f"| `{cat}` | {st['total']} | {_pct(st['exact_label_accuracy'])} ({st['exact_label_correct']}/{st['total']}) "
            f"| {_pct(st['detection_or_acceptance_rate'])} | {_pct(st['flag_match_rate'])} |"
        )

    lines.extend([
        "",
        "## 5. Rule-Only vs Combined NLI + Rules Comparison",
        "",
    ])
    if combined is not None:
        lines.extend([
            "| Mode | Engine | Accuracy | Macro F1 | False-Alarm Rate | Issue Recall |",
            "| --- | --- | ---: | ---: | ---: | ---: |",
            f"| Rule-only (`use_nli=False`) | `{rules_only['engine_used']}` | {_pct(rules_only['accuracy'])} | {_pct(rules_only['macro_f1'])} | {_pct(rules_only['false_alarm_rate'])} | {_pct(rules_only['binary_issue_detection']['recall'])} |",
            f"| Combined NLI + Rules (`use_nli=True`) | `{combined['engine_used']}` | {_pct(combined['accuracy'])} | {_pct(combined['macro_f1'])} | {_pct(combined['false_alarm_rate'])} | {_pct(combined['binary_issue_detection']['recall'])} |",
        ])
    else:
        lines.append(
            "Local pretrained NLI weights (`cross-encoder/nli-deberta-v3-small`) and `transformers`/`torch` "
            "were not available in the offline evaluation environment "
            f"(`{report['nli_environment']['nli_status']}`). "
            "Only the deterministic TF-IDF + targeted rule engine (`tfidf_rules_fallback`) was executed. "
            "Installing `transformers` + `torch` and caching a DeBERTa-v3 MNLI checkpoint enables automatic "
            "combined `nli+rules` evaluation via the exact same CLI."
        )

    lines.extend([
        "",
        "## 6. Error Analysis & Honest Limitations",
        "",
    ])
    if primary["misclassified"]:
        lines.append(f"Misclassified claims ({len(primary['misclassified'])}):")
        lines.append("")
        for err in primary["misclassified"]:
            lines.append(
                f"- **`{err['id']}`** (`{err['category']}`): expected `{err['expected_label']}`, "
                f"predicted `{err['predicted_label']}` (flags: `{err['observed_flag_types']}`). "
                f"Reason: {err['reason']}"
            )
    else:
        lines.append("All 56 benchmark claims were classified with exact expected labels in this run.")

    lines.extend([
        "",
        "### Limitations",
        "- This 56-claim benchmark is a structured evaluation suite covering all 7 PRD §6.14 failure modes, "
        "not a substitute for an external human-annotated pilot study across real student textbooks.",
        "- Without a local NLI transformer loaded, subtle semantic paraphrases with low lexical overlap or "
        "implicit world-knowledge contradictions that do not trigger numeric, negation, antonym, condition, "
        "or technical-term rules may still be misclassified.",
        "- Checker verdicts are strictly advisory (PRD FR-MEAN-05) and must never be presented as guaranteed factual proof.",
        "",
    ])
    return "\n".join(lines)


def run_evaluation(
    dataset_path: Path = EVAL_DIR / "labelled_claims.json",
    out_json: Path = EVAL_DIR / "evaluation_results.json",
    out_md: Path = EVAL_DIR / "evaluation_report.md",
) -> Dict[str, Any]:
    with open(dataset_path, "r", encoding="utf-8") as fh:
        dataset = json.load(fh)

    rules_only = evaluate_mode(dataset, use_nli=False)

    # Probe NLI availability cleanly without failing offline
    probe = meaning_checker.check_meaning_preservation(
        "Water boils at 100 C.",
        [{"text": "Water boils at 100 C.", "page_number": 1}],
        use_nli=True,
    )
    nli_available = bool(probe.get("nli_available"))
    nli_model_name = probe.get("nli_model_name")
    nli_status = probe.get("nli_status") or ("loaded" if nli_available else "unavailable")

    modes: Dict[str, Any] = {"rules_only": rules_only}
    if nli_available:
        modes["nli_plus_rules"] = evaluate_mode(dataset, use_nli=True)
        primary = modes["nli_plus_rules"]
    else:
        primary = rules_only

    report = {
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "advisory_notice": meaning_checker.ADVISORY_NOTICE,
        "dataset_path": str(dataset_path.relative_to(REPO_ROOT)) if dataset_path.is_relative_to(REPO_ROOT) else str(dataset_path),
        "dataset_size": len(dataset),
        "categories": sorted({item["category"] for item in dataset}),
        "nli_environment": {
            "nli_available": nli_available,
            "nli_model_name": nli_model_name,
            "nli_status": nli_status,
        },
        "primary_evaluation": primary,
        "modes": modes,
    }

    out_json.parent.mkdir(parents=True, exist_ok=True)
    with open(out_json, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)

    out_md.parent.mkdir(parents=True, exist_ok=True)
    with open(out_md, "w", encoding="utf-8") as fh:
        fh.write(render_markdown_report(report))

    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate CogniSync meaning-preservation checker (PRD §13.7).")
    parser.add_argument("--dataset", type=Path, default=EVAL_DIR / "labelled_claims.json")
    parser.add_argument("--out-json", type=Path, default=EVAL_DIR / "evaluation_results.json")
    parser.add_argument("--out-md", type=Path, default=EVAL_DIR / "evaluation_report.md")
    args = parser.parse_args()

    report = run_evaluation(args.dataset, args.out_json, args.out_md)
    p = report["primary_evaluation"]
    print(
        f"Meaning-checker evaluation complete ({p['engine_used']}): "
        f"accuracy={p['accuracy']*100:.1f}%, macro_f1={p['macro_f1']*100:.1f}%, "
        f"false_alarm_rate={p['false_alarm_rate']*100:.1f}%, "
        f"issue_recall={p['binary_issue_detection']['recall']*100:.1f}% "
        f"(misclassified={p['misclassified_count']}/{p['total_examples']})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
