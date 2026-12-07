from pathlib import Path
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.data_pipeline import clean_dataset, mask_sensitive_text


def _frame() -> pd.DataFrame:
    return pd.DataFrame([
        {
            "ticket_id": "T-1",
            "created_at": "2026-01-01T00:00:00Z",
            "channel": "web",
            "plan": "pro",
            "user_role": "admin",
            "reported_category": "billing",
            "topic": "billing",
            "type": "bug",
            "priority": "high",
            "routing": "engineering",
            "sentiment": "neutral",
            "event_id": None,
            "event_type": None,
            "subject": "Invoice question",
            "body": "Please contact test.user@example.com about this invoice.",
        },
        {
            "ticket_id": "T-1",
            "created_at": "2026-01-01T00:00:00Z",
            "channel": "web",
            "plan": "pro",
            "user_role": "admin",
            "reported_category": "billing",
            "topic": "billing",
            "type": "bug",
            "priority": "high",
            "routing": "engineering",
            "sentiment": "neutral",
            "event_id": None,
            "event_type": None,
            "subject": "Invoice question",
            "body": "Please contact test.user@example.com about this invoice.",
        },
        {
            "ticket_id": "T-2",
            "created_at": "2026-01-01T00:00:00Z",
            "channel": "web",
            "plan": "pro",
            "user_role": "admin",
            "reported_category": "unknown",
            "topic": "billing",
            "type": "bug",
            "priority": "not-a-priority",
            "routing": "engineering",
            "sentiment": "neutral",
            "event_id": None,
            "event_type": None,
            "subject": "Invalid row",
            "body": "This row should be quarantined.",
        },
    ])


def test_clean_dataset_masks_pii_and_quarantines_invalid_rows() -> None:
    cleaned, quarantine, summary = clean_dataset(_frame())
    assert len(cleaned) == 1
    assert len(quarantine) == 1
    assert summary["duplicate_rows_removed"] == 1
    assert summary["invalid_rows_quarantined"] == 1
    assert "[EMAIL]" in cleaned.iloc[0]["text"]
    assert list(summary["feature_columns"]) == ["text"]


def test_mask_sensitive_text_handles_blank_values() -> None:
    assert mask_sensitive_text(None) == ""
    assert mask_sensitive_text("Reach 192.168.1.10") == "Reach [IP_ADDRESS]"
