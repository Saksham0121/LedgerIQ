"""Statistical detectors: anomalies no fixed rule describes, each scored 0-1 with a reason.

All of them work on one table of transactions (GL charges and expense claims) built by
`transactions`. Amounts are compared on a log scale, because money is roughly log-normal:
a z-score on raw amounts would flag every large-but-normal invoice.
"""

import math
from pathlib import Path

import polars as pl
from sqlalchemy.orm import Session

from app.models import Dataset
from app.services.detect import findings, rules_engine

DETECTOR = "stat"
MIN_GROUP = 5  # smaller peer groups have no meaningful median
Z_FLAG = 3.5  # Iglewicz and Hoaglin's cut-off for the modified z-score
# a travel day alone can bring 5 claims (hotel, meals, taxis), so a spike starts at 8
FREQ_MIN, FREQ_RATIO, FREQ_WINDOW = 8, 3, 30  # transactions a day, x usual, active days
ROUND_MIN_HISTORY, ROUND_MAX_SHARE = 10, 0.1
BENFORD_MIN, BENFORD_SLACK, BENFORD_SCORE = 100, 4, 0.3
DRIFT_MIN_MONTHS, DRIFT_RATIO, DRIFT_TOP = 6, 1.5, 3
BENFORD = {d: math.log10(1 + 1 / d) for d in range(1, 10)}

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
    parts = [p for p in parts if p.height]  # an empty table has untyped columns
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


def frequency_spikes(items: pl.DataFrame) -> list[dict]:
    """Days on which one vendor or employee has many times its usual number of transactions."""
    daily = (
        items.filter(pl.col("entity").is_not_null())
        .group_by("entity", "day")
        .agg(day_count=pl.len())
        .sort("entity", "day")
        .with_columns(
            usual=pl.col("day_count")
            .rolling_median(FREQ_WINDOW, min_samples=1)
            .shift(1)
            .over("entity")
        )
        # an entity's first active day has no habit to compare with (usual is null): not judged
        .filter(
            (pl.col("day_count") >= FREQ_MIN)
            & (pl.col("day_count") >= FREQ_RATIO * pl.col("usual"))
        )
    )
    found = items.join(daily, on=["entity", "day"]).with_columns(
        score=pl.col("day_count") / (10 * pl.col("usual"))
    )
    return _hits(found, "medium", "amount", ["entity", "day_count", "usual"])


def round_amounts(items: pl.DataFrame) -> list[dict]:
    """Whole-hundred amounts from a vendor or employee that almost never uses them."""
    found = (
        items.filter(pl.col("entity").is_not_null())
        .with_columns(is_round=(pl.col("amount") >= 100) & (pl.col("amount") % 100 == 0))
        .with_columns(
            round_share=pl.col("is_round").mean().over("entity"),
            history=pl.len().over("entity"),
        )
        .filter(
            pl.col("is_round")
            & (pl.col("history") >= ROUND_MIN_HISTORY)
            & (pl.col("round_share") <= ROUND_MAX_SHARE)
        )
        .with_columns(score=1 - pl.col("round_share"))
    )
    return _hits(found, "low", "amount", ["entity", "round_share", "history"])


def benford_mad(amounts: list[float]) -> tuple[float, float]:
    """Mean absolute deviation of first digits from Benford's law, and the MAD a genuine
    Benford sample of this size would show by chance."""
    digits = [int(f"{a:e}"[0]) for a in amounts if a > 0]
    n = len(digits)
    mad = sum(abs(digits.count(d) / n - p) for d, p in BENFORD.items()) / 9
    # E|N(0, s)| = s * sqrt(2 / pi), with s the binomial standard error of each digit's share
    chance = sum(math.sqrt(2 / math.pi * p * (1 - p) / n) for p in BENFORD.values()) / 9
    return mad, chance


def benford(items: pl.DataFrame) -> list[dict]:
    """Every transaction of a vendor or employee whose first digits ignore Benford's law.
    Weak evidence on its own, so it scores low."""
    hits = []
    for _, group in items.filter(pl.col("entity").is_not_null()).group_by("entity"):
        if group.height < BENFORD_MIN:
            continue
        mad, chance = benford_mad(group["amount"].to_list())
        if mad <= max(0.015, BENFORD_SLACK * chance):
            continue
        found = group.with_columns(
            score=pl.lit(BENFORD_SCORE), benford_mad=pl.lit(mad), chance_mad=pl.lit(chance)
        )
        hits += _hits(found, "low", "amount", ["entity", "benford_mad", "chance_mad"])
    return hits


def department_drift(items: pl.DataFrame) -> list[dict]:
    """A department's month far above its own usual monthly spend. The finding goes on the
    transactions that most explain the jump (furthest above their own peer norm)."""
    monthly = (
        items.filter(pl.col("department").is_not_null())
        .with_columns(month=pl.col("day").dt.truncate("1mo"))
        .group_by("department", "month")
        .agg(total=pl.col("amount").sum())
        .with_columns(
            months=pl.len().over("department"),
            usual=pl.col("total").median().over("department"),
            drift_z=robust_z(pl.col("total").log(), "department"),
        )
        .filter(
            (pl.col("months") >= DRIFT_MIN_MONTHS)
            & (pl.col("drift_z") > Z_FLAG)
            & (pl.col("total") >= DRIFT_RATIO * pl.col("usual"))
        )
    )
    found = (
        items.with_columns(month=pl.col("day").dt.truncate("1mo"))
        .join(monthly, on=["department", "month"])
        .with_columns(excess=pl.col("amount") - pl.col("peer_median"))
        .sort("excess", descending=True)
        .group_by("department", "month", maintain_order=True)
        .head(DRIFT_TOP)
        .with_columns(score=pl.col("drift_z") / 10, month=pl.col("month").cast(pl.String))
    )
    return _hits(found, "low", "excess", ["department", "month", "total", "usual", "drift_z"])


DETECTORS = {
    "peer_z": peer_outliers,
    "frequency": frequency_spikes,
    "round_amount": round_amounts,
    "benford": benford,
    "dept_drift": department_drift,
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
