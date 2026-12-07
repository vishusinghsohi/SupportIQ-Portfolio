"""Audit template leakage, train grouped/calibrated triage, and score a frozen fixture."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
import sys

import joblib
import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.frozen import FrozenEstimator
from sklearn.metrics import log_loss
from sklearn.model_selection import StratifiedGroupKFold, train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.svm import LinearSVC

from train_baseline import evaluate

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.data_pipeline import mask_sensitive_text

LABELS = {
    "category": "category_label", "priority": "priority_normalized",
    "sentiment": "sentiment_normalized", "routing": "department_normalized",
}


def signature(text: str) -> str:
    text = re.sub(r"\b(?:hi|hey|hello)(?:\s+(?:polaris|support|team|there))*[,!\s]+", "", text.lower())
    return " ".join(re.findall(r"[a-z]+|\d+", re.sub(r"\d+", " number ", text)))


def template_groups(frame: pd.DataFrame) -> tuple[np.ndarray, list[str]]:
    parent = list(range(len(frame)))

    def root(index):
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    first_seen = {}
    keys = []
    for index, row in enumerate(frame.itertuples(index=False)):
        exact = signature(row.text)
        opening = signature(str(row.body_masked)).split()
        template = " ".join(opening[:8]) if len(opening) >= 8 else " ".join(opening)
        keys.append(exact)
        for key in (("normalized text", exact), ("body template", template)):
            if key[1]:
                first_index = first_seen.setdefault(key, index)
                parent[root(index)] = root(first_index)
    return np.array([root(index) for index in range(len(frame))]), keys


def split(frame, groups):
    for seed in range(42, 62):
        folds = [test for _, test in StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=seed)
                 .split(frame, frame["department_normalized"], groups)]
        test, calibration, *train_folds = folds
        train = np.concatenate(train_folds)
        if all(set(frame.iloc[part][column]) == set(frame[column])
               for part in [train, calibration, test] for column in LABELS.values()):
            assert not set(groups[train]) & set(groups[test])
            assert not set(groups[train]) & set(groups[calibration])
            assert not set(groups[test]) & set(groups[calibration])
            return train, calibration, test, seed
    raise ValueError("Could not split template groups while retaining every class")


def classifier():
    return make_pipeline(TfidfVectorizer(ngram_range=(1, 2), min_df=2, max_features=100_000, sublinear_tf=True),
                         LinearSVC(class_weight="balanced", random_state=42))


def calibration_metrics(model, x, y):
    p = model.predict_proba(x)
    best = p.argmax(axis=1)
    confidence = p.max(axis=1)
    correct = model.classes_[best] == np.array(y)
    ece = 0.0
    for lo in np.arange(0, 1, 0.1):
        selected = (confidence >= lo) & (confidence < lo + 0.1 if lo < 0.9 else confidence <= 1)
        if selected.any():
            ece += selected.mean() * abs(confidence[selected].mean() - correct[selected].mean())
    return {"log_loss": round(log_loss(y, p, labels=model.classes_), 4), "ece_10": round(float(ece), 4)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / "data/processed/polaris_support_tickets_clean.parquet")
    parser.add_argument("--artifact", type=Path, default=ROOT / "ml/artifacts/triage_models.joblib")
    parser.add_argument("--report", type=Path, default=ROOT / "reports/ml/reliability_evaluation.json")
    args = parser.parse_args()
    frame = pd.read_parquet(args.input)
    # The source routing field has no billing team. Map the explicit source billing topic
    # to the operational destination for the routing target, never as an input feature.
    frame["department_normalized"] = frame["department_normalized"].astype(str)
    billing = frame["category_label"].eq("billing") & frame["department_normalized"].ne("Incident Management")
    frame.loc[billing, "department_normalized"] = "Billing and Finance"
    holdout = pd.read_csv(ROOT / "tests/authored_support_tickets.csv")
    holdout_text = holdout.text.map(mask_sensitive_text)
    groups, keys = template_groups(frame)
    train, calibration, test, seed = split(frame, groups)
    random_train, random_test = train_test_split(np.arange(len(frame)), test_size=0.2, random_state=42)
    exact_seen = {keys[i] for i in random_train}
    summary = {
        "source_revision": "9e014c72b6383d7bedfb63dc6004ff805ecae64e",
        "rows": len(frame), "train": len(train), "calibration": len(calibration), "test": len(test),
        "group_seed": seed, "groups": len(set(groups)), "normalized_duplicate_rows_beyond_first": len(keys) - len(set(keys)),
        "random_test_with_exact_training_duplicate": sum(keys[i] in exact_seen for i in random_test),
        "random_test_with_train_template": int(np.isin(groups[random_test], groups[random_train]).sum()),
        "random_test_rows": len(random_test), "grouped_split_overlaps": 0,
        "authored_rows": len(holdout), "tasks": {},
    }
    models = {}
    for task, column in LABELS.items():
        x, y = frame["text"], frame[column]
        random_model = classifier().fit(x.iloc[random_train], y.iloc[random_train])
        base = classifier().fit(x.iloc[train], y.iloc[train])
        calibrated = CalibratedClassifierCV(FrozenEstimator(base), method="sigmoid")
        calibrated.fit(x.iloc[calibration], y.iloc[calibration])
        models[task] = calibrated
        result = {
            "random": evaluate(random_model, x.iloc[random_test], y.iloc[random_test], task),
            "grouped_raw": evaluate(base, x.iloc[test], y.iloc[test], task),
            "grouped_calibrated": evaluate(calibrated, x.iloc[test], y.iloc[test], task),
            "authored": evaluate(calibrated, holdout_text, holdout[column], task),
            "grouped_calibration": calibration_metrics(calibrated, x.iloc[test], y.iloc[test]),
            "authored_calibration": calibration_metrics(calibrated, holdout_text, holdout[column]),
        }
        summary["tasks"][task] = result
        print(task, {setting: report["f1_macro"] for setting, report in result.items() if "f1_macro" in report}, flush=True)
    args.artifact.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"version": "tfidf-svc-grouped-v2", "models": models, "calibration": "grouped-sigmoid",
                 "evaluation_metrics": {task: result["authored"] for task, result in summary["tasks"].items()}},
                args.artifact)
    args.report.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print({key: value for key, value in summary.items() if key != "tasks"})


if __name__ == "__main__":
    main()

