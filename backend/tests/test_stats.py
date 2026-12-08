"""Statistical detectors on hand-made data, their edge cases, and the synthetic company."""

from datetime import date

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


# -- the synthetic company -----------------------------------------------------


@pytest.fixture(scope="module")
def detected(synthetic):
    folder, labels, _, _ = synthetic
    return labels, stats.detect(folder)


@pytest.mark.parametrize(
    ("detector", "label"),
    [("peer_z", "STAT_PEER_EXTREME")],
)
def test_each_detector_finds_its_planted_anomalies(detected, detector, label):
    labels, hits = detected
    planted = set(labels.filter(pl.col("anomaly_type") == label)["txn_id"])
    found = flagged(hits[detector])
    assert planted <= found
    clean = found - set(labels["txn_id"])
    assert len(clean) <= max(1, len(found) // 3), sorted(clean)[:5]
