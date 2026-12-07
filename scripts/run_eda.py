from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.data_pipeline import DEFAULT_RAW, EMAIL_RE, IP_RE, PHONE_RE, load_raw_dataset, pii_scan, standardize_column_names


def _distribution(frame: pd.DataFrame, column: str) -> dict[str, int]:
    if column not in frame.columns:
        return {}
    return {str(key): int(value) for key, value in frame[column].fillna("<missing>").value_counts(dropna=False).items()}


def _sample_rows(frame: pd.DataFrame) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for _, row in frame.head(5).iterrows():
        subject = "" if pd.isna(row.get("subject")) else str(row.get("subject"))
        body = "" if pd.isna(row.get("body")) else str(row.get("body"))
        rows.append({
            "ticket_id": str(row.get("ticket_id", "")),
            "subject": subject[:100],
            "body": body[:240],
            "priority": str(row.get("priority", "")),
            "routing": str(row.get("routing", "")),
            "sentiment": str(row.get("sentiment", "")),
        })
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate actual EDA findings and plots for SupportIQ.")
    parser.add_argument("--input", type=Path, default=DEFAULT_RAW)
    parser.add_argument("--report-dir", type=Path, default=ROOT / "reports/eda")
    args = parser.parse_args()

    frame = load_raw_dataset(args.input)
    args.report_dir.mkdir(parents=True, exist_ok=True)
    plots = args.report_dir / "plots"
    plots.mkdir(parents=True, exist_ok=True)

    missing = {str(column): int(value) for column, value in frame.isna().sum().items() if int(value) > 0}
    dtypes = {str(column): str(dtype) for column, dtype in frame.dtypes.items()}
    duplicate_rows = int(frame.duplicated().sum())
    duplicate_ids = int(frame["ticket_id"].duplicated().sum()) if "ticket_id" in frame.columns else None
    for column in ("subject", "body"):
        if column not in frame.columns:
            frame[column] = ""
        frame[f"{column}_length"] = frame[column].fillna("").astype(str).str.len()
    text_stats = {
        column: {
            "min": int(frame[f"{column}_length"].min()),
            "mean": round(float(frame[f"{column}_length"].mean()), 2),
            "median": round(float(frame[f"{column}_length"].median()), 2),
            "p95": round(float(frame[f"{column}_length"].quantile(0.95)), 2),
            "max": int(frame[f"{column}_length"].max()),
        }
        for column in ("subject", "body")
    }
    pii = pii_scan(frame)
    leakage = {
        "target_columns": ["topic", "type", "priority", "routing", "sentiment"],
        "identifier_columns": ["ticket_id"],
        "post_outcome_or_metadata_columns": [column for column in ("event_id", "event_type") if column in frame.columns],
        "review_note": "Baseline features should use masked subject/body text only. reported_category is retained for analysis but may not exist at intake.",
    }

    fig, axes = plt.subplots(1, 3, figsize=(16, 5))
    for axis, column, title in zip(axes, ("priority", "routing", "sentiment"), ("Priority", "Routing", "Sentiment")):
        counts = frame[column].fillna("<missing>").value_counts()
        sns.barplot(x=counts.values, y=counts.index, ax=axis, color="#19b7a4")
        axis.set_title(title)
        axis.set_xlabel("Rows")
        axis.set_ylabel("")
    fig.tight_layout()
    fig.savefig(plots / "label_distributions.png", dpi=160)
    plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(14, 5))
    sns.histplot(frame["body_length"], bins=40, ax=axes[0], color="#6684f2")
    axes[0].set_title("Body text length")
    sns.boxplot(x=frame["body_length"], ax=axes[1], color="#f3b562")
    axes[1].set_title("Body text length distribution")
    fig.tight_layout()
    fig.savefig(plots / "text_length_distribution.png", dpi=160)
    plt.close(fig)

    findings = {
        "rows": int(len(frame)),
        "columns": int(len(frame.columns) - 2),
        "column_names": [column for column in frame.columns if not column.endswith("_length")],
        "dtypes": dtypes,
        "missing_values": missing,
        "duplicate_full_rows": duplicate_rows,
        "duplicate_ticket_ids": duplicate_ids,
        "distributions": {column: _distribution(frame, column) for column in ("priority", "routing", "sentiment", "topic", "type")},
        "text_length_stats": text_stats,
        "pii_pattern_scan": pii,
        "leakage_review": leakage,
        "sample_records_masking_note": "Samples are truncated in the report. Text is not treated as production-safe without masking.",
        "sample_records": _sample_rows(frame),
        "quality_notes": [
            "Subject is missing for rows shown in the missing-value report; body is the primary text field.",
            "event_id and event_type are sparse metadata and are excluded from baseline text features.",
            "The source is synthetic according to its dataset card; no production representativeness claim is made.",
        ],
    }
    (args.report_dir / "eda_summary.json").write_text(json.dumps(findings, indent=2, default=str), encoding="utf-8")

    report = [
        "# SupportIQ Polaris Dataset EDA Report",
        "",
        "> Generated from the locally pinned CSV. This report contains observed findings only; it does not claim production performance.",
        "",
        "## Dimensions and schema",
        f"- Rows: **{findings['rows']:,}**",
        f"- Source columns: **{findings['columns']}**",
        f"- Columns: `{', '.join(findings['column_names'])}`",
        "",
        "### Data types",
        "",
        "| Column | Inferred type |",
        "| --- | --- |",
    ]
    report.extend(f"| `{column}` | `{dtype}` |" for column, dtype in dtypes.items())
    report.extend(["", "## Missing values", "", "| Column | Missing rows |", "| --- | ---: |"])
    report.extend(f"| `{column}` | {count:,} |" for column, count in missing.items())
    report.extend([
        "",
        "## Duplicate records",
        "",
        f"- Full duplicate rows: **{duplicate_rows:,}**",
        f"- Duplicate ticket IDs after first occurrence: **{duplicate_ids:,}**",
        "",
        "## Label distributions",
    ])
    for column in ("priority", "routing", "sentiment", "topic", "type"):
        report.extend(["", f"### `{column}`", "", "| Label | Rows |", "| --- | ---: |"])
        report.extend(f"| `{label}` | {count:,} |" for label, count in findings["distributions"][column].items())
    report.extend(["", "## Text length", "", "| Field | Min | Mean | Median | P95 | Max |", "| --- | ---: | ---: | ---: | ---: | ---: |"])
    report.extend(
        f"| `{column}` | {stats['min']:,} | {stats['mean']:,.2f} | {stats['median']:,.2f} | {stats['p95']:,.2f} | {stats['max']:,} |"
        for column, stats in text_stats.items()
    )
    report.extend([
        "",
        "## Sensitive-information scan",
        "",
        f"Email-like matches: **{pii['email_like_matches']:,}**; phone-like matches: **{pii['phone_like_matches']:,}**; IP-like matches: **{pii['ip_like_matches']:,}**; rows with any match: **{pii['rows_with_any_match']:,}**.",
        "The scan is conservative and does not prove that a record contains real personal information. Text is masked before training or external processing.",
        "",
        "## Leakage review",
        "",
        "- Targets must not be included as features: `topic`, `type`, `priority`, `routing`, `sentiment`.",
        "- `ticket_id` is an identifier, not a feature.",
        "- Sparse event metadata is excluded from the text-only baseline.",
        "- `reported_category` is retained for analysis but excluded from the baseline because it may not be present at intake.",
        "",
        "## Quality notes",
        "",
    ])
    report.extend(f"- {note}" for note in findings["quality_notes"])
    report.extend([
        "",
        "## Visualizations",
        "",
        "- [Label distributions](./plots/label_distributions.png)",
        "- [Text length distribution](./plots/text_length_distribution.png)",
    ])
    (args.report_dir / "eda_report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print(json.dumps(findings, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
