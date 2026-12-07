"""Export a consistent snapshot of the reporting schema to Power BI-ready CSVs."""

import argparse
import csv
from pathlib import Path

from app.core.config import settings
from app.db import engine

VIEWS = (
    "dim_date", "dim_department", "dim_agent", "dim_priority", "dim_status",
    "fact_ticket", "fact_sla_event", "fact_review", "fact_prediction", "fact_feedback",
)


def export(output: Path) -> None:
    if settings.environment == "production":
        raise ValueError("The local CSV exporter is disabled in production. Use scoped operational analytics.")
    if engine.dialect.name != "postgresql":
        raise ValueError("The reporting schema requires PostgreSQL")
    output.mkdir(parents=True, exist_ok=True)
    with engine.connect().execution_options(isolation_level="REPEATABLE READ") as connection:
        connection.exec_driver_sql("SELECT set_config('supportiq.organization_id', '1', true)")
        for view in VIEWS:
            result = connection.exec_driver_sql(f"SELECT * FROM reporting.{view} ORDER BY 1")
            with (output / f"{view}.csv").open("w", encoding="utf-8-sig", newline="") as file:
                writer = csv.writer(file)
                writer.writerow(result.keys())
                writer.writerows(result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    export(parser.parse_args().output)
