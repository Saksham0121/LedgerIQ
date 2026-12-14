from datetime import date
from decimal import Decimal

import polars as pl
import pytest
from sqlalchemy import select

from app.core.policy import get_policy
from app.models import Dataset, FindingRaw, Rule
from app.services.detect import rules_engine
from app.services.detect.rules_engine import RuleFileError

HEADER = """-- name: T1
-- title: Big lines
-- description: Lines over the approval limit
-- severity: low
-- requires: [gl_lines.amount]
-- exposure_expr: amount - $approval_limit
"""


def write_rule(folder, name, text):
    path = folder / name
    path.write_text(text)
    return path


@pytest.fixture
def data(tmp_path):
    folder = tmp_path / "data"
    folder.mkdir()
    pl.DataFrame(
        {
            "txn_id": ["A", "B"],
            "posting_date": [date(2025, 1, 1)] * 2,
            "gl_account": ["6000"] * 2,
            "amount": [Decimal("7000.00"), Decimal("10.00")],
            "vendor_id": [None, None],
            "invoice_number": [None, None],
        },
        schema_overrides={"vendor_id": pl.String, "invoice_number": pl.String},
    ).write_parquet(folder / "gl_lines.parquet")
    return folder


def test_rule_runs_with_policy_bound_as_a_parameter(tmp_path, data):
    rule = rules_engine.parse(
        write_rule(
            tmp_path,
            "t1.sql",
            HEADER + "SELECT txn_id, amount FROM gl_lines WHERE amount > $approval_limit;",
        )
    )
    hits, summary = rules_engine.evaluate(data, [rule], get_policy())
    assert summary["T1"]["hits"] == 1
    assert hits["T1"][0]["txn_id"] == "A"
    assert hits["T1"][0]["exposure"] == Decimal("7000.00") - Decimal(
        str(get_policy().approval_limit)
    )


def test_missing_columns_skip_the_rule_and_a_broken_rule_does_not_stop_the_rest(tmp_path, data):
    needs_vendor = rules_engine.parse(
        write_rule(
            tmp_path,
            "a.sql",
            HEADER.replace("T1", "A1").replace("[gl_lines.amount]", "[gl_lines.vendor_id]")
            + "SELECT txn_id, amount FROM gl_lines",
        )
    )
    needs_claims = rules_engine.parse(
        write_rule(
            tmp_path,
            "b.sql",
            HEADER.replace("T1", "B1").replace("[gl_lines.amount]", "[expenses.amount]")
            + "SELECT claim_id AS txn_id FROM expenses",
        )
    )
    broken = rules_engine.parse(
        write_rule(
            tmp_path, "c.sql", HEADER.replace("T1", "C1") + "SELECT nope, amount FROM gl_lines"
        )
    )
    no_txn = rules_engine.parse(
        write_rule(tmp_path, "d.sql", HEADER.replace("T1", "D1") + "SELECT amount FROM gl_lines")
    )
    fine = rules_engine.parse(
        write_rule(tmp_path, "e.sql", HEADER + "SELECT txn_id, amount FROM gl_lines")
    )

    hits, summary = rules_engine.evaluate(
        data, [needs_vendor, needs_claims, broken, no_txn, fine], get_policy()
    )
    assert summary["A1"] == {"skipped": "missing gl_lines.vendor_id"}  # column exists but is empty
    assert summary["B1"] == {"skipped": "missing expenses.amount"}  # no expenses file at all
    assert "error" in summary["C1"]
    assert "txn_id" in summary["D1"]["error"]
    assert summary["T1"]["hits"] == 2


@pytest.mark.parametrize(
    ("header", "message"),
    [
        (HEADER.replace("-- severity: low\n", ""), "header needs exactly"),
        (HEADER.replace("severity: low", "severity: urgent"), "severity must be"),
        (HEADER.replace("[gl_lines.amount]", "[amount]"), "table.column"),
        (HEADER.replace("[gl_lines.amount]", "[ledger.amount]"), "table.column"),
        (HEADER + "-- extra: 1\n", "header needs exactly"),
    ],
)
def test_bad_headers_are_rejected(tmp_path, header, message):
    with pytest.raises(RuleFileError, match=message):
        rules_engine.parse(write_rule(tmp_path, "x.sql", header + "SELECT 1 AS txn_id"))


def test_unknown_policy_value_is_an_error(tmp_path, data):
    rule = rules_engine.parse(
        write_rule(
            tmp_path,
            "t.sql",
            HEADER.replace("$approval_limit", "0")
            + "SELECT txn_id, amount FROM gl_lines WHERE amount > $no_such_value",
        )
    )
    _, summary = rules_engine.evaluate(data, [rule], get_policy())
    assert "$no_such_value" in summary["T1"]["error"]


def test_shipped_rule_files_parse():
    names = [r.name for r in rules_engine.load_rules()]
    assert {"R1", "R2", "R3", "R4", "R5", "R5_claims"} <= set(names)


def test_run_syncs_rules_and_replaces_findings(db, data):
    dataset = Dataset(name="t", status="ready", parquet_path=str(data))
    db.add(dataset)
    db.commit()
    db.add(Rule(name="R4", file_path="old.sql", severity="low", requires=[], enabled=False))
    db.commit()

    summary = rules_engine.run(db, dataset)
    rules = {r.name: r for r in db.scalars(select(Rule))}
    assert rules["R1"].file_path == "rules/r01_duplicate_payment_exact.sql"
    assert rules["R4"].severity == "medium" and rules["R4"].enabled is False  # admin's choice kept
    assert "R4" not in summary
    assert summary["R3"] == {
        "skipped": "missing expenses.employee_id, expenses.expense_date, expenses.merchant_raw"
    }

    db.add(
        FindingRaw(
            dataset_id=dataset.id,
            txn_id="OLD",
            detector="rule",
            detector_name="R1",
            score=1,
            severity="high",
            exposure=Decimal(1),
            details={},
        )
    )
    db.add(
        FindingRaw(
            dataset_id=dataset.id,
            txn_id="ML",
            detector="ml",
            detector_name="iforest",
            score=0.7,
            severity="low",
            exposure=Decimal(1),
            details={},
        )
    )
    db.commit()
    rules_engine.run(db, dataset)
    left = db.scalars(select(FindingRaw.txn_id)).all()
    assert left == ["ML"]  # old rule findings replaced, other detectors untouched


def test_a_rule_that_never_ends_is_stopped(tmp_path, data, monkeypatch):
    monkeypatch.setattr(rules_engine, "RULE_SECONDS", 0.2)
    endless = (
        "SELECT count(*)::VARCHAR AS txn_id, 1 AS amount FROM range(100000) a, range(100000) b "
        "WHERE (a.range * b.range) % 7 = 3"
    )
    rule = rules_engine.parse(write_rule(tmp_path, "t1.sql", HEADER + endless))
    _, summary = rules_engine.evaluate(data, [rule], get_policy())
    assert "INTERRUPT" in summary["T1"]["error"]
