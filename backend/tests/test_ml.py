"""Transaction features for the ML detector."""

import polars as pl
import pytest

from app.services import features
from app.services.detect import stats


@pytest.fixture(scope="module")
def items(synthetic):
    return stats.transactions(synthetic[0])


def test_features_cover_every_transaction_with_no_nulls(items):
    table = features.build(items)
    assert table.columns == ["txn_id", *features.FEATURES]
    assert table.height == items.height
    assert table.null_count().sum_horizontal().item() == 0
    assert table.select(pl.col(features.FEATURES).is_nan().any()).sum_horizontal().item() == 0
