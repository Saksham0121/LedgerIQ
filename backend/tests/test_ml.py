"""Transaction features and the Isolation Forest detector."""

import joblib
import polars as pl
import pytest

from app.models import Dataset, FindingRaw
from app.services import features
from app.services.detect import ml, stats


@pytest.fixture(scope="module")
def items(synthetic):
    return stats.transactions(synthetic[0])


def test_features_cover_every_transaction_with_no_nulls(items):
    table = features.build(items)
    assert table.columns == ["txn_id", *features.FEATURES]
    assert table.height == items.height
    assert table.null_count().sum_horizontal().item() == 0
    assert table.select(pl.col(features.FEATURES).is_nan().any()).sum_horizontal().item() == 0


def test_same_seed_gives_the_same_findings(items):
    _, first = ml.detect(items, seed=7)
    _, again = ml.detect(items, seed=7)
    assert first == again
    assert len(first) == pytest.approx(items.height * ml.TOP_SHARE, abs=5)


def test_flagged_rows_carry_readable_reasons(synthetic, items):
    labels = synthetic[1]
    _, hits = ml.detect(items)
    for hit in hits:
        assert 1 <= len(hit["details"]["reasons"]) <= ml.REASONS
        assert all(isinstance(r, str) and r for r in hit["details"]["reasons"])
        assert 0 <= hit["score"] <= 1
    top = max(hits, key=lambda h: h["score"])
    assert top["txn_id"] in set(labels["txn_id"])  # the most unusual row is a planted one
    planted = set(labels.filter(pl.col("anomaly_type").str.starts_with("STAT_"))["txn_id"])
    assert len(planted & {h["txn_id"] for h in hits}) >= 10


def test_run_saves_the_model_and_replaces_findings(db, synthetic, tmp_path, monkeypatch):
    monkeypatch.setattr(ml, "model_dir", lambda dataset_id: tmp_path / str(dataset_id))
    dataset = Dataset(name="t", status="ready", parquet_path=str(synthetic[0]))
    db.add(dataset)
    db.commit()
    count = ml.run(db, dataset)
    assert count == ml.run(db, dataset)  # a re-run replaces, never doubles
    stored = db.query(FindingRaw).filter_by(dataset_id=dataset.id, detector="ml").count()
    assert stored == count > 0
    saved = joblib.load(tmp_path / str(dataset.id) / "isolation_forest.joblib")
    assert saved["features"] == features.FEATURES and saved["seed"] == ml.SEED
