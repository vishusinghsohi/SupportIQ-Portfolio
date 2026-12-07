from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Register verified baseline metrics in SupportIQ's model registry.")
    parser.add_argument("--report", type=Path, default=ROOT / "reports/ml/baseline_evaluation.json")
    parser.add_argument("--database-url", default=None)
    args = parser.parse_args()
    if args.database_url:
        os.environ["SUPPORTIQ_DATABASE_URL"] = args.database_url
    report = json.loads(args.report.read_text(encoding="utf-8"))
    if not report.get("verified"):
        raise ValueError("Only a verified evaluation report can be registered")

    from app.db import Base, SessionLocal, engine
    from app.models import ModelVersion
    from app.services.time_service import utc_now

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        for task, metrics in report["models"].items():
            db.add(ModelVersion(
                name="SupportIQ TF-IDF baseline",
                version="tfidf-logreg-v1",
                task=task,
                artifact_uri=str(report.get("artifact", "ml/artifacts/triage_models.joblib")),
                metrics={"verified": True, **metrics},
                created_at=utc_now(),
            ))
        db.commit()
    finally:
        db.close()
    print(f"Registered {len(report['models'])} model task metrics from {args.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
