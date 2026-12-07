"""Verify candidate Hugging Face metadata and the selected local CSV.

This is a Step 1 verification utility. It intentionally performs lightweight
schema and suitability checks only; full EDA visualizations and preprocessing
belong to the next approved step.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import statistics
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


CANDIDATE_REPOSITORIES = (
    "Dennis290/polaris-support-tickets-v2",
    "s2pidape/support-ticket-dataset",
)
SELECTED_REPOSITORY = CANDIDATE_REPOSITORIES[0]
SELECTED_REVISION = "9e014c72b6383d7bedfb63dc6004ff805ecae64e"
SELECTED_DATA_FILE = Path("data/raw/polaris-support-tickets-v2/polaris_tickets_v2.csv")
DEFAULT_OUTPUT = Path("data/raw/polaris-support-tickets-v2/verification.json")
USER_AGENT = "SupportIQ-dataset-verification/1.0"

TARGET_COLUMNS = ("topic", "type", "priority", "routing", "sentiment")
LABEL_COLUMNS = ("reported_category", *TARGET_COLUMNS)
TEXT_COLUMNS = ("subject", "body")
EMAIL_RE = re.compile(r"\b[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}\b", re.IGNORECASE)
PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d[\d\s().-]{7,}\d)(?!\d)")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-file", type=Path, default=SELECTED_DATA_FILE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--skip-network",
        action="store_true",
        help="verify only the local selected CSV and omit live Hugging Face metadata",
    )
    return parser.parse_args()


def fetch_json(url: str) -> dict[str, Any]:
    request = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=120) as response:
        value = json.load(response)
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object from {url}")
    return value


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file_handle:
        for chunk in iter(lambda: file_handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def clean(value: str | None) -> str:
    return (value or "").strip()


def infer_type(values: list[str]) -> str:
    non_empty = [value for value in values if value != ""]
    if not non_empty:
        return "empty"
    if all(value.lower() in {"true", "false", "yes", "no"} for value in non_empty):
        return "boolean-like string"
    try:
        for value in non_empty:
            int(value)
        return "integer-like string"
    except ValueError:
        pass
    try:
        for value in non_empty:
            float(value)
        return "number-like string"
    except ValueError:
        pass
    try:
        for value in non_empty:
            datetime.fromisoformat(value.replace("Z", "+00:00"))
        return "datetime-like string"
    except ValueError:
        return "string"


def quantiles(values: list[int]) -> dict[str, float | None]:
    if not values:
        return {"min": None, "mean": None, "median": None, "p95": None, "max": None}
    ordered = sorted(values)
    p95_index = min(len(ordered) - 1, round(0.95 * (len(ordered) - 1)))
    return {
        "min": ordered[0],
        "mean": round(statistics.fmean(ordered), 2),
        "median": statistics.median(ordered),
        "p95": ordered[p95_index],
        "max": ordered[-1],
    }


def selected_csv_findings(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8-sig", newline="") as file_handle:
        reader = csv.DictReader(file_handle)
        columns = reader.fieldnames or []
        rows = [{column: clean(row.get(column)) for column in columns} for row in reader]

    missing = {
        column: sum(1 for row in rows if row[column] == "") for column in columns
    }
    duplicate_row_count = len(rows) - len({tuple(row[column] for column in columns) for row in rows})
    ticket_ids = [row.get("ticket_id", "") for row in rows]
    duplicate_ticket_id_count = len(ticket_ids) - len(set(ticket_ids))

    distributions = {
        column: dict(sorted(Counter(row[column] for row in rows).items()))
        for column in LABEL_COLUMNS
        if column in columns
    }

    text_length = {
        column: quantiles([len(row[column]) for row in rows])
        for column in TEXT_COLUMNS
        if column in columns
    }

    # Scan customer-authored text only. Structured timestamps and identifiers
    # contain digits and would otherwise create phone-number false positives.
    text_columns_present = [column for column in TEXT_COLUMNS if column in columns]
    email_rows = sum(
        1
        for row in rows
        if any(EMAIL_RE.search(row.get(column, "")) for column in text_columns_present)
    )
    phone_rows = sum(
        1
        for row in rows
        if any(PHONE_RE.search(row.get(column, "")) for column in text_columns_present)
    )

    potential_leakage = {
        "target_columns_present_in_source": [
            column for column in TARGET_COLUMNS if column in columns
        ],
        "columns_to_exclude_from_features": [
            column
            for column in (
                "ticket_id",
                "topic",
                "type",
                "priority",
                "routing",
                "sentiment",
            )
            if column in columns
        ],
        "review_notes": [
            "Ground-truth target columns are included for supervised evaluation and must not be used as features.",
            "reported_category is documented as a noisy intake field and may be retained as an input feature only if the product has that field at intake.",
            "event_id and event_type are temporal metadata; split by time or event group before evaluating generalization.",
            "Synthetic text-to-label signals may be unusually clean; results must not be treated as production accuracy.",
        ],
    }

    return {
        "file": str(path),
        "sha256": sha256_file(path),
        "row_count": len(rows),
        "column_count": len(columns),
        "columns": columns,
        "inferred_types": {
            column: infer_type([row[column] for row in rows]) for column in columns
        },
        "sample_records": rows[:3],
        "missing_value_counts": missing,
        "duplicate_row_count": duplicate_row_count,
        "duplicate_ticket_id_count": duplicate_ticket_id_count,
        "label_distributions": distributions,
        "text_length_characters": text_length,
        "pii_pattern_scan": {
            "rows_with_email_pattern": email_rows,
            "rows_with_phone_pattern": phone_rows,
            "note": "Pattern scan only; absence of matches is not proof that text contains no sensitive information.",
        },
        "potential_leakage": potential_leakage,
    }


def candidate_summary(metadata: dict[str, Any]) -> dict[str, Any]:
    card_data = metadata.get("cardData") or {}
    return {
        "repo_id": metadata.get("id"),
        "author": metadata.get("author"),
        "sha": metadata.get("sha"),
        "last_modified": metadata.get("lastModified"),
        "created_at": metadata.get("createdAt"),
        "license": card_data.get("license"),
        "language": card_data.get("language"),
        "task_categories": card_data.get("task_categories"),
        "size_categories": card_data.get("size_categories"),
        "tags": card_data.get("tags"),
        "siblings": [item.get("rfilename") for item in metadata.get("siblings", [])],
        "description_excerpt": " ".join(str(metadata.get("description", "")).split())[:1000],
    }


def main() -> int:
    args = parse_args()
    data_file = args.data_file.resolve()
    if not data_file.is_file():
        print(f"Selected data file does not exist: {data_file}", file=sys.stderr)
        return 1

    result: dict[str, Any] = {
        "verified_at_utc": datetime.now(timezone.utc).isoformat(),
        "selected_dataset": {
            "repo_id": SELECTED_REPOSITORY,
            "revision": SELECTED_REVISION,
            "data_file": str(data_file),
        },
        "local_findings": selected_csv_findings(data_file),
    }

    if not args.skip_network:
        candidates: list[dict[str, Any]] = []
        for repo_id in CANDIDATE_REPOSITORIES:
            metadata_url = f"https://huggingface.co/api/datasets/{repo_id}"
            metadata = fetch_json(metadata_url)
            candidates.append(candidate_summary(metadata))
        result["candidate_metadata"] = candidates

    output_path = args.output.resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    print(f"Wrote verification report: {output_path}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (HTTPError, URLError, TimeoutError, ValueError) as exc:
        print(f"Dataset verification failed: {exc}", file=sys.stderr)
        raise SystemExit(1)

