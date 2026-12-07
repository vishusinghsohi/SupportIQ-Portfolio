from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))

from scripts.data_pipeline import DEFAULT_RAW, clean_dataset, load_raw_dataset, save_frame


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the reproducible SupportIQ dataset ingestion pipeline.")
    parser.add_argument("--input", type=Path, default=DEFAULT_RAW)
    parser.add_argument("--source-revision", default="9e014c72b6383d7bedfb63dc6004ff805ecae64e")
    parser.add_argument("--processed", type=Path, default=ROOT / "data/processed/polaris_support_tickets_clean.parquet")
    parser.add_argument("--quarantine", type=Path, default=ROOT / "data/quarantine/polaris_support_tickets_invalid.parquet")
    parser.add_argument("--summary", type=Path, default=ROOT / "data/processed/ingestion_summary.json")
    parser.add_argument("--demo-import", action="store_true", help="Explicitly copy a small sample into operational tables as labelled demo data.")
    parser.add_argument("--demo-limit", type=int, default=50)
    parser.add_argument("--database-url", default=None)
    args = parser.parse_args()

    raw = load_raw_dataset(args.input)
    cleaned, quarantine, quality = clean_dataset(raw)
    checksum = sha256(args.input)
    save_frame(cleaned, args.processed)
    save_frame(quarantine, args.quarantine)

    result = {
        "source_name": "Dennis290/polaris-support-tickets-v2",
        "source_revision": args.source_revision,
        "source_checksum": checksum,
        "started_at": utc_now().isoformat(),
        "status": "processed_only",
        "accepted_count": int(len(cleaned)),
        "rejected_count": int(len(quarantine)),
        "duplicate_count": int(quality["duplicate_rows_removed"]),
        "demo_import_requested": bool(args.demo_import),
        "demo_import_count": 0,
        "historical_training_data_separation": "Training data remains in data/processed and is not loaded into active tickets unless --demo-import is supplied.",
    }

    if args.demo_import:
        if args.demo_limit < 1:
            raise ValueError("--demo-limit must be positive")
        if args.database_url:
            os.environ["SUPPORTIQ_DATABASE_URL"] = args.database_url
        from sqlalchemy import select

        from app.db import Base, SessionLocal, engine, set_scope
        from app.models import IngestionRun, Ticket
        from app.schemas import TicketCreate
        from app.services.seed import seed_reference_data
        from app.services.ticket_service import create_ticket

        Base.metadata.create_all(bind=engine)
        db = SessionLocal()
        set_scope(db, 1)
        try:
            existing = db.scalar(
                select(IngestionRun).where(
                    IngestionRun.source_checksum == checksum,
                    IngestionRun.source_revision == args.source_revision,
                    IngestionRun.status == "completed",
                )
            )
            if existing:
                result["status"] = "already_ingested"
                result["message"] = "The exact source revision and checksum were already imported; no duplicate load was performed."
            else:
                seed_reference_data(db)
                run = IngestionRun(
                    source_name=result["source_name"],
                    source_revision=args.source_revision,
                    source_checksum=checksum,
                    status="running",
                    started_at=utc_now(),
                    details={"mode": "explicit_demo_import", "limit": args.demo_limit},
                )
                db.add(run)
                db.flush()
                for _, row in cleaned.head(args.demo_limit).iterrows():
                    payload = TicketCreate(
                        subject=str(row.get("subject") or row.get("category_label") or "Imported support ticket")[:160],
                        description=str(row.get("body") or row.get("text"))[:5000],
                        customer_name=f"Demo dataset customer {row['ticket_id']}",
                        customer_email=f"{str(row['ticket_id']).lower()}@demo.supportiq.com",
                        channel="API",
                    )
                    ticket = create_ticket(db, payload)
                    ticket.data_origin = "demo_dataset"
                result["demo_import_count"] = min(args.demo_limit, len(cleaned))
                run.status = "completed"
                run.accepted_count = result["demo_import_count"]
                run.rejected_count = len(quarantine)
                run.duplicate_count = quality["duplicate_rows_removed"]
                run.completed_at = utc_now()
                db.commit()
                result["status"] = "completed"
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    args.summary.parent.mkdir(parents=True, exist_ok=True)
    args.summary.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    print(json.dumps(result, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
