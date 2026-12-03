"""The generator is the ground truth for every detector, so check it both ways:
planted rows really break their rule, and unplanted rows really do not."""

import csv
from datetime import timedelta

import pytest
from polars.testing import assert_frame_equal

from app.core.policy import get_policy
from app.data_gen.export import BLANK_ROWS, write_samples
from app.data_gen.generate import generate, self_check
from app.data_gen.ledger import is_workday
from app.services.schema import SCHEMAS


@pytest.fixture(scope="module")
def frames():
    return generate()


@pytest.fixture(scope="module")
def planted(frames):
    labels = frames["labels"]
    return {
        kind: set(labels.filter(labels["anomaly_type"] == kind)["txn_id"])
        for kind in labels["anomaly_type"].unique()
    }


@pytest.fixture(scope="module")
def invoices(frames):
    """Expense-side GL lines for vendor invoices."""
    rows = frames["gl_lines"].iter_rows(named=True)
    return [r for r in rows if r["vendor_id"] and r["txn_id"].endswith("-1") and r["amount"] > 0]


def test_frames_are_canonical_and_pass_self_check(frames):
    for name, schema in SCHEMAS.items():
        assert dict(frames[name].schema) == schema
    assert 75 <= frames["coa"].height <= 85
    assert frames["vendors"].height == 200
    assert 0.005 <= self_check(frames) <= 0.02


def test_same_seed_same_data(frames):
    again = generate()
    for name, frame in frames.items():
        assert_frame_equal(frame, again[name])


def test_other_sizes_still_pass_and_bad_sizes_are_refused():
    for employees, months in ((25, 12), (100, 6), (100, 36)):
        self_check(generate(employees, months, seed=7))
    with pytest.raises(ValueError):
        generate(employees=5)


def test_self_check_catches_an_unbalanced_journal(frames):
    broken = frames | {"gl_lines": frames["gl_lines"].slice(1)}
    with pytest.raises(ValueError, match="balance"):
        self_check(broken)


def test_duplicate_payments(invoices, planted):
    seen: dict[tuple, list] = {}
    for row in invoices:
        key = (row["vendor_id"], row["amount"], row["invoice_number"].replace("-", ""))
        seen.setdefault(key, []).append(row)
    repeated = [rows for rows in seen.values() if len(rows) > 1]
    flagged = {max(rows, key=lambda r: r["posting_date"])["txn_id"] for rows in repeated}
    assert flagged == planted["R1"] | planted["R2"]


def test_split_and_burst_days_are_the_only_repeat_billing(invoices, planted):
    days: dict[tuple, list] = {}
    for row in invoices:
        days.setdefault((row["vendor_id"], row["posting_date"]), []).append(row)
    limit = get_policy().approval_limit
    split, other = set(), set()
    for rows in days.values():
        if len(rows) > 1 and all(r["amount"] < limit for r in rows):
            target = split if sum(r["amount"] for r in rows) > limit else other
            target.update(r["txn_id"] for r in rows)
    assert split == planted["R5"]
    assert other <= planted["STAT_FREQ_BURST"] | planted["R9"]


def test_gl_rules(frames, invoices, planted):
    policy = get_policy()
    start, end = policy.business_hours
    floor = policy.approval_limit * (1 - policy.just_below_pct)
    self_approved = {r["txn_id"] for r in invoices if r["created_by"] == r["approved_by"]}
    off_hours = {
        r["txn_id"]
        for r in invoices
        if not is_workday(r["posting_date"]) or not start <= r["posting_time"].hour < end
    }
    just_below = {r["txn_id"] for r in invoices if floor <= r["amount"] < policy.approval_limit}
    assert self_approved == planted["R14"]
    assert off_hours == planted["R9"]
    assert planted["R6"] <= just_below <= planted["R6"] | planted["R5"]


def test_reversals(frames, planted):
    lines = [
        r
        for r in frames["gl_lines"].iter_rows(named=True)
        if r["txn_id"].endswith("-1") and r["vendor_id"]
    ]
    originals = {(r["vendor_id"], r["amount"]) for r in lines if r["amount"] > 0}
    unmatched = {
        r["txn_id"]
        for r in lines
        if r["amount"] < 0 and (r["vendor_id"], -r["amount"]) not in originals
    }
    assert unmatched == planted["R10"]


def test_vendor_rules(frames, invoices, planted):
    people = frames["employees"]
    homes, banks = set(people["address"]), set(people["bank_account_hash"])
    vendors = {v["vendor_id"]: v for v in frames["vendors"].iter_rows(named=True)}
    ghosts = {
        r["txn_id"]
        for r in invoices
        if vendors[r["vendor_id"]]["address"] in homes
        or vendors[r["vendor_id"]]["bank_account_hash"] in banks
    }
    window = timedelta(days=get_policy().new_vendor_days)
    brand_new = {
        r["txn_id"]
        for r in invoices
        if r["posting_date"] - vendors[r["vendor_id"]]["created_date"] < window
    }
    assert ghosts == planted["R12"]
    assert brand_new == planted["R13"]


def test_expense_rules(frames, planted):
    policy = get_policy()
    claims = list(frames["expenses"].iter_rows(named=True))
    expected = dict(frames["coa"].select("gl_account", "expected_categories").iter_rows())

    def ids(test):
        return {c["claim_id"] for c in claims if test(c)}

    assert ids(lambda c: c["merchant_category"] in policy.prohibited_categories) == planted["R8"]
    assert ids(lambda c: (c["mileage_km"] or 0) > policy.mileage_daily_cap_km) == planted["R11"]
    assert (
        ids(lambda c: (c["submit_date"] - c["expense_date"]).days > policy.late_submit_days)
        == planted["R15"]
    )
    assert (
        ids(
            lambda c: (
                expected[c["gl_account"]]
                and c["merchant_category"] not in expected[c["gl_account"]]
            )
        )
        == planted["R7"]
    )

    copies: dict[tuple, int] = {}
    nights: dict[tuple, set] = {}
    for c in claims:
        key = (c["employee_id"], c["merchant_clean"], c["amount"], c["expense_date"])
        copies[key] = copies.get(key, 0) + 1
        if c["merchant_category"] == "lodging":
            night = (c["employee_id"], c["expense_date"])
            nights.setdefault(night, set()).add(c["merchant_clean"])
    assert sum(n - 1 for n in copies.values()) == len(planted["R3"])
    assert sum(len(m) > 1 for m in nights.values()) == len(planted["R4"])


def test_messy_samples(frames, tmp_path):
    write_samples(frames, tmp_path, seed=42)
    with (tmp_path / "messy_gl.csv").open(newline="", encoding="utf-8") as handle:
        header, *rows = csv.reader(handle)
    assert "Posting Dt" in header and "Amt" in header
    assert sum(not any(row) for row in rows) == BLANK_ROWS
    filled = [tuple(row) for row in rows if any(row)]
    assert len(filled) > len(set(filled))  # exact duplicate rows
    assert any("$" in row[header.index("Amt")] for row in filled)
    assert any("/" in row[header.index("Posting Dt")] for row in filled)
    assert (tmp_path / "messy_expenses.xlsx").read_bytes()[:2] == b"PK"
