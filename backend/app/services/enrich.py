"""Enrichment, run at the end of ingest: clean merchant names and categories, then join the
reference tables (COA, org hierarchy, vendor age) onto the transactions."""

import re
from functools import lru_cache
from pathlib import Path

import polars as pl
import yaml
from rapidfuzz import fuzz, process

MERCHANTS_FILE = Path(__file__).resolve().parents[2] / "config" / "merchants.yaml"
UNKNOWN = "unknown"
FUZZY_CUTOFF = 88  # rapidfuzz ratio on squashed names; catches typos like STARBUKS
MAX_CITY_SUFFIX = 3  # a trailing city code, e.g. "MARRIOTT AUS"
MIN_LEADING = 4  # shorter names ("BP", "VIA") are too likely to be the start of another word

# card-processor prefixes: "SQ *", "PAYPAL *", "TST* ", "SP * ", "PP*"
PREFIX = re.compile(r"^(SQ|SP|TST|PAYPAL|PP|IZ|GOOGLE|APL|AMZN)\s*\*\s*", re.I)
STORE_NUMBER = re.compile(r"\s*#\s*\d+.*$")
TRAILING_DIGITS = re.compile(r"[\s\-]*\d[\d\s\-]*$")
WEB_SUFFIX = re.compile(r"\.(COM|NET|ORG|IO|CO)\b.*$", re.I)


def squash(text: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", text.upper())


@lru_cache
def known_merchants() -> dict[str, tuple[str, str]]:
    """squashed name -> (display name, category)"""
    data = yaml.safe_load(MERCHANTS_FILE.read_text())
    return {squash(name): (name, category) for category, names in data.items() for name in names}


def strip_noise(raw: str) -> str:
    text = PREFIX.sub("", raw.strip())
    text = text.split("*")[0]  # "UBER *TRIP HELP.UBER.COM": the merchant comes before the star
    text = STORE_NUMBER.sub("", text)
    text = WEB_SUFFIX.sub("", text)
    text = TRAILING_DIGITS.sub("", text)
    return re.sub(r"\s+", " ", text).strip(" -*")


def normalize_merchant(raw: str | None) -> tuple[str | None, str]:
    """Card-feed merchant string -> (clean name, category)."""
    if not raw or not raw.strip():
        return None, UNKNOWN
    text = strip_noise(raw)
    key = squash(text)
    known = known_merchants()
    if key in known:
        return known[key]
    # a known name followed by a city code: "HILTON BOS"
    words = text.split()
    if len(words) > 1 and words[-1].isalpha() and len(words[-1]) <= MAX_CITY_SUFFIX:
        shorter = squash(" ".join(words[:-1]))
        if shorter in known:
            return known[shorter]
    match = process.extractOne(key, known.keys(), scorer=fuzz.ratio, score_cutoff=FUZZY_CUTOFF)
    if match:
        return known[match[0]]
    # a known name followed by a descriptor: "HERTZ RENT-A-CAR"
    # shortcut: can misfire on unrelated brands that share a first word ("UNITED RENTALS");
    # move to an MCC lookup when uploads carry merchant category codes
    for size in range(len(words) - 1, 0, -1):
        leading = squash(" ".join(words[:size]))
        if len(leading) >= MIN_LEADING and leading in known:
            return known[leading]
    return (text.title() if text.isupper() else text) or None, UNKNOWN


def _cluster(names: pl.Series) -> dict[str, str]:
    """Unknown merchants spelled differently ("ACME TOOLS" / "Acme Tools") share one spelling."""
    # shortcut: groups by squashed name only; real feeds may need fuzzy clustering of the rest
    best: dict[str, tuple[int, str]] = {}
    for name, count in names.drop_nulls().value_counts().iter_rows():
        key = squash(name)
        if count > best.get(key, (0, ""))[0]:
            best[key] = (count, name)
    return {name: best[squash(name)][1] for name in names.drop_nulls().unique()}


def enrich_expenses(expenses: pl.DataFrame) -> pl.DataFrame:
    raws = expenses["merchant_raw"].unique().to_list()
    mapped = {raw: normalize_merchant(raw) for raw in raws}
    clean = pl.Series([mapped[r][0] for r in expenses["merchant_raw"]], dtype=pl.String)
    category = pl.Series([mapped[r][1] for r in expenses["merchant_raw"]], dtype=pl.String)
    clean = clean.replace_strict(_cluster(clean), default=None)
    # values that came with the upload win; we only fill the gaps
    return expenses.with_columns(
        pl.col("merchant_clean").fill_null(clean),
        pl.when(pl.col("merchant_category").is_null() | (pl.col("merchant_category") == UNKNOWN))
        .then(category)
        .otherwise(pl.col("merchant_category"))
        .alias("merchant_category"),
    )


def _join(left: pl.DataFrame, right: pl.DataFrame, on: str, columns: dict[str, str]):
    """Left-join `columns` (source -> new name) from a reference table, one row per key."""
    picked = right.select(on, *(pl.col(s).alias(t) for s, t in columns.items()))
    picked = picked.unique(on, keep="first", maintain_order=True)  # the same row on every run
    return left.drop([t for t in columns.values() if t in left.columns]).join(
        picked, on=on, how="left"
    )


def enrich(frames: dict[str, pl.DataFrame]) -> dict[str, pl.DataFrame]:
    """Returns new frames; reference tables that were not uploaded are simply skipped."""
    out = dict(frames)
    gl, expenses = out.get("gl_lines"), out.get("expenses")
    coa, vendors, employees = out.get("coa"), out.get("vendors"), out.get("employees")

    if expenses is not None:
        expenses = enrich_expenses(expenses)
        if employees is not None:
            expenses = _join(expenses, employees, "employee_id", {"manager_id": "manager_id"})
        if coa is not None:
            cols = {"type": "account_type", "expected_categories": "expected_categories"}
            expenses = _join(expenses, coa, "gl_account", cols)
        out["expenses"] = expenses

    if gl is not None:
        if coa is not None:
            gl = _join(gl, coa, "gl_account", {"name": "coa_name", "type": "account_type"})
            gl = gl.with_columns(pl.col("gl_account_name").fill_null(pl.col("coa_name"))).drop(
                "coa_name"
            )
        if vendors is not None:
            gl = _join(gl, vendors, "vendor_id", {"created_date": "vendor_created_date"})
            age = (pl.col("posting_date") - pl.col("vendor_created_date")).dt.total_days()
            gl = gl.with_columns(age.alias("vendor_age_days"))
        out["gl_lines"] = gl
    return out
