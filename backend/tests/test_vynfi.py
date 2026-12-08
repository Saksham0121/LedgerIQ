"""The VynFi benchmark mapping, on a three-line stand-in for the real files."""

from datetime import date, datetime
from decimal import Decimal

import polars as pl

from app.benchmarks import vynfi


def test_vynfi_lines_map_to_canonical_gl_and_labels(tmp_path):
    pl.DataFrame(
        {
            "document_id": ["D1", "D1", "D2"],
            "line_number": [1, 2, 1],
            "posting_date": [datetime(2024, 1, 9)] * 3,
            "company_code": [1000] * 3,
            "business_unit": ["BU1"] * 3,
            "cost_center": ["CC1"] * 3,
            "gl_account": [6000, 1000, 6000],
            "account_description": ["Travel", "Cash", "Travel"],
            "debit_amount": [125.5, None, 80.0],
            "credit_amount": [None, 125.5, None],
            "currency": ["USD"] * 3,
            "trading_partner": [None, None, "V9"],
            "line_text": ["taxi", "taxi", "hotel"],
            "created_by": ["U1"] * 3,
            "reference": ["R1", "R1", "R2"],
            "source_system": ["SAP"] * 3,
            "is_anomaly": [False, False, True],
            "is_fraud": [False, False, False],
            "fraud_type": [None, None, None],
            "anomaly_type": [None, None, "LatePosting"],
        }
    ).write_parquet(tmp_path / "train-00000-of-00001.parquet")
    pl.DataFrame(
        {
            "account_number": ["6000", "1000"],
            "short_description": ["Travel", "Cash"],
            "account_type": ["expense", "asset"],
        }
    ).write_parquet(tmp_path / "chart_of_accounts.parquet")

    frames, rows = vynfi.load(tmp_path)
    gl = frames["gl_lines"].sort("txn_id")
    assert rows == 3
    assert gl["txn_id"].to_list() == ["D1-1", "D1-2", "D2-1"]
    assert gl["amount"].to_list() == [Decimal("125.50"), Decimal("-125.50"), Decimal("80.00")]
    assert gl["posting_date"][0] == date(2024, 1, 9)
    assert gl["vendor_id"].to_list() == [None, None, "V9"]
    assert frames["coa"]["type"].to_list() == ["expense", "asset"]
    labels = frames["labels"]
    assert labels.rows() == [("D2-1", "LatePosting", Decimal("80.00"))]
