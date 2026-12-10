"""Risk score, case grouping, suppressions and detector weights."""

import math
from datetime import date
from decimal import Decimal

import polars as pl
import pytest
from sqlalchemy import select

from app.models import Case, Dataset, DetectorWeight, Finding, FindingRaw, Suppression
from app.services import consolidate


def raw(rows: list[tuple]) -> pl.DataFrame:
    return pl.DataFrame(
        rows,
        schema={
            "txn_id": pl.String,
            "detector_name": pl.String,
            "score": pl.Float64,
            "severity": pl.String,
            "exposure": pl.Float64,
        },
        orient="row",
    )


def test_risk_is_weighted_sum_times_severity_times_log_dollars():
    found = consolidate.score(
        raw([("T", "a", 1.0, "low", 90.0), ("T", "b", 0.5, "high", 40.0)]), {"a": 1.0, "b": 0.4}
    )
    row = found.row(0, named=True)
    # (1.0 x 1.0 + 0.4 x 0.5) x high (2.0) x log10(max exposure 90 + 10)
    assert row["risk_score"] == pytest.approx(1.2 * 2.0 * math.log10(100))
    assert row["exposure"] == 90.0  # the same dollars are not counted twice
    assert row["detectors"] == ["a", "b"] and row["pattern"] == "a"


def test_bigger_dollars_and_stronger_detectors_rank_higher():
    found = consolidate.score(
        raw(
            [
                ("SMALL", "rule", 1.0, "high", 50.0),
                ("BIG", "rule", 1.0, "high", 50_000.0),
                ("WEAK", "ml", 1.0, "high", 50_000.0),
            ]
        ),
        {"rule": 1.0, "ml": 0.4},
    ).sort("risk_score", descending=True)
    assert found["txn_id"].to_list() == ["BIG", "WEAK", "SMALL"]


def findings_frame(rows: list[tuple]) -> pl.DataFrame:
    rows = [r if len(r) == 8 else (*r, "low", "Ops") for r in rows]  # default severity, dept
    return pl.DataFrame(
        rows,
        schema={
            "txn_id": pl.String,
            "pattern": pl.String,
            "entity": pl.String,
            "day": pl.Date,
            "risk_score": pl.Float64,
            "exposure": pl.Float64,
            "severity": pl.String,
            "department": pl.String,
        },
        orient="row",
    )


def test_cases_group_entity_pattern_and_week_with_a_bonus_per_extra_finding():
    monday, wednesday, next_week = date(2025, 3, 3), date(2025, 3, 5), date(2025, 3, 10)
    findings, cases = consolidate.group(
        findings_frame(
            [
                ("A", "R3", "E1", monday, 10.0, 100.0, "high", "Sales"),
                ("B", "R3", "E1", wednesday, 6.0, 50.0, "low", "Sales"),
                ("C", "R3", "E1", next_week, 4.0, 10.0),  # another week
                ("D", "R8", "E1", monday, 3.0, 10.0),  # another pattern
                ("E", "benford", "V9", monday, 1.0, 5.0),  # entity-wide: weeks don't split it
                ("F", "benford", "V9", next_week, 1.0, 5.0),
            ]
        )
    )
    case_of = dict(zip(findings["txn_id"], findings["case_no"], strict=True))
    assert case_of["A"] == case_of["B"] != case_of["C"]
    assert case_of["D"] not in (case_of["A"], case_of["C"])
    assert case_of["E"] == case_of["F"]
    top = cases.row(0, named=True)
    assert (top["pattern"], top["count"], top["exposure"]) == ("R3", 2, 150.0)
    assert top["risk_score"] == pytest.approx(10.0 * 1.1)  # best + 10% for one extra finding
    assert (top["severity"], top["department"]) == ("high", "Sales")  # the worst, the commonest


def test_case_bonus_is_capped():
    rows = [(f"T{i}", "R9", "V1", date(2025, 3, 3), 1.0, 1.0) for i in range(20)]
    _, cases = consolidate.group(findings_frame(rows))
    assert cases["risk_score"].to_list() == [pytest.approx(1.5)]


@pytest.fixture
def ledger(tmp_path):
    pl.DataFrame(
        {
            "txn_id": ["G1", "G2", "G3"],
            "vendor_id": ["V1", "V1", None],
            "created_by": ["U1", "U1", "U2"],
            "posting_date": [date(2025, 3, 3)] * 3,
        }
    ).write_parquet(tmp_path / "gl_lines.parquet")
    return tmp_path


def add_raw(db, dataset, txn_id, name, score=1.0, severity="high", exposure="100"):
    db.add(
        FindingRaw(
            dataset_id=dataset.id,
            txn_id=txn_id,
            detector="rule",
            detector_name=name,
            score=score,
            severity=severity,
            exposure=Decimal(exposure),
            details={},
        )
    )


def test_run_builds_findings_and_cases_and_applies_suppressions(db, ledger):
    dataset = Dataset(name="t", status="ready", parquet_path=str(ledger))
    db.add(dataset)
    db.add(Suppression(entity="V1", pattern="round_amount"))
    db.add(DetectorWeight(detector_name="R1", weight=0.25))  # tuned by an admin: kept
    db.commit()
    add_raw(db, dataset, "G1", "R1")
    add_raw(db, dataset, "G2", "R1", exposure="300")
    add_raw(db, dataset, "G2", "round_amount", severity="low")  # suppressed for V1
    add_raw(db, dataset, "G3", "R9", severity="low", exposure="50")  # no vendor: its creator
    db.commit()

    summary = consolidate.run(db, dataset)
    assert summary == {"raw": 4, "suppressed": 1, "findings": 3, "cases": 2}
    findings = {f.txn_id: f for f in db.scalars(select(Finding))}
    assert findings["G2"].detectors == ["R1"]
    assert findings["G1"].case_id == findings["G2"].case_id
    cases = {c.entity: c for c in db.scalars(select(Case))}
    assert cases["V1"].pattern == "R1" and cases["V1"].exposure == Decimal("400.00")
    assert cases["U2"].pattern == "R9"
    weights = {w.detector_name: w.weight for w in db.scalars(select(DetectorWeight))}
    assert weights["R1"] == 0.25 and weights["R9"] == 0.5  # R9 seeded from weights.yaml

    assert consolidate.run(db, dataset) == summary  # a re-run rebuilds, never doubles
    assert len(db.scalars(select(Case)).all()) == 2
