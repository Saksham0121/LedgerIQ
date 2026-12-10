"""Numbers for the dataset overview page."""

from pathlib import Path

import polars as pl
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Case, Dataset, Finding
from app.services import consolidate
from app.services.detect import rules_engine

SPEND = {  # money out per month, from each table the dataset has
    "charges": "posting_date",
    "expenses": "expense_date",
}


def overview(db: Session, dataset: Dataset) -> dict:
    folder = Path(dataset.parquet_path)
    monthly: dict[str, dict] = {}
    spend = 0.0
    with rules_engine.connect(folder) as con:
        views = {
            r[0]
            for r in con.execute(
                "SELECT table_name FROM duckdb_tables() UNION SELECT view_name FROM duckdb_views()"
            ).fetchall()
        }
        for table, day in SPEND.items():
            if table not in views:
                continue
            for month, total in con.execute(
                f"SELECT strftime(date_trunc('month', {day}), '%Y-%m'), sum(amount)::DOUBLE "  # noqa: S608
                f"FROM {table} WHERE amount > 0 GROUP BY 1"
            ).fetchall():
                if month is None:
                    continue
                row = monthly.setdefault(month, {"month": month, "spend": 0.0, "flagged": 0.0})
                row["spend"] += total
                spend += total

    findings = db.execute(
        select(Finding.txn_id, Finding.exposure).where(Finding.dataset_id == dataset.id)
    ).all()
    if findings:
        exposure = pl.DataFrame(
            [(t, float(e)) for t, e in findings], schema=["txn_id", "exposure"], orient="row"
        )
        days = consolidate.entities(folder, exposure["txn_id"])
        by_month = (
            exposure.join(days, on="txn_id")
            .group_by(month=pl.col("day").dt.strftime("%Y-%m"))
            .agg(pl.col("exposure").sum())
        )
        for month, total in by_month.iter_rows():
            row = monthly.setdefault(month, {"month": month, "spend": 0.0, "flagged": 0.0})
            row["flagged"] += total

    cases = select(Case).where(Case.dataset_id == dataset.id).subquery()
    kpi = db.execute(
        select(
            func.count(),
            func.coalesce(func.sum(cases.c.exposure), 0),
            func.count().filter(cases.c.status == "open"),
            func.count().filter(cases.c.severity == "high"),
        ).select_from(cases)
    ).one()

    def at_risk(column):
        label = func.coalesce(column, "unknown")
        return [
            {"name": name, "exposure": float(total), "cases": count}
            for name, total, count in db.execute(
                select(label, func.sum(cases.c.exposure), func.count())
                .select_from(cases)
                .group_by(label)
                .order_by(func.sum(cases.c.exposure).desc())
            )
        ]

    return {
        "dataset": {"id": dataset.id, "name": dataset.name, "status": dataset.status},
        "kpis": {
            "transactions": sum(
                v for k, v in dataset.row_counts.items() if k in ("gl_lines", "expenses")
            ),
            "spend": round(spend, 2),
            "findings": len(findings),
            "cases": kpi[0],
            "at_risk": float(kpi[1]),
            "open_cases": kpi[2],
            "high_severity_cases": kpi[3],
        },
        "at_risk_by_department": at_risk(cases.c.department),
        "at_risk_by_detector": at_risk(cases.c.pattern),
        "monthly": [
            monthly[m]
            | {"spend": round(monthly[m]["spend"], 2), "flagged": round(monthly[m]["flagged"], 2)}
            for m in sorted(monthly)
        ],
    }
