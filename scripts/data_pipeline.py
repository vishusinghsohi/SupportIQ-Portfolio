from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RAW = ROOT / "data" / "raw" / "polaris-support-tickets-v2" / "polaris_tickets_v2.csv"

PRIORITY_MAP = {"critical": "Critical", "high": "High", "medium": "Medium", "low": "Low"}
SENTIMENT_MAP = {
    "positive": "Positive",
    "satisfied": "Positive",
    "neutral": "Neutral",
    "frustrated": "Negative",
    "confused": "Negative",
    "angry": "Negative",
    "overwhelmed": "Negative",
    "anxious": "Negative",
}
ROUTING_MAP = {
    "engineering": "Technical Support",
    "kb_autoresolve": "Technical Support",
    "sales_success": "Account Management",
    "retention": "Account Management",
    "security_incident": "Incident Management",
}

EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d[\d .()-]{7,}\d)(?!\d)")
IP_RE = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")


def standardize_column_names(columns: list[str]) -> list[str]:
    return [re.sub(r"[^a-z0-9]+", "_", value.strip().lower()).strip("_") for value in columns]


def load_raw_dataset(path: Path = DEFAULT_RAW) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"Dataset file was not found: {path}")
    frame = pd.read_csv(path, dtype="string")
    frame.columns = standardize_column_names(list(frame.columns))
    if "created_at" in frame.columns:
        frame["created_at"] = pd.to_datetime(frame["created_at"], errors="coerce", utc=True)
    return frame


def mask_sensitive_text(value: Any) -> str:
    text = "" if pd.isna(value) else str(value)
    text = EMAIL_RE.sub("[EMAIL]", text)
    text = IP_RE.sub("[IP_ADDRESS]", text)
    text = PHONE_RE.sub("[PHONE]", text)
    return re.sub(r"\s+", " ", text).strip()


def pii_scan(frame: pd.DataFrame, text_columns: tuple[str, ...] = ("subject", "body")) -> dict[str, int]:
    counts = {"email_like_matches": 0, "phone_like_matches": 0, "ip_like_matches": 0, "rows_with_any_match": 0}
    for _, row in frame.iterrows():
        row_has_match = False
        text = " ".join("" if pd.isna(row.get(column)) else str(row.get(column)) for column in text_columns)
        for key, pattern in (("email_like_matches", EMAIL_RE), ("phone_like_matches", PHONE_RE), ("ip_like_matches", IP_RE)):
            matches = pattern.findall(text)
            counts[key] += len(matches)
            row_has_match = row_has_match or bool(matches)
        counts["rows_with_any_match"] += int(row_has_match)
    return counts


def clean_dataset(frame: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    data = frame.copy()
    required = {"ticket_id", "body", "priority", "sentiment", "routing", "topic"}
    missing_required_columns = sorted(required - set(data.columns))
    if missing_required_columns:
        raise ValueError(f"Dataset is missing required columns: {missing_required_columns}")

    full_duplicate_mask = data.duplicated(keep="first")
    id_duplicate_mask = data.duplicated(subset=["ticket_id"], keep="first")
    duplicate_rows = data[full_duplicate_mask | id_duplicate_mask].copy()
    data = data[~(full_duplicate_mask | id_duplicate_mask)].copy()

    data["subject"] = data["subject"].fillna("")
    data["body"] = data["body"].fillna("")
    data["text"] = (data["subject"].map(mask_sensitive_text) + " " + data["body"].map(mask_sensitive_text)).str.strip()
    data["subject_masked"] = data["subject"].map(mask_sensitive_text)
    data["body_masked"] = data["body"].map(mask_sensitive_text)
    data["priority_normalized"] = data["priority"].str.strip().str.lower().map(PRIORITY_MAP)
    data["sentiment_normalized"] = data["sentiment"].str.strip().str.lower().map(SENTIMENT_MAP)
    data["department_normalized"] = data["routing"].str.strip().str.lower().map(ROUTING_MAP)
    data["category_label"] = data["topic"].fillna("").astype("string").str.strip()

    invalid_mask = (
        data["ticket_id"].isna()
        | data["text"].eq("")
        | data["priority_normalized"].isna()
        | data["sentiment_normalized"].isna()
        | data["department_normalized"].isna()
        | data["category_label"].eq("")
    )
    quarantine = data[invalid_mask].copy()
    data = data[~invalid_mask].copy()
    data["text_length"] = data["text"].str.len()
    data["subject_length"] = data["subject_masked"].str.len()
    data["body_length"] = data["body_masked"].str.len()

    summary: dict[str, Any] = {
        "input_rows": int(len(frame)),
        "duplicate_rows_removed": int(len(duplicate_rows)),
        "invalid_rows_quarantined": int(len(quarantine)),
        "output_rows": int(len(data)),
        "required_columns": sorted(required),
        "feature_columns": ["text"],
        "target_columns": ["category_label", "priority_normalized", "sentiment_normalized", "department_normalized"],
        "pii_scan_before_masking": pii_scan(frame),
        "leakage_controls": {
            "excluded_identifiers": ["ticket_id"],
            "excluded_targets": ["topic", "type", "priority", "routing", "sentiment"],
            "excluded_post_outcome_metadata": ["event_id", "event_type"],
            "reported_category_policy": "Retained for analysis but excluded from baseline text-only features.",
        },
    }
    return data, quarantine, summary


def save_frame(frame: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(path, index=False)
