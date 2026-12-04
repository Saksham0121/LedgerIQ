from datetime import date

import polars as pl
import pytest

from app.services.enrich import enrich, normalize_merchant

CASES = [
    ("SQ *STARBUCKS #482", "Starbucks", "meals"),
    ("PAYPAL *HOLIDAYINN", "Holiday Inn", "lodging"),
    ("TST* SHAKE SHACK", "Shake Shack", "meals"),
    ("MARRIOTT AUS 0042", "Marriott", "lodging"),
    ("AMERICANAIRLINES.COM", "American Airlines", "airline"),
    ("UBER   ", "Uber", "rideshare"),
    ("uber *trip help.uber.com", "Uber", "rideshare"),
    ("Chick-fil-A #01234", "Chick-fil-A", "meals"),
    ("HERTZ RENT-A-CAR 0007", "Hertz", "car_rental"),
    ("STARBUKS", "Starbucks", "meals"),
    ("BP BOS 0091", "BP", "fuel"),
    ("NETFLIX.COM", "Netflix", "streaming"),
    ("SPOTHERO 2231", "SpotHero", "parking"),
    ("ACME WIDGETS LTD", "Acme Widgets Ltd", "unknown"),
    ("", None, "unknown"),
]


@pytest.mark.parametrize(("raw", "name", "category"), CASES)
def test_normalize_merchant(raw, name, category):
    assert normalize_merchant(raw) == (name, category)


def test_enrich_fills_gaps_and_joins_reference_tables():
    expenses = pl.DataFrame(
        {
            "claim_id": ["E1", "E2", "E3"],
            "employee_id": ["U1", "U1", "U2"],
            "gl_account": ["6140", "6140", "6120"],
            "merchant_raw": ["SQ *ACME TOOLS #1", "Acme Tools", "HILTON BOS"],
            "merchant_clean": [None, None, "Hilton Garden"],
            "merchant_category": [None, None, None],
        }
    )
    gl = pl.DataFrame(
        {
            "txn_id": ["G1"],
            "posting_date": [date(2025, 3, 11)],
            "gl_account": ["6140"],
            "gl_account_name": [None],
            "vendor_id": ["V1"],
        },
        schema_overrides={"gl_account_name": pl.String},
    )
    coa = pl.DataFrame(
        {
            "gl_account": ["6140", "6120"],
            "name": ["Meals", "Lodging"],
            "type": ["expense", "expense"],
            "expected_categories": [["meals"], ["lodging"]],
        }
    )
    employees = pl.DataFrame({"employee_id": ["U1", "U2"], "manager_id": ["M1", None]})
    vendors = pl.DataFrame({"vendor_id": ["V1"], "created_date": [date(2025, 3, 1)]})

    out = enrich(
        {
            "expenses": expenses,
            "gl_lines": gl,
            "coa": coa,
            "employees": employees,
            "vendors": vendors,
        }
    )
    ex = out["expenses"].sort("claim_id")
    # both spellings of the unknown merchant end up as one name
    assert ex["merchant_clean"].to_list() == ["Acme Tools", "Acme Tools", "Hilton Garden"]
    assert ex["merchant_category"].to_list() == ["unknown", "unknown", "lodging"]
    assert ex["manager_id"].to_list() == ["M1", "M1", None]
    assert ex["expected_categories"].to_list() == [["meals"], ["meals"], ["lodging"]]
    row = out["gl_lines"].row(0, named=True)
    assert row["gl_account_name"] == "Meals"
    assert row["account_type"] == "expense"
    assert row["vendor_age_days"] == 10


def test_enrich_without_reference_tables_only_cleans_merchants():
    expenses = pl.DataFrame(
        {"merchant_raw": ["TST* CAVA"], "merchant_clean": [None], "merchant_category": [None]},
        schema={
            "merchant_raw": pl.String,
            "merchant_clean": pl.String,
            "merchant_category": pl.String,
        },
    )
    out = enrich({"expenses": expenses})
    assert out["expenses"].row(0) == ("TST* CAVA", "Cava", "meals")
