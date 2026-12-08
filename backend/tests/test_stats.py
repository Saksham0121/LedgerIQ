"""Statistical detectors on hand-made data, their edge cases, and the synthetic company."""

import math
from datetime import date, timedelta

import polars as pl
import pytest

from app.services.detect import stats

DAY = date(2025, 3, 3)


def items(rows: list[dict]) -> pl.DataFrame:
    """Transactions as stats.transactions() returns them, from partial rows."""
    defaults = {
        "source": "gl",
        "entity": "V1",
        "entity_name": None,
        "peer": "6500|V1",
        "department": "Ops",
        "gl_account": "6500",
        "category": "ledger",
        "day": DAY,
        "hour": 10,
        "receipt_present": True,
        "vendor_age_days": 400,
        "mismatch": False,
    }
    data = [defaults | {"txn_id": f"T{i}"} | row for i, row in enumerate(rows)]
    for row in data:
        row["amount"] = float(row["amount"])
    return stats.with_peer_stats(pl.DataFrame(data))


def flagged(hits: list[dict]) -> set[str]:
    return {h["txn_id"] for h in hits}


# -- robust z-score -------------------------------------------------------------


def z_scores(amounts: list[float]) -> list[float]:
    return items([{"amount": a} for a in amounts])["peer_z"].to_list()


def test_identical_amounts_give_zero_not_infinity():
    assert z_scores([500] * 8) == [0.0] * 8  # MAD = 0 and nothing differs


def test_odd_value_among_identical_ones_still_stands_out():
    *same, odd = z_scores([500] * 8 + [5000])
    assert all(abs(z) < 1 for z in same) and odd > stats.Z_FLAG


def test_groups_too_small_are_not_judged():
    assert z_scores([100]) == [0.0]
    assert z_scores([100, 110, 90, 100_000]) == [0.0] * 4  # 4 < MIN_GROUP


def test_peer_outlier_is_flagged_with_how_many_times_typical():
    rows = [{"amount": 400 + 10 * i} for i in range(10)] + [{"amount": 5000, "txn_id": "BIG"}]
    hits = stats.peer_outliers(items(rows))
    assert flagged(hits) == {"BIG"}
    hit = hits[0]
    assert hit["details"]["times_typical"] == pytest.approx(5000 / 450, rel=0.02)
    assert hit["exposure"] == pytest.approx(5000 - 450, rel=0.02)  # the excess over typical
    assert 0 < hit["score"] <= 1


def test_peer_outlier_only_flags_the_high_side():
    rows = [{"amount": 400 + 10 * i} for i in range(10)] + [{"amount": 5}]
    assert stats.peer_outliers(items(rows)) == []


# -- frequency, round numbers, Benford, drift ----------------------------------


def test_frequency_spike_flags_every_transaction_of_the_busy_day():
    usual = [{"amount": 100, "day": DAY + timedelta(days=d)} for d in range(20)]
    busy = [{"amount": 50, "day": DAY + timedelta(days=30), "txn_id": f"B{i}"} for i in range(9)]
    hits = stats.frequency_spikes(items(usual + busy))
    assert flagged(hits) == {f"B{i}" for i in range(9)}
    assert hits[0]["details"] == {"entity": "V1", "day_count": 9, "usual": 1.0}


def test_first_active_day_has_no_habit_to_judge():
    burst = [{"amount": 50, "txn_id": f"B{i}"} for i in range(9)]
    assert stats.frequency_spikes(items(burst)) == []


def test_frequency_is_relative_to_the_entitys_own_habit():
    busy_every_day = [
        {"amount": 10, "day": DAY + timedelta(days=d)} for d in range(10) for _ in range(9)
    ]
    assert stats.frequency_spikes(items(busy_every_day)) == []


def test_round_amount_flagged_only_where_unusual_for_the_entity():
    vendor = [{"amount": 123.45 + i} for i in range(20)] + [{"amount": 2000, "txn_id": "R"}]
    landlord = [{"amount": 3000, "entity": "LANDLORD", "peer": "6420|L"} for _ in range(12)]
    assert flagged(stats.round_amounts(items(vendor + landlord))) == {"R"}


def benford_sample(n: int) -> list[float]:
    """Amounts whose first digits follow Benford's law exactly."""
    out = []
    for digit in range(1, 10):
        count = round(n * math.log10(1 + 1 / digit))
        # leading digit stays `digit`: mantissa in [digit, digit + 1), spread over 3 magnitudes
        out += [(digit + (i % 97) / 100) * 10 ** (1 + i % 3) for i in range(count)]
    return out


def test_perfect_benford_sample_is_not_flagged():
    mad, _ = stats.benford_mad(benford_sample(500))
    assert mad < 0.002
    rows = [{"amount": a} for a in benford_sample(500)]
    assert stats.benford(items(rows)) == []


def test_benford_flags_a_vendor_stuck_on_high_digits_with_a_low_score():
    rows = [{"amount": 700 + i * 2.5} for i in range(120)]
    hits = stats.benford(items(rows))
    assert len(hits) == 120
    assert {h["score"] for h in hits} == {stats.BENFORD_SCORE}


def test_benford_needs_enough_transactions():
    assert stats.benford(items([{"amount": 700 + i} for i in range(99)])) == []


def test_department_drift_flags_the_jump_and_its_biggest_cause():
    rows = []
    for month in range(1, 13):
        start = date(2025, month, 2)
        rows += [
            {"amount": 1000 + 7 * i, "day": start, "entity": f"V{i}", "peer": f"6500|V{i}"}
            for i in range(5)
        ]
    rows.append({"amount": 9000, "day": date(2025, 11, 3), "entity": "V1", "txn_id": "SPIKE"})
    hits = stats.department_drift(items(rows))
    assert "SPIKE" in flagged(hits)
    assert len(hits) <= stats.DRIFT_TOP
    assert hits[0]["txn_id"] == "SPIKE" and hits[0]["details"]["month"] == "2025-11-01"


def test_steady_departments_do_not_drift():
    rows = [
        {"amount": 1000 + month, "day": date(2025, month, 2), "entity": "V1"}
        for month in range(1, 13)
    ]
    assert stats.department_drift(items(rows)) == []


# -- the synthetic company -----------------------------------------------------


@pytest.fixture(scope="module")
def detected(synthetic):
    folder, labels, _, _ = synthetic
    return labels, stats.detect(folder)


@pytest.mark.parametrize(
    ("detector", "label"),
    [
        ("peer_z", "STAT_PEER_EXTREME"),
        ("frequency", "STAT_FREQ_BURST"),
        ("round_amount", "STAT_ROUND_AMOUNT"),
        ("benford", "STAT_BENFORD"),
    ],
)
def test_each_detector_finds_its_planted_anomalies(detected, detector, label):
    labels, hits = detected
    planted = set(labels.filter(pl.col("anomaly_type") == label)["txn_id"])
    found = flagged(hits[detector])
    assert planted <= found
    clean = found - set(labels["txn_id"])
    assert len(clean) <= max(1, len(found) // 3), sorted(clean)[:5]
