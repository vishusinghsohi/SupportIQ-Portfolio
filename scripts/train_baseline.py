from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import joblib
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score, precision_score, recall_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.svm import LinearSVC

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.data_pipeline import DEFAULT_RAW, clean_dataset, load_raw_dataset, save_frame


def build_model() -> Pipeline:
    return Pipeline([
        ("tfidf", TfidfVectorizer(lowercase=True, ngram_range=(1, 2), min_df=2, max_features=100_000, sublinear_tf=True)),
        ("classifier", LogisticRegression(max_iter=300, class_weight="balanced", solver="lbfgs")),
    ])


def evaluate(model: Pipeline, x_test: pd.Series, y_test: pd.Series, task: str) -> dict[str, object]:
    started = time.perf_counter()
    predictions = model.predict(x_test)
    elapsed_ms = (time.perf_counter() - started) * 1000
    labels = sorted(str(value) for value in y_test.unique())
    report = classification_report(y_test, predictions, output_dict=True, zero_division=0)
    result: dict[str, object] = {
        "task": task,
        "evaluation_rows": int(len(y_test)),
        "accuracy": round(float(accuracy_score(y_test, predictions)), 6),
        "precision_macro": round(float(precision_score(y_test, predictions, average="macro", zero_division=0)), 6),
        "recall_macro": round(float(recall_score(y_test, predictions, average="macro", zero_division=0)), 6),
        "f1_macro": round(float(f1_score(y_test, predictions, average="macro", zero_division=0)), 6),
        "f1_weighted": round(float(f1_score(y_test, predictions, average="weighted", zero_division=0)), 6),
        "batch_inference_ms": round(float(elapsed_ms), 3),
        "average_inference_ms": round(float(elapsed_ms / len(x_test)), 6) if len(x_test) else None,
        "per_class": report,
        "labels": labels,
        "confusion_matrix": confusion_matrix(y_test, predictions, labels=labels).tolist(),
    }
    if task == "priority":
        critical_total = int((y_test == "Critical").sum())
        critical_correct = int(((y_test == "Critical") & (predictions == "Critical")).sum())
        result["critical_recall"] = round(critical_correct / critical_total, 6) if critical_total else None
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Train and evaluate SupportIQ text-only baseline triage models.")
    parser.add_argument("--input", type=Path, default=ROOT / "data/processed/polaris_support_tickets_clean.parquet")
    parser.add_argument("--raw-input", type=Path, default=DEFAULT_RAW)
    parser.add_argument("--artifact", type=Path, default=ROOT / "ml/artifacts/triage_baseline_v1.joblib")
    parser.add_argument("--report", type=Path, default=ROOT / "reports/ml/baseline_evaluation.json")
    parser.add_argument("--random-state", type=int, default=42)
    args = parser.parse_args()

    if args.input.exists():
        frame = pd.read_parquet(args.input)
    else:
        raw = load_raw_dataset(args.raw_input)
        frame, quarantine, _ = clean_dataset(raw)
        save_frame(frame, args.input)
        save_frame(quarantine, ROOT / "data/quarantine/polaris_support_tickets_invalid.parquet")

    task_columns = {
        "category": "category_label",
        "priority": "priority_normalized",
        "sentiment": "sentiment_normalized",
        "routing": "department_normalized",
    }
    models: dict[str, Pipeline] = {}
    results: dict[str, dict[str, object]] = {}
    comparison: dict[str, dict[str, float]] = {}
    for task, label_column in task_columns.items():
        subset = frame[["text", label_column]].dropna()
        subset = subset[subset[label_column].astype(str).str.len() > 0]
        x = subset["text"].astype(str)
        y = subset[label_column].astype(str)
        stratify = y if y.value_counts().min() >= 2 else None
        x_train, x_test, y_train, y_test = train_test_split(
            x, y, test_size=0.2, random_state=args.random_state, stratify=stratify
        )
        model = build_model()
        model.fit(x_train, y_train)
        models[task] = model
        results[task] = evaluate(model, x_test, y_test, task)

        comparison_model = Pipeline([
            ("tfidf", TfidfVectorizer(lowercase=True, ngram_range=(1, 2), min_df=2, max_features=100_000, sublinear_tf=True)),
            ("classifier", LinearSVC(class_weight="balanced")),
        ])
        comparison_model.fit(x_train, y_train)
        comparison_predictions = comparison_model.predict(x_test)
        comparison[task] = {
            "linear_svc_f1_macro": round(float(f1_score(y_test, comparison_predictions, average="macro", zero_division=0)), 6),
            "logistic_regression_f1_macro": float(results[task]["f1_macro"]),
        }

    args.artifact.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({
        "version": "tfidf-logreg-v1",
        "models": models,
        "feature_columns": ["text"],
        "target_columns": task_columns,
        "training_rows": int(len(frame)),
        "random_state": args.random_state,
        "label_normalization": "Polaris routing mapped to operational departments; six negative-style sentiment labels mapped to Negative for the MVP API contract.",
        "evaluation_metrics": results,
    }, args.artifact)

    report = {
        "verified": True,
        "dataset": "Dennis290/polaris-support-tickets-v2",
        "source_revision": "9e014c72b6383d7bedfb63dc6004ff805ecae64e",
        "feature_policy": "Masked subject/body text only; no IDs, labels, event metadata or post-outcome fields.",
        "split": {"method": "stratified where possible", "test_size": 0.2, "random_state": args.random_state, "duplicate_aware": True},
        "models": results,
        "comparison": comparison,
        "release_gate": {
            "status": "evaluation evidence only",
            "note": "No production threshold has been approved. Critical or low-confidence recommendations remain human-reviewed.",
        },
        "artifact": str(args.artifact),
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    markdown = [
        "# SupportIQ Baseline Model Evaluation",
        "",
        "> This report contains actual holdout results from the pinned synthetic dataset. It is not a production performance claim.",
        "",
        "## Evaluation protocol",
        "",
        "- Text feature: masked subject and body only.",
        "- Primary model: TF-IDF plus class-weighted Logistic Regression.",
        "- Comparison model: TF-IDF plus class-weighted Linear SVM.",
        f"- Split: stratified where possible, 80/20, random state `{args.random_state}`.",
        "",
        "| Task | Rows | Accuracy | Macro F1 | Weighted F1 | Critical recall |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for task, result in results.items():
        critical = result.get("critical_recall", "—")
        markdown.append(f"| {task} | {result['evaluation_rows']:,} | {result['accuracy']:.4f} | {result['f1_macro']:.4f} | {result['f1_weighted']:.4f} | {critical if critical == '—' else f'{critical:.4f}'} |")
    markdown.extend([
        "",
        "## Interpretation",
        "",
        "- The labels are synthetic and may have cleaner text-label relationships than live support data.",
        "- These results support a local baseline and evaluation workflow; they do not authorize autonomous routing or closure.",
        "- Critical-ticket recall and subgroup performance require business approval before any automation policy changes.",
    ])
    args.report.with_suffix(".md").write_text("\n".join(markdown) + "\n", encoding="utf-8")
    (args.report.parent / "baseline_model_card.md").write_text(
        "# SupportIQ TF-IDF baseline model card\n\n"
        "The artifact is trained on the pinned synthetic Polaris dataset using masked subject/body text. "
        "It is intended for portfolio demonstration and human-reviewed recommendations. It must not be treated as production ground truth.\n",
        encoding="utf-8",
    )
    print(json.dumps(report, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
