from datetime import date, time
from decimal import Decimal

import polars as pl
import pytest

from app.data_gen.export import EXPENSE_HEADERS, GL_HEADERS, write_samples
from app.data_gen.generate import generate
from app.services.ingest import clean as cleaning
from app.services.ingest.load import read_table
from app.services.schema import SCHEMAS


def money(*texts):
    frame = pl.DataFrame({"v": list(texts)}, schema={"v": pl.String})
    return frame.select(cleaning.parse_money(pl.col("v")).alias("v"))["v"].to_list()


def test_money_formats():
    assert money(
        "$1,234.50", "(1,234.50)", "($5.00)", "12.5-", "-3", "USD 7", "€ 2", ".5", "1.2E+05"
    ) == [
        Decimal(v)
        for v in (
            "1234.50",
            "-1234.50",
            "-5.00",
            "-12.50",
            "-3.00",
            "7.00",
            "2.00",
            "0.50",
            "120000",
        )
    ]
    # European decimals and junk must fail loudly rather than turn into a different number
    assert money("1.234,50", "10,00", "12,34,567", "abc", "$", "()", None) == [None] * 7


def test_dates():
    def parse(*texts):
        return cleaning.parse_date(pl.Series("d", list(texts))).to_list()

    day = date(2025, 1, 2)
    assert parse("2025-01-02", "01/02/2025", "02-Jan-2025", "2.1.2025", "2025/1/2") == [day] * 5
    assert parse("13/01/2025", "02/01/2025") == [date(2025, 1, 13), date(2025, 1, 2)]
    assert parse("1/2/25", "2025-13-01", "yesterday") == [None] * 3


def gl(rows: list[dict]):
    raw = pl.DataFrame(rows, schema={k: pl.String for k in rows[0]})
    return cleaning.clean(raw, "gl_lines", {k: k for k in rows[0]}, "t.csv")


def test_currency_missing_values_duplicates_and_times():
    row = {
        "txn_id": "1",
        "posting_date": "2025-01-02 23:15:00",
        "gl_account": "6100.0",
        "amount": "10.00",
        "currency": "eur",
    }
    frame, report = gl(
        [
            row,
            row,
            row | {"txn_id": "2", "currency": "XXX"},
            row | {"txn_id": "3", "currency": None, "posting_date": "2025-01-03 00:00:00"},
            row | {"txn_id": "4", "amount": "ten"},
            {k: "  " for k in row},
        ]
    )
    assert dict(frame.schema) == SCHEMAS["gl_lines"] | cleaning.EXTRA_SCHEMA
    assert frame["txn_id"].to_list() == ["1", "1#2", "3"]
    assert frame["amount"].to_list() == [Decimal("10.80"), Decimal("10.80"), Decimal("10.00")]
    assert frame["currency"].unique().to_list() == ["USD"]
    assert frame["posting_time"].to_list() == [time(23, 15), time(23, 15), None]
    assert frame["gl_account"][0] == "6100"
    assert frame["is_exact_duplicate"].to_list() == [True, True, False]
    assert report["blank_rows_removed"] == 1
    assert report["unknown_currency"] == ["XXX"]
    assert report["converted_rows"] == 3  # the three "eur" rows
    assert report["exact_duplicate_rows"] == 1
    assert report["rows_dropped"] == 2  # unknown currency and unreadable amount
    assert report["unparseable"]["amount"] == {"count": 1, "examples": ["ten"]}


def test_amount_is_derived_from_debit_and_credit():
    base = {"txn_id": "1", "posting_date": "2025-01-02", "gl_account": "6100"}
    frame, _ = gl([base | {"debit": "5.00", "credit": None}])
    assert frame["amount"].to_list() == [Decimal("5.00")]


@pytest.mark.parametrize(
    ("kind", "file", "headers"),
    [
        ("gl_lines", "messy_gl.csv", GL_HEADERS),
        ("expenses", "messy_expenses.xlsx", EXPENSE_HEADERS),
    ],
)
def test_messy_samples_come_back_as_they_were(tmp_path, kind, file, headers):
    frames = generate()
    write_samples(frames, tmp_path, seed=42)
    mapping = {source: column for column, source in headers.items()}
    frame, report = cleaning.clean(read_table(tmp_path / file), kind, mapping, file)

    assert dict(frame.schema) == SCHEMAS[kind] | cleaning.EXTRA_SCHEMA
    assert report["unparseable"] == {} and report["rows_dropped"] == 0
    assert report["blank_rows_removed"] == 5 or file.endswith(".xlsx")  # xlsx drops them itself
    assert report["exact_duplicate_rows"] == 5

    # every value survives the round trip through the messy formats
    columns = list(headers)
    id_column = columns[0]
    original = frames[kind].filter(pl.col(id_column).is_in(frame[id_column].implode()))
    got = frame.filter(~pl.col(id_column).str.contains("#")).select(columns)
    assert got.sort(id_column).equals(original.select(columns).sort(id_column))


def test_repeated_ids_stay_unique_even_next_to_a_lookalike():
    raw = pl.DataFrame(
        {
            "txn_id": ["A", "A", "A#2"],
            "posting_date": ["2025-01-02"] * 3,
            "gl_account": ["6100"] * 3,
            "amount": ["5"] * 3,
        }
    )
    frame, report = cleaning.clean(raw, "gl_lines", {c: c for c in raw.columns}, "g.csv")
    assert frame["txn_id"].n_unique() == 3 and report["repeated_ids"] == 2
