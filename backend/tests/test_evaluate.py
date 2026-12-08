"""precision@k, recall at the review budget, and weighted vs union."""

import polars as pl

from app.services import evaluate


def test_ranking_metrics_on_a_known_list():
    truth = {"A": 100.0, "B": 50.0, "C": 10.0, "Z": 1.0}  # Z is never flagged
    order = ["A", "x1", "B", "x2", "C"] + [f"y{i}" for i in range(200)]
    m = evaluate.ranking_metrics(order, truth, total=100)
    assert m["precision@50"] == 3 / 50 and m["dollars@50"] == 160.0
    assert m["review_budget"] == 2  # 2% of 100 transactions
    assert m["recall@budget"] == 0.25  # only A is inside the first 2
    assert m["recall"] == 0.75 and m["flagged"] == 205


def test_weighted_ranking_beats_a_plain_union_when_weights_are_right():
    labels = pl.DataFrame({"txn_id": ["P1", "P2"], "exposure_amount": [500.0, 700.0]})
    # two noisy detectors flag clean rows that sort first by name; the rule finds the truth
    raw = pl.DataFrame(
        {
            "txn_id": ["A1", "A1", "A2", "A2", "P1", "P2"],
            "detector_name": ["ml", "peer_z", "ml", "peer_z", "rule", "rule"],
            "score": [0.9, 0.8, 0.9, 0.8, 1.0, 1.0],
            "exposure": [10.0, 10.0, 10.0, 10.0, 500.0, 700.0],
        }
    )
    findings = pl.DataFrame({"txn_id": ["A1", "A2", "P1", "P2"], "risk_score": [1, 1, 9, 8]})
    metrics = evaluate.evaluate(raw, findings, labels, total=100)
    weighted, union = metrics["combined"]["weighted"], metrics["combined"]["union"]
    assert weighted["recall@budget"] == 1.0 and union["recall@budget"] == 0.0
    assert metrics["weighted_beats_union"]
    assert metrics["detectors"]["rule"]["precision"] == 1.0
    assert metrics["detectors"]["ml"]["precision"] == 0.0
