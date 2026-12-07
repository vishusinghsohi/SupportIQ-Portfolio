from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.data_pipeline import DEFAULT_RAW, clean_dataset, load_raw_dataset, save_frame


def main() -> int:
    parser = argparse.ArgumentParser(description="Clean and validate the pinned SupportIQ training dataset.")
    parser.add_argument("--input", type=Path, default=DEFAULT_RAW)
    parser.add_argument("--output", type=Path, default=ROOT / "data/processed/polaris_support_tickets_clean.parquet")
    parser.add_argument("--quarantine", type=Path, default=ROOT / "data/quarantine/polaris_support_tickets_invalid.parquet")
    parser.add_argument("--summary", type=Path, default=ROOT / "data/processed/preprocessing_summary.json")
    args = parser.parse_args()

    raw = load_raw_dataset(args.input)
    clean, quarantine, summary = clean_dataset(raw)
    save_frame(clean, args.output)
    save_frame(quarantine, args.quarantine)
    args.summary.parent.mkdir(parents=True, exist_ok=True)
    args.summary.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    print(json.dumps({**summary, "output": str(args.output), "quarantine": str(args.quarantine)}, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
