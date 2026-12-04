"""R1-R5 on tiny hand-made data, then their catch rate on the synthetic company."""

from datetime import date
from decimal import Decimal

import polars as pl

from app.core.policy import get_policy
from app.services.detect import rules_engine
from app.services.schema import SCHEMAS


def table(kind: str, rows: list[dict]) -> pl.DataFrame:
    schema = SCHEMAS[kind]
    data = [{col: row.get(col) for col in schema} for row in rows]
    for row in data:
        if row["amount"] is not None:
            row["amount"] = Decimal(str(row["amount"]))
    return pl.DataFrame(data, schema=schema)


def hits(tmp_path, only: str, **frames: pl.DataFrame) -> dict[str, dict]:
    for kind, frame in frames.items():
        frame.write_parquet(tmp_path / f"{kind}.parquet")
    rules = [r for r in rules_engine.load_rules() if r.name == only]
    found, summary = rules_engine.evaluate(tmp_path, rules, get_policy())
    assert "error" not in summary[only], summary
    return {h["txn_id"]: h for h in found.get(only, [])}


def invoice(txn_id, day, amount, vendor="V1", number="INV-100", name="Apex LLC", account="6500"):
    return {
        "txn_id": txn_id,
        "posting_date": date(2025, 3, day),
        "gl_account": account,
        "amount": amount,
        "vendor_id": vendor,
        "vendor_name": name,
        "invoice_number": number,
    }


def claim(claim_id, day, amount, merchant, category="meals", employee="E1"):
    return {
        "claim_id": claim_id,
        "employee_id": employee,
        "expense_date": date(2025, 3, day),
        "merchant_raw": merchant.upper(),
        "merchant_clean": merchant,
        "merchant_category": category,
        "amount": amount,
    }


def test_r1_flags_the_later_exact_duplicate(tmp_path):
    gl = table(
        "gl_lines",
        [
            invoice("G1", 1, 1200),
            invoice("G1-ap", 1, -1200, account="2000"),
            invoice("G2", 20, 1200),  # duplicate
            invoice("G2-ap", 20, -1200, account="2000"),
            invoice("G3", 21, 1200, number="INV-101"),  # new invoice, same amount
            invoice("G4", 22, 1200, vendor="V2"),  # same number, other vendor
            # INV-200 posted, reversed (its AP line is positive), then posted again
            invoice("G5", 2, 800, number="INV-200"),
            invoice("G5-ap", 2, -800, number="INV-200", account="2000"),
            invoice("G6", 3, -800, number="INV-200"),
            invoice("G6-ap", 3, 800, number="INV-200", account="2000"),
            invoice("G7", 4, 800, number="INV-200"),
        ],
    )
    found = hits(tmp_path, "R1", gl_lines=gl)
    assert set(found) == {"G2"}
    assert found["G2"]["details"]["matched_txn_id"] == "G1"
    assert found["G2"]["exposure"] == Decimal("1200.00")


def test_r2_matches_reformatted_invoice_numbers_inside_the_window(tmp_path):
    gl = table(
        "gl_lines",
        [
            invoice("G1", 1, 980),
            invoice("G2", 15, 980, number="inv100"),  # same invoice, retyped
            invoice("G3", 2, 450, vendor="V7", number="A-9", name="Northgate Partners"),
            # different vendor id, but the name is a near match
            invoice("G4", 9, 450, vendor="V8", number="A9", name="Northgate Partners Inc"),
            invoice("G5", 3, 300, number="B-1"),
            invoice("G6", 1, 300, vendor="V1", number="B1").copy()
            | {"posting_date": date(2025, 5, 30)},  # outside 30 days
            invoice("G7", 4, 700, vendor="V3", number="C-1", name="Apex"),
            invoice("G8", 5, 700, vendor="V4", number="C1", name="Granite"),  # unrelated vendor
        ],
    )
    found = hits(tmp_path, "R2", gl_lines=gl)
    assert set(found) == {"G2", "G4"}
    assert found["G2"]["details"]["matched_invoice_number"] == "INV-100"
