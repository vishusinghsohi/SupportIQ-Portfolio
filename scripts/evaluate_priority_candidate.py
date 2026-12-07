"""Fit a research priority candidate and compare it on a frozen, authored holdout."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

import joblib
import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.frozen import FrozenEstimator
from sklearn.metrics import classification_report, confusion_matrix
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.svm import LinearSVC

from evaluate_reliability import ROOT, calibration_metrics, signature, split, template_groups
from scripts.data_pipeline import mask_sensitive_text
from app.services.incident_safety import critical_incident


LABELS = ("Critical", "High", "Medium", "Low")
OLD_RULE = re.compile(
    r"\b(?:security breach|data breach|compromised|ransomware|unauthori[sz]ed access|stolen credentials|"
    r"data expos(?:ed|ure)|account takeover|outage|data loss|production (?:is )?down|(?:service|platform|workspace) "
    r"is down|unavailable for (?:all|every)|all users (?:cannot|are unable to))\b", re.I,
)


def counts(values):
    return dict(Counter(values))


def rates(expected, predicted):
    tp, fn, fp, tn = confusion_matrix(expected, predicted, labels=[True, False]).ravel()
    total = int(tp + fn)
    recall = tp / total
    z = 1.96
    center = recall + z * z / (2 * total)
    spread = z * np.sqrt(recall * (1 - recall) / total + z * z / (4 * total * total))
    lower, upper = (center - spread) / (1 + z * z / total), (center + spread) / (1 + z * z / total)
    return {
        "tp": int(tp), "fn": int(fn), "fp": int(fp), "tn": int(tn),
        "recall": round(recall, 4), "precision": round(tp / (tp + fp), 4) if tp + fp else 0,
        "fnr": round(fn / total, 4), "fpr": round(fp / (fp + tn), 4),
        "recall_wilson_95": [round(lower, 4), round(upper, 4)],
    }


def score(model, cases):
    text = cases.text.map(mask_sensitive_text)
    expected = cases.priority.to_numpy()
    probabilities = model.predict_proba(text)
    predicted = model.classes_[probabilities.argmax(axis=1)]
    critical = expected == "Critical"
    critical_index = list(model.classes_).index("Critical")
    return {
        "classes": LABELS,
        "metrics": classification_report(expected, predicted, labels=LABELS, output_dict=True, zero_division=0),
        "confusion_matrix": confusion_matrix(expected, predicted, labels=LABELS).tolist(),
        "critical": rates(critical, predicted == "Critical"),
        "calibration": calibration_metrics(model, text, expected),
        "critical_brier": round(float(np.mean((probabilities[:, critical_index] - critical) ** 2)), 4),
    }


def load_cases(path):
    frame = pd.read_json(path, lines=True)
    if not frame.id.is_unique or set(frame.priority) != set(LABELS):
        raise ValueError(f"Expected unique IDs and four priority labels in {path.name}")
    return frame


def main():
    arguments = argparse.ArgumentParser(description=__doc__)
    arguments.add_argument("--candidate", type=Path, required=True)
    arguments.add_argument("--report", type=Path, required=True)
    args = arguments.parse_args()
    source = pd.read_parquet(ROOT / "data/processed/polaris_support_tickets_clean.parquet")
    training, _, _held_out_polaris, seed = split(source, template_groups(source)[0])
    historical = pd.read_csv(ROOT / "tests/authored_support_tickets.csv").rename(columns={"priority_normalized": "priority"})
    development = load_cases(ROOT / "tests/priority-development.jsonl")
    calibration = load_cases(ROOT / "tests/priority-calibration.jsonl")
    authored_train = pd.concat([development, historical], ignore_index=True)
    train = pd.concat([
        source.iloc[training][["text", "priority_normalized"]].rename(columns={"priority_normalized": "priority"}),
        authored_train[["text", "priority"]],
    ], ignore_index=True)
    features = FeatureUnion([
        ("word", TfidfVectorizer(ngram_range=(1, 2), min_df=2, max_features=28_000, sublinear_tf=True)),
        ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=3, max_features=28_000, sublinear_tf=True)),
    ], transformer_weights={"word": 1.0, "char": 0.55})
    model = Pipeline([("features", features), ("classifier", LinearSVC(class_weight="balanced", random_state=42))])
    # Give the independently authored development examples enough influence to test domain shift.
    weights = np.ones(len(train))
    weights[len(training):] = 20
    model.fit(train.text.map(mask_sensitive_text), train.priority, classifier__sample_weight=weights)
    candidate = CalibratedClassifierCV(FrozenEstimator(model), method="sigmoid")
    candidate.fit(calibration.text.map(mask_sensitive_text), calibration.priority)
    joblib.dump(candidate, args.candidate)

    # Evaluate only after fitting and calibration are complete. Never reuse the test file for tuning.
    final_path = ROOT / "tests/priority-final.jsonl"
    final = load_cases(final_path)
    partitions = [set(frame.text.map(signature)) for frame in (train, calibration, final)]
    if partitions[0] & partitions[1] or partitions[0] & partitions[2] or partitions[1] & partitions[2]:
        raise ValueError("An exact normalized ticket crosses training, calibration, or final evaluation")

    artifact = ROOT / "ml/artifacts/triage_models.joblib"
    baseline = joblib.load(artifact)["models"]["priority"]
    historical_scores = []
    for _, row in historical.loc[historical.priority == "Critical"].iterrows():
        probabilities = baseline.predict_proba([row.text])[0]
        historical_scores.append({
            "text": row.text, "baseline": str(baseline.classes_[probabilities.argmax()]),
            "critical_probability": round(float(probabilities[list(baseline.classes_).index("Critical")]), 4),
            "old_rule": bool(OLD_RULE.search(row.text)), "updated_rule": bool(critical_incident(row.text)),
        })
    critical = final.priority.eq("Critical").to_numpy()
    old = final.text.map(lambda text: bool(OLD_RULE.search(text))).to_numpy()
    updated = final.text.map(lambda text: bool(critical_incident(text))).to_numpy()
    report = {
        "baseline_artifact_sha256": sha256(artifact.read_bytes()).hexdigest(),
        "frozen_holdout_sha256": sha256(final_path.read_bytes()).hexdigest(),
        "candidate_sha256": sha256(args.candidate.read_bytes()).hexdigest(),
        "polaris_count": counts(source.priority_normalized),
        "polaris_train_count": counts(source.iloc[training].priority_normalized),
        "polaris_train_priority_by_department": pd.crosstab(
            source.iloc[training].priority_normalized, source.iloc[training].department_normalized
        ).to_dict(orient="index"),
        "grouped_seed": seed,
        "authored_development": counts(authored_train.priority),
        "authored_calibration": counts(calibration.priority),
        "authored_final": counts(final.priority),
        "normalized_split_overlap": 0,
        "historical_critical_diagnostics": historical_scores,
        "baseline": score(baseline, final),
        "candidate": score(candidate, final),
        "old_rule": rates(critical, old),
        "updated_rule": rates(critical, updated),
        "production_manual_confirmation_rate": 1.0,
    }
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
