"""Each rule on tiny hand-made data, then the catch rate of all of them on the synthetic company."""

from datetime import date, time, timedelta
from decimal import Decimal

import polars as pl
import pytest

from app.core.policy import get_policy
from app.services.detect import rule_report, rules_engine
from app.services.schema import SCHEMAS


def table(kind: str, rows: list[dict], **extra: pl.DataType) -> pl.DataFrame:
    """A canonical table; `extra` adds columns that enrichment would add (name=dtype)."""
    schema = SCHEMAS.get(kind, {}) | extra
    data = [{col: row.get(col) for col in schema} for row in rows]
    for row in data:
        if row.get("amount") is not None:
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


def test_r3_flags_a_claim_submitted_twice(tmp_path):
    expenses = table(
        "expenses",
        [
            claim("C1", 3, 42.5, "Chipotle"),
            claim("C2", 3, 42.5, "Chipotle"),  # duplicate
            claim("C3", 3, 42.5, "Chipotle", employee="E2"),  # colleague, same lunch
            claim("C4", 4, 42.5, "Chipotle"),  # next day
        ],
    )
    assert set(hits(tmp_path, "R3", expenses=expenses)) == {"C2"}


def test_r4_flags_a_second_hotel_on_the_same_night(tmp_path):
    expenses = table(
        "expenses",
        [
            claim("C1", 10, 189, "Hilton", "lodging"),
            claim("C2", 10, 160, "Marriott", "lodging"),  # second hotel
            claim("C3", 11, 189, "Hilton", "lodging"),  # next night, fine
            claim("C4", 10, 30, "Starbucks"),  # not lodging
            claim("C5", 10, 150, "Hyatt", "lodging", employee="E2"),
        ],
    )
    found = hits(tmp_path, "R4", expenses=expenses)
    assert set(found) == {"C2"}
    assert found["C2"]["details"]["matched_merchant"] == "Hilton"


def test_r5_flags_every_part_of_a_split_purchase(tmp_path):
    limit = get_policy().approval_limit
    gl = table(
        "gl_lines",
        [
            invoice("G1", 5, limit * 0.6, number="1"),
            invoice("G2", 5, limit * 0.6, number="2"),
            invoice("G3", 6, limit * 0.6, number="3"),  # alone that day
            invoice("G4", 7, limit * 0.3, vendor="V2", number="4"),
            invoice("G5", 7, limit * 0.3, vendor="V2", number="5"),  # total under the limit
            invoice("G6", 8, limit * 2, vendor="V3", number="6"),
            invoice("G7", 8, limit * 0.1, vendor="V3", number="7"),  # one part was approved
        ],
    )
    found = hits(tmp_path, "R5", gl_lines=gl)
    assert set(found) == {"G1", "G2"}
    assert found["G1"]["details"]["parts"] == 2


def test_r5_claims_flags_split_expense_claims(tmp_path):
    limit = get_policy().approval_limit
    expenses = table(
        "expenses",
        [
            claim("C1", 5, limit * 0.7, "Best Buy", "office_supplies"),
            claim("C2", 5, limit * 0.7, "Best Buy", "office_supplies"),
            claim("C3", 5, 20, "Starbucks"),
        ],
    )
    assert set(hits(tmp_path, "R5_claims", expenses=expenses)) == {"C1", "C2"}


def test_r6_flags_invoices_just_under_the_limit(tmp_path):
    limit = get_policy().approval_limit  # 5000, band starts 5% below
    gl = table(
        "gl_lines",
        [
            invoice("G1", 2, limit - 1),  # just below
            invoice("G2", 3, limit * 0.95),  # edge of the band
            invoice("G3", 4, limit * 0.94),  # below the band
            invoice("G4", 5, limit),  # at the limit: needed approval anyway
        ],
    )
    assert set(hits(tmp_path, "R6", gl_lines=gl)) == {"G1", "G2"}


def test_r7_flags_a_category_the_account_does_not_expect(tmp_path):
    rows = [
        claim("C1", 1, 300, "Marriott", "lodging") | {"gl_account": "6100", "cats": ["rideshare"]},
        claim("C2", 1, 300, "Marriott", "lodging") | {"gl_account": "6120", "cats": ["lodging"]},
        claim("C3", 1, 30, "Odd Shop", "unknown") | {"gl_account": "6120", "cats": ["lodging"]},
        claim("C4", 1, 30, "Netflix", "streaming") | {"gl_account": "6990", "cats": []},
    ]
    for row in rows:
        row["expected_categories"] = row.pop("cats")
    ex = table("expenses", rows, expected_categories=pl.List(pl.String))
    assert set(hits(tmp_path, "R7", expenses=ex)) == {"C1"}


def test_r8_flags_prohibited_categories(tmp_path):
    ex = table(
        "expenses",
        [
            claim("C1", 1, 15, "Netflix", "streaming"),
            claim("C2", 1, 80, "DraftKings", "gambling"),
            claim("C3", 1, 40, "Starbucks", "meals"),
            claim("C4", 1, 40, "Odd Shop", None),
        ],
    )
    assert set(hits(tmp_path, "R8", expenses=ex)) == {"C1", "C2"}


def test_r9_flags_weekend_holiday_and_night_postings(tmp_path):
    def at(txn_id, day, hour, month=3):
        row = invoice(txn_id, 1, 900, number=txn_id)
        return row | {"posting_date": date(2025, month, day), "posting_time": time(hour, 15)}

    gl = table(
        "gl_lines",
        [
            at("G1", 4, 10),  # Tuesday, office hours
            at("G2", 8, 10),  # Saturday
            at("G3", 4, 4, month=7),  # 4 July, a holiday (and 4am)
            at("G4", 5, 23),  # Wednesday, 11pm
            at("G5", 5, 5),  # Wednesday, 5am
            at("G6", 5, 21),  # Wednesday, 9pm: still open
        ],
    )
    found = hits(tmp_path, "R9", gl_lines=gl)
    assert set(found) == {"G2", "G3", "G4", "G5"}
    assert found["G3"]["details"]["reason"] == "holiday"
    assert found["G2"]["details"]["reason"] == "weekend"


def test_r10_flags_reversals_with_no_original(tmp_path):
    rows = [
        invoice("G1", 1, 700),
        invoice("G2", 5, -700),  # reverses G1
        invoice("G3", 6, -450, number="INV-9"),  # nothing to reverse
        invoice("G4", 6, 450, account="2000", number="INV-9"),  # its AP side is positive
        invoice("G5", 7, -50, account="2000"),  # AP lines are not reversals
    ]
    for row in rows:
        row["account_type"] = "liability" if row["gl_account"] == "2000" else "expense"
    gl = table("gl_lines", rows, account_type=pl.String)
    found = hits(tmp_path, "R10", gl_lines=gl)
    assert set(found) == {"G3"}
    assert found["G3"]["exposure"] == Decimal("450.00")


def test_r10_ignores_an_original_outside_the_window(tmp_path):
    rows = [invoice("G1", 1, 700), invoice("G2", 1, -700) | {"posting_date": date(2025, 6, 1)}]
    for row in rows:
        row["account_type"] = "expense"
    gl = table("gl_lines", rows, account_type=pl.String)
    assert set(hits(tmp_path, "R10", gl_lines=gl)) == {"G2"}


def test_r11_flags_days_over_the_mileage_cap(tmp_path):
    cap = get_policy().mileage_daily_cap_km  # 400

    def trip(claim_id, km, day=1, employee="E1"):
        row = claim(claim_id, day, km, "Mileage", "mileage", employee=employee)
        return row | {"mileage_km": float(km)}

    ex = table(
        "expenses",
        [
            trip("C1", cap + 100),  # one long day
            trip("C2", 250, day=2),  # two trips that add up past the cap
            trip("C3", 250, day=2),
            trip("C4", 300, day=2, employee="E2"),
        ],
    )
    found = hits(tmp_path, "R11", expenses=ex)
    assert set(found) == {"C1", "C2", "C3"}
    assert found["C1"]["exposure"] == Decimal("100.00")  # the part above the cap


def test_r12_flags_payments_to_a_vendor_that_is_an_employee(tmp_path):
    vendors = table(
        "vendors",
        [
            {"vendor_id": "V1", "name": "Apex", "bank_account_hash": "b-emp"},
            {"vendor_id": "V2", "name": "Bolt", "address": "12 Oak St, Austin "},
            {"vendor_id": "V3", "name": "Crane", "address": "99 Elm St", "bank_account_hash": "b3"},
        ],
    )
    employees = table(
        "employees",
        [
            {"employee_id": "E1", "name": "Ann", "bank_account_hash": "b-emp"},
            {"employee_id": "E2", "name": "Bob", "address": "12 OAK ST, AUSTIN"},
        ],
    )
    gl = table(
        "gl_lines",
        [
            invoice("G1", 1, 900, vendor="V1"),
            invoice("G2", 1, 900, vendor="V2"),
            invoice("G3", 1, 900, vendor="V3"),
            invoice("G4", 2, -900, vendor="V1", account="2000"),
        ],
    )
    found = hits(tmp_path, "R12", gl_lines=gl, vendors=vendors, employees=employees)
    assert set(found) == {"G1", "G2"}
    assert found["G1"]["details"]["matched_on"] == "bank account"
    assert found["G2"]["details"]["employee_id"] == "E2"


def test_r13_flags_a_big_payment_to_a_new_vendor(tmp_path):
    rows = [invoice(f"G{i}", 1 + i % 20, 500 + i, vendor=f"V{i}") for i in range(40)]
    for row in rows:
        row["vendor_age_days"] = 400
    rows += [
        invoice("N1", 10, 40000, vendor="NEW") | {"vendor_age_days": 5},  # new and big
        invoice("N2", 11, 520, vendor="NEW") | {"vendor_age_days": 6},  # new, ordinary amount
        invoice("O1", 12, 40000, vendor="OLD") | {"vendor_age_days": 400},  # big, old vendor
    ]
    gl = table("gl_lines", rows, vendor_age_days=pl.Int64)
    assert set(hits(tmp_path, "R13", gl_lines=gl)) == {"N1"}


def test_r14_flags_self_approved_entries(tmp_path):
    gl = table(
        "gl_lines",
        [
            invoice("G1", 1, 900) | {"created_by": "EMP-1", "approved_by": "emp-1 "},
            invoice("G2", 1, 900) | {"created_by": "EMP-1", "approved_by": "EMP-2"},
            invoice("G3", 1, 900) | {"created_by": "EMP-1", "approved_by": None},
        ],
    )
    assert set(hits(tmp_path, "R14", gl_lines=gl)) == {"G1"}


def test_r15_flags_late_claims(tmp_path):
    days = get_policy().late_submit_days

    def submitted(claim_id, after):
        row = claim(claim_id, 1, 40, "Starbucks")
        return row | {"submit_date": date(2025, 3, 1) + timedelta(days=after)}

    ex = table("expenses", [submitted("C1", days + 1), submitted("C2", days), submitted("C3", 3)])
    found = hits(tmp_path, "R15", expenses=ex)
    assert set(found) == {"C1"}
    assert found["C1"]["details"]["days_late"] == days + 1


@pytest.fixture(scope="module")
def synthetic(tmp_path_factory):
    return rule_report.synthetic_run(tmp_path_factory.mktemp("synthetic"))


RULES = [f"R{n}" for n in range(1, 16)]


@pytest.mark.parametrize("rule", RULES)
def test_catch_rate_on_synthetic_labels(synthetic, rule):
    labels, found, summary = synthetic
    row = next(r for r in rule_report.score(labels, found, summary) if r["rule"] == rule)
    assert row["status"] == "ok", row
    assert row["catch_rate"] > 0.9, row
    # anything else it flags must at least be a planted anomaly of some kind
    assert row["false_alarms"] <= max(1, row["flagged"] // 10), row


def test_score_counts_catches_and_false_alarms():
    labels = pl.DataFrame(
        {
            "txn_id": ["A", "B", "C"],
            "anomaly_type": ["R1", "R1", "R2"],
            "exposure_amount": [1, 1, 1],
        }
    )
    found = {"R1": [{"txn_id": "A"}, {"txn_id": "C"}, {"txn_id": "Z"}]}
    summary = {"R1": {"hits": 3}, "R2": {"skipped": "missing gl_lines.vendor_id"}}
    r1, r2 = rule_report.score(labels, found, summary)
    assert (r1["planted"], r1["caught"], r1["catch_rate"]) == (2, 1, 0.5)
    assert (r1["flagged"], r1["false_alarms"]) == (3, 1)  # C is another rule's anomaly, Z is clean
    assert (r2["catch_rate"], r2["status"]) == (0.0, "missing gl_lines.vendor_id")
