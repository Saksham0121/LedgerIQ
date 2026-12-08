"""One numeric row per transaction for the ML detector. No nulls: every gap gets a neutral value."""

import polars as pl

FEATURES = [
    "log_amount",
    "peer_z",
    "ratio_to_entity_median",
    "hour",
    "weekday",
    "day_of_month",
    "days_to_month_end",
    "is_weekend",
    "vendor_age_days",
    "count_7d",
    "count_30d",
    "gl_category_mismatch",
    "is_round",
    "receipt_present",
    "freq_department",
    "freq_gl_account",
    "freq_category",
]
NEUTRAL_HOUR = 12  # claims carry no time of day
OLD_VENDOR_DAYS = 3650  # claims and unknown vendors count as long-established


def build(items: pl.DataFrame) -> pl.DataFrame:
    """`items` is stats.transactions(). Returns txn_id plus FEATURES, sorted by txn_id."""
    rows = items.with_columns(one=pl.lit(1)).sort("entity", "day", nulls_last=True)
    # rows with no vendor or employee (payroll, journals) are not one entity: they get the
    # neutral values of a transaction on its own
    alone = pl.col("entity").is_null()
    rows = rows.with_columns(
        ratio_to_entity_median=pl.when(alone)
        .then(1.0)
        .otherwise(pl.col("amount") / pl.col("amount").median().over("entity")),
        hour=pl.col("hour").fill_null(NEUTRAL_HOUR),
        weekday=pl.col("day").dt.weekday(),
        day_of_month=pl.col("day").dt.day(),
        days_to_month_end=(pl.col("day").dt.month_end() - pl.col("day")).dt.total_days(),
        is_weekend=pl.col("day").dt.weekday() >= 6,
        vendor_age_days=pl.col("vendor_age_days").fill_null(OLD_VENDOR_DAYS),
        count_7d=pl.when(alone)
        .then(1)
        .otherwise(pl.col("one").rolling_sum_by("day", window_size="7d").over("entity")),
        count_30d=pl.when(alone)
        .then(1)
        .otherwise(pl.col("one").rolling_sum_by("day", window_size="30d").over("entity")),
        gl_category_mismatch=pl.col("mismatch"),
        is_round=(pl.col("amount") >= 100) & (pl.col("amount") % 100 == 0),
        **{
            f"freq_{col}": pl.len().over(pl.col(col).fill_null("")) / pl.len()
            for col in ("department", "gl_account", "category")
        },
    )
    return (
        rows.select("txn_id", *[pl.col(f).cast(pl.Float64) for f in FEATURES])
        .with_columns(pl.col(FEATURES).fill_nan(0).fill_null(0))
        .sort("txn_id")
    )
