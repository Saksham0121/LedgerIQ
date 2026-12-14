"""Turn mapped string columns into the canonical schema, and keep count of everything changed.

Nothing is guessed silently: a value that cannot be read becomes null and is reported.
"""

import hashlib

import polars as pl

from app.services.ingest.fx import get_fx
from app.services.schema import MONEY, REQUIRED_COLUMNS, SCHEMAS

# columns added next to the canonical ones
EXTRA_SCHEMA = {"source_file": pl.String, "row_hash": pl.String, "is_exact_duplicate": pl.Boolean}
ID_COLUMN = {"gl_lines": "txn_id", "expenses": "claim_id"}
MONEY_COLUMNS = ("debit", "credit", "amount")
EXAMPLES = 3

DATE_PATTERNS = [  # (shape of the text, format)
    (r"^\d{4}-\d{1,2}-\d{1,2}$", "%Y-%m-%d"),
    (r"^\d{4}/\d{1,2}/\d{1,2}$", "%Y/%m/%d"),
    (r"^\d{1,2}-[A-Za-z]{3}-\d{4}$", "%d-%b-%Y"),
    (r"^\d{1,2} [A-Za-z]{3} \d{4}$", "%d %b %Y"),
    (r"^\d{1,2}\.\d{1,2}\.\d{4}$", "%d.%m.%Y"),
]
SLASH_DATE = r"^(\d{1,2})/(\d{1,2})/\d{4}$"
DATE_AND_TIME = r"^(\S+?)[ T](\d{1,2}:\d{2}(?::\d{2})?)(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?$"
# digits with optional correctly placed thousands separators: "1,234.50" yes, "1.234,50" no
NUMBER = (
    r"^-?(\d{1,3}(,\d{3})+|\d+)?(\.\d+)?([eE][+-]?\d+)?$"  # 1.2E+05 is how Excel shows big ones
)


def parse_money(text: pl.Expr) -> pl.Expr:
    """$1,234.50 / (1,234.50) / 1234.5- / USD 12 -> Decimal. Anything else -> null."""
    stripped = text.str.replace_all(r"[$€£₹¥\s]|^[A-Z]{3}|[A-Z]{3}$", "")
    negative = stripped.str.contains(r"^\(.*\)$|-$")
    digits = stripped.str.replace_all(r"^\(|\)$|-$|^\+", "")
    digits = pl.when(negative).then(pl.lit("-") + digits).otherwise(digits)
    value = (
        pl.when(digits.str.contains(NUMBER) & digits.str.contains(r"\d"))
        .then(digits.str.replace_all(",", ""))
        .cast(pl.Decimal(38, 10), strict=False)
    )
    return value.round(2).cast(MONEY, strict=False)


def parse_date(values: pl.Series) -> pl.Series:
    """Mixed formats in one column are fine. Slash dates are month-first unless the column proves
    otherwise (a first part above 12)."""
    day_first = (values.str.extract(SLASH_DATE, 1).cast(pl.Int32, strict=False).max() or 0) > 12
    patterns = [*DATE_PATTERNS, (SLASH_DATE, "%d/%m/%Y" if day_first else "%m/%d/%Y")]
    text = pl.col("v")
    parsed = pl.coalesce(
        pl.when(text.str.contains(shape)).then(text.str.strptime(pl.Date, fmt, strict=False))
        for shape, fmt in patterns
    )
    return values.rename("v").to_frame().select(parsed)["v"].rename(values.name)


def parse_time(text: pl.Expr) -> pl.Expr:
    return pl.coalesce(
        text.str.strptime(pl.Time, fmt, strict=False)
        for fmt in ("%H:%M:%S", "%H:%M", "%I:%M %p", "%I:%M:%S %p")
    )


def parse_bool(text: pl.Expr) -> pl.Expr:
    lowered = text.str.to_lowercase()
    return (
        pl.when(lowered.is_in(["y", "yes", "true", "1"]))
        .then(True)
        .when(lowered.is_in(["n", "no", "false", "0"]))
        .then(False)
    )


def _parse(frame: pl.DataFrame, column: str, dtype: pl.DataType) -> pl.Series:
    text = pl.col(column)
    if dtype == pl.Date:
        return parse_date(frame[column])
    if dtype == MONEY:
        expr = parse_money(text)
    elif dtype == pl.Time:
        expr = parse_time(text)
    elif dtype == pl.Boolean:
        expr = parse_bool(text)
    elif dtype == pl.Float64:
        expr = text.str.replace_all(",", "").cast(pl.Float64, strict=False)
    elif dtype == pl.List(pl.String):
        expr = text.str.split(";").list.eval(pl.element().str.strip_chars())
    elif column == "currency":
        expr = text.str.to_uppercase()
    else:
        expr = text.str.replace(r"^(\d+)\.0$", "$1")  # spreadsheets turn 6100 into 6100.0
    return frame.select(expr.alias(column))[column]


def _split_date_times(frame: pl.DataFrame, kind: str) -> pl.DataFrame:
    """'2025-01-02 14:05' in a date column: keep the date, move the time to posting_time."""
    for column, dtype in SCHEMAS[kind].items():
        if dtype != pl.Date:
            continue
        stamp = pl.col(column).str.extract(DATE_AND_TIME, 2)
        if column == "posting_date":
            midnight = stamp.str.contains(r"^0?0:00(:00)?$")  # spreadsheets add this to dates
            frame = frame.with_columns(
                pl.col("posting_time").fill_null(pl.when(~midnight).then(stamp))
            )
        frame = frame.with_columns(pl.col(column).str.replace(DATE_AND_TIME, "$1").alias(column))
    return frame


def _convert_currency(frame: pl.DataFrame, report: dict) -> pl.DataFrame:
    fx = get_fx()
    if "currency" not in frame.columns:
        return frame
    report["currency_filled_with_base"] = frame["currency"].null_count()
    frame = frame.with_columns(pl.col("currency").fill_null(fx.base))
    foreign = frame.filter(pl.col("currency") != fx.base)["currency"]
    report["unknown_currency"] = sorted(set(foreign.to_list()) - set(fx.rates))
    report["converted_rows"] = int(foreign.is_in(list(fx.rates)).sum())
    if not len(foreign):
        return frame
    rate = pl.col("currency").replace_strict(
        {fx.base: 1.0} | fx.rates, default=None, return_dtype=pl.Float64
    )
    money = [c for c in MONEY_COLUMNS if c in frame.columns]
    return frame.with_columns(
        # an unknown currency gives null: never treat a foreign amount as if it were base
        (pl.col(c).cast(pl.Float64) * rate).round(2).cast(MONEY, strict=False).alias(c)
        for c in money
    ).with_columns(
        pl.when(rate.is_not_null()).then(pl.lit(fx.base)).otherwise("currency").alias("currency")
    )


def _row_hash(frame: pl.DataFrame) -> pl.Series:
    joined = pl.concat_str(
        [
            (
                pl.col(c).list.join(";")
                if dtype == pl.List(pl.String)
                else pl.col(c).cast(pl.String)
            ).fill_null("")
            for c, dtype in frame.schema.items()
        ],
        separator="\x1f",
    )
    return pl.Series(
        "row_hash",
        [hashlib.sha256(row.encode()).hexdigest()[:32] for row in frame.select(joined).to_series()],
        dtype=pl.String,
    )


def finish(frame: pl.DataFrame, source_file: str) -> pl.DataFrame:
    """Add the bookkeeping columns to a frame that is already canonical."""
    hashes = _row_hash(frame)
    return frame.with_columns(
        pl.lit(source_file).alias("source_file"),
        hashes,
        hashes.is_duplicated().alias("is_exact_duplicate"),
    )


def clean(
    raw: pl.DataFrame, kind: str, mapping: dict[str, str], source_file: str
) -> tuple[pl.DataFrame, dict]:
    schema = SCHEMAS[kind]
    report: dict = {"file": source_file, "rows_read": raw.height}
    report["unmapped_source_columns"] = [c for c in raw.columns if c not in mapping]

    text = raw.with_columns(pl.col(pl.String).str.strip_chars().replace("", None)).filter(
        ~pl.all_horizontal(pl.all().is_null())
    )
    report["blank_rows_removed"] = raw.height - text.height

    # one column per canonical name; those the file does not have are all null
    frame = text.select(
        *(pl.col(source).alias(target) for source, target in mapping.items()),
        *(
            pl.repeat(None, text.height, dtype=pl.String).alias(column)
            for column in schema
            if column not in mapping.values()
        ),
    )
    report["columns_not_provided"] = [c for c in schema if c not in mapping.values()]
    frame = _split_date_times(frame, kind)

    unparseable = {}
    parsed = []
    for column, dtype in schema.items():
        series = _parse(frame, column, dtype)
        bad = frame[column].filter(series.is_null() & frame[column].is_not_null())
        if len(bad):
            unparseable[column] = {"count": len(bad), "examples": bad.head(EXAMPLES).to_list()}
        parsed.append(series)
    frame = pl.DataFrame(parsed)
    report["unparseable"] = unparseable

    if {"debit", "credit"} <= set(mapping.values()) and "amount" not in mapping.values():
        frame = frame.with_columns(
            pl.when(pl.col("debit").is_not_null() | pl.col("credit").is_not_null())
            .then(pl.col("debit").fill_null(0) - pl.col("credit").fill_null(0))
            .cast(MONEY)
            .alias("amount")
        )
    frame = _convert_currency(frame, report)

    required = REQUIRED_COLUMNS[kind]
    report["rows_dropped_missing_required"] = {
        c: frame[c].null_count() for c in required if frame[c].null_count()
    }
    before = frame.height
    frame = frame.drop_nulls(list(required))
    report["rows_dropped"] = before - frame.height

    # hash before ids are made unique, so exact duplicates still match each other
    frame = finish(frame, source_file)
    report["exact_duplicate_rows"] = frame.height - frame["row_hash"].n_unique()
    if id_column := ID_COLUMN.get(kind):
        report["repeated_ids"] = int(frame[id_column].is_duplicated().sum())
        # duplicates are kept (they may be the anomaly) but every row needs its own id
        repeat = pl.int_range(pl.len()).over(id_column)
        while frame[id_column].is_duplicated().any():  # again if the file already had an "A#2"
            frame = frame.with_columns(
                pl.when(repeat > 0)
                .then(pl.format("{}#{}", id_column, repeat + 1))
                .otherwise(id_column)
                .alias(id_column)
            )
    report["rows_written"] = frame.height
    report["nulls"] = {c: frame[c].null_count() for c in schema if frame[c].null_count()}
    return frame, report


def separate_ids(frames: dict[str, pl.DataFrame], reports: dict[str, dict]) -> None:
    """Findings are stored by transaction ID alone, so when claims reuse ledger IDs (both files
    numbered 1, 2, 3...) every claim ID gets a prefix."""
    if not {"gl_lines", "expenses"} <= set(frames):
        return
    claims = frames["expenses"]
    shared = claims["claim_id"].is_in(frames["gl_lines"]["txn_id"].implode()).sum()
    if shared:
        frames["expenses"] = claims.with_columns(pl.format("EXP:{}", "claim_id").alias("claim_id"))
        reports["expenses"]["ids_also_in_ledger"] = int(shared)
