"""Evaluate the packaged model on fictional authored cases, without retraining."""

from argparse import ArgumentParser
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path

import joblib
from sklearn.metrics import accuracy_score, f1_score

from app.core.config import settings
from app.services.triage import triage_engine


def scores(expected, predicted):
    return {
        "accuracy": round(accuracy_score(expected, predicted), 4),
        "macro_f1": round(f1_score(expected, predicted, average="macro", zero_division=0), 4),
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path)
    args = parser.parse_args()
    with args.cases.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))

    artifact = Path(settings.model_artifact_path)
    payload = joblib.load(artifact)
    if payload["calibration"] != "grouped-sigmoid" or triage_engine.version != payload["version"]:
        raise RuntimeError("The expected calibrated release artifact did not load")

    titles = [row["text"] for row in rows]
    raw = {task: model.predict(titles).tolist() for task, model in payload["models"].items()}
    recommendations = [triage_engine.predict("", title) for title in titles]
    labels = {
        "category": ("category_label", "category"),
        "priority": ("priority_normalized", "priority"),
        "sentiment": ("sentiment_normalized", "sentiment"),
        "routing": ("department_normalized", "department"),
    }
    report = {"cases": len(rows), "artifact_sha256": sha256(artifact.read_bytes()).hexdigest(),
              "version": payload["version"], "calibration": payload["calibration"], "tasks": {}}
    for task, (column, attribute) in labels.items():
        expected = [row[column].casefold() for row in rows]
        raw_labels = [label.casefold() for label in raw[task]]
        deployed = [getattr(item, attribute).casefold() for item in recommendations]
        report["tasks"][task] = {"model": scores(expected, raw_labels), "advice": scores(expected, deployed)}
        if task == "priority":
            critical = [index for index, label in enumerate(expected) if label == "critical"]
            report["critical_cases"] = {
                "total": len(critical), "model_correct": sum(raw_labels[index] == "critical" for index in critical),
                "advice_correct": sum(deployed[index] == "critical" for index in critical),
            }
    report["independent_critical_rule_count"] = sum(item.critical_rule for item in recommendations)
    report["review_required"] = sum(item.review_required for item in recommendations)
    report["sources"] = Counter(item.source for item in recommendations)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
