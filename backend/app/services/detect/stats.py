"""Statistical detectors: anomalies no fixed rule describes, each scored 0-1 with a reason.

All of them work on one table of transactions (GL charges and expense claims) built by
`transactions`. Amounts are compared on a log scale, because money is roughly log-normal:
a z-score on raw amounts would flag every large-but-normal invoice.
"""

from pathlib import Path

import polars as pl
from sqlalchemy.orm import Session

from app.models import Dataset
from app.services.detect import findings, rules_engine

DETECTOR = "stat"
MIN_GROUP = 5  # smaller peer groups have no meaningful median
Z_FLAG = 3.5  # Iglewicz and Hoaglin's cut-off for the modified z-score

GL_SQL = """
SELECT txn_id, 'gl' AS source, vendor_id AS entity, vendor_name AS entity_name,
    gl_account || '|' || coalesce(vendor_id, '') AS peer, department, gl_account,
    'ledger' AS category, CAST(amount AS DOUBLE) AS amount, posting_date AS day,
    hour(posting_time) AS hour, true AS receipt_present, {age} AS vendor_age_days,
    false AS mismatch
FROM charges
"""
EXPENSE_SQL = """
SELECT claim_id AS txn_id, 'expense' AS source, employee_id AS entity, employee_name AS entity_name,
    coalesce(department, '') || '|' || coalesce(expense_type, merchant_category, '') AS peer,
    department, gl_account, coalesce(merchant_category, 'unknown') AS category,
    CAST(amount AS DOUBLE) AS amount, expense_date AS day, NULL::INTEGER AS hour,
    coalesce(receipt_present, true) AS receipt_present, NULL::BIGINT AS vendor_age_days,
    {mismatch} AS mismatch
FROM expenses
"""
MISMATCH = """coalesce(merchant_category NOT IN ('unknown')
    AND len(expected_categories) > 0
    AND NOT list_contains(expected_categories, merchant_category), false)"""


def transactions(folder: Path) -> pl.DataFrame:
    """GL charges and expense claims in one frame, with a log amount and peer statistics."""
    parts = []
    with rules_engine.connect(folder) as con:
        columns = rules_engine.available_columns(con)
        views = {r[0] for r in con.execute("SELECT view_name FROM duckdb_views()").fetchall()}
        if "charges" in views:
            age = "vendor_age_days" if "gl_lines.vendor_age_days" in columns else "NULL::BIGINT"
            parts.append(_frame(con.sql(GL_SQL.format(age=age))))
        if "expenses" in views:
            mismatch = MISMATCH if "expenses.expected_categories" in columns else "false"
            parts.append(_frame(con.sql(EXPENSE_SQL.format(mismatch=mismatch))))
    if not parts:
        return pl.DataFrame()
    return with_peer_stats(pl.concat(parts, how="vertical_relaxed"))


def with_peer_stats(items: pl.DataFrame) -> pl.DataFrame:
    """Drop non-positive amounts; add log_amount, peer_z and peer_median."""
    items = items.filter(pl.col("amount") > 0)
    return items.with_columns(log_amount=pl.col("amount").log()).with_columns(
        peer_z=robust_z(pl.col("log_amount"), "peer"),
        peer_median=pl.col("log_amount").median().over("peer").exp(),
    )


def _frame(relation) -> pl.DataFrame:
    # DuckDB's .pl() needs pyarrow (a large package); plain rows are plenty at ledger sizes
    return pl.DataFrame(
        relation.fetchall(), schema=relation.columns, orient="row", infer_schema_length=None
    )


def robust_z(value: pl.Expr, group: str) -> pl.Expr:
    """(x - median) / (1.4826 x MAD) within the group; 0 for groups too small to judge.

    When MAD is 0 (most values identical) the mean absolute deviation stands in, so the one
    odd value in a group of identical ones still stands out. A group of identical values gets 0.
    """
    median = value.median().over(group)
    deviation = (value - median).abs()
    mad = deviation.median().over(group)
    scale = pl.when(mad > 0).then(1.4826 * mad).otherwise(1.2533 * deviation.mean().over(group))
    big_enough = value.count().over(group) >= MIN_GROUP
    return pl.when(big_enough & (scale > 0)).then((value - median) / scale).otherwise(0.0)


def _hits(frame: pl.DataFrame, severity: str, exposure: str, details: list[str]) -> list[dict]:
    return [
        {
            "txn_id": row["txn_id"],
            "score": round(min(1.0, max(0.0, row["score"])), 4),
            "severity": severity,
            "exposure": round(abs(row[exposure]), 2),
            "details": {k: _plain(row[k]) for k in details},
        }
        for row in frame.iter_rows(named=True)
    ]


def _plain(value):
    return round(value, 3) if isinstance(value, float) else value


def peer_outliers(items: pl.DataFrame) -> list[dict]:
    """Amounts far above what is normal for the same account and vendor (or department and
    expense type)."""
    found = items.filter(pl.col("peer_z") > Z_FLAG).with_columns(
        score=pl.col("peer_z") / 10,
        times_typical=pl.col("amount") / pl.col("peer_median"),
        excess=pl.col("amount") - pl.col("peer_median"),
    )
    return _hits(found, "medium", "excess", ["peer", "peer_z", "peer_median", "times_typical"])


DETECTORS = {
    "peer_z": peer_outliers,
}


def detect(folder: Path) -> dict[str, list[dict]]:
    items = transactions(folder)
    if items.is_empty():
        return {}
    return {name: detector(items) for name, detector in DETECTORS.items()}


def run(db: Session, dataset: Dataset) -> dict[str, int]:
    """Run every statistical detector on a ready dataset and replace its stat findings."""
    if not dataset.parquet_path:
        raise ValueError(f"dataset {dataset.id} has no Parquet files yet")
    hits = detect(Path(dataset.parquet_path))
    findings.replace(db, dataset.id, DETECTOR, hits)
    return {name: len(found) for name, found in hits.items()}
