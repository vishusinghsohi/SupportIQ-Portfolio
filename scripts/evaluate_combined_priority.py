"""Compare early escalation signals and prepare labels for independent review."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from random import Random

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import cohen_kappa_score, confusion_matrix

from evaluate_priority_candidate import LABELS, ROOT, critical_incident, load_cases, mask_sensitive_text, rates, score, signature


def signals(model, text):
    probabilities = model.predict_proba(text.map(mask_sensitive_text))
    critical_index = list(model.classes_).index("Critical")
    return probabilities[:, critical_index], model.classes_[probabilities.argmax(axis=1)] == "Critical"


def choose_cutoff(critical, rules, probabilities):
    candidates = [
        (float(cutoff), rates(critical, rules | (probabilities >= cutoff)))
        for cutoff in np.linspace(0.05, 0.95, 19)
    ]
    eligible = [candidate for candidate in candidates if candidate[1]["precision"] >= .65 and candidate[1]["fpr"] <= .15]
    if not eligible:
        return None
    return max(eligible, key=lambda item: (item[1]["recall"], item[1]["precision"], item[0]))


def review_id(text):
    return sha256(text.encode()).hexdigest()[:16]


def blind_review(cases, path):
    entries = cases.to_dict(orient="records")
    Random(20261206).shuffle(entries)
    blinded = [
        {"review_id": review_id(item["text"]),
         "ticket_text": item["text"], "reviewer_priority": None, "impact_evidence": None}
        for item in entries
    ]
    path.write_text("".join(json.dumps(item) + "\n" for item in blinded), encoding="utf-8")


def compare_review(cases, path):
    expected = {review_id(row.text): row.priority for row in cases.itertuples(index=False)}
    review = pd.read_json(path, lines=True)
    if not review.review_id.is_unique or set(review.review_id) != set(expected) or not set(review.reviewer_priority) <= set(LABELS):
        raise ValueError("The completed review must include a valid priority for each issued review ID")
    reference = review.review_id.map(expected)
    assigned = review.reviewer_priority
    return {
        "cases": len(review),
        "agreement": round(float(reference.eq(assigned).mean()), 4),
        "cohen_kappa": round(float(cohen_kappa_score(reference, assigned, labels=LABELS)), 4),
        "class_order": LABELS,
        "confusion_matrix": confusion_matrix(reference, assigned, labels=LABELS).tolist(),
        "disagreements": review.loc[reference.ne(assigned), "review_id"].tolist(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--blind-review", type=Path, required=True)
    parser.add_argument("--reviewed", type=Path, help="Completed file returned by an independent reviewer")
    args = parser.parse_args()

    candidate = joblib.load(args.candidate)
    baseline = joblib.load(ROOT / "ml/artifacts/triage_models.joblib")["models"]["priority"]
    calibration = load_cases(ROOT / "tests/priority-calibration.jsonl")
    calibration_probabilities, _ = signals(candidate, calibration.text)
    selection = choose_cutoff(
        calibration.priority.eq("Critical").to_numpy(),
        calibration.text.map(lambda value: critical_incident(value) is not None).to_numpy(),
        calibration_probabilities,
    )

    challenge = ROOT / "tests/priority-operations-challenge.jsonl"
    holdout = load_cases(challenge)
    holdout_severity = holdout.priority.eq("Critical").to_numpy()
    earlier = [load_cases(ROOT / f"tests/priority-{group}.jsonl") for group in ("development", "calibration", "final")]
    distinct = set(holdout.text.map(signature))
    if len(distinct) != len(holdout) or any(distinct.intersection(cases.text.map(signature)) for cases in earlier):
        raise ValueError("The new holdout includes a repeated normalized ticket")

    rules = holdout.text.map(lambda value: critical_incident(value) is not None).to_numpy()
    _, baseline_argmax = signals(baseline, holdout.text)
    probabilities, candidate_argmax = signals(candidate, holdout.text)
    report = {
        "challenge_sha256": sha256(challenge.read_bytes()).hexdigest(),
        "cases": {label: int(holdout.priority.eq(label).sum()) for label in LABELS},
        "baseline": score(baseline, holdout),
        "candidate": score(candidate, holdout),
        "independent_rules": rates(holdout_severity, rules),
        "rules_or_baseline_argmax": rates(holdout_severity, rules | baseline_argmax),
        "rules_or_candidate_argmax": rates(holdout_severity, rules | candidate_argmax),
        "manual_confirmation_required": int(len(holdout)),
        "human_accuracy_and_time_to_acknowledge": None,
    }
    if selection:
        cutoff, calibration_scores = selection
        report["calibration_selected_cutoff"] = cutoff
        report["selected_cutoff_calibration"] = calibration_scores
        report["rules_or_candidate_cutoff"] = rates(holdout_severity, rules | (probabilities >= cutoff))
    else:
        report["calibration_selected_cutoff"] = None
    review_cases = pd.concat([earlier[-1], holdout], ignore_index=True)
    report["independent_label_review"] = (
        compare_review(review_cases, args.reviewed) if args.reviewed else None
    )
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    blind_review(review_cases, args.blind_review)


if __name__ == "__main__":
    main()
