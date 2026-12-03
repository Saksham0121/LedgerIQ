import polars as pl
import pytest
from pydantic import ValidationError

from app.core.policy import Policy, get_policy
from app.services.schema import REQUIRED_COLUMNS, SCHEMAS


def test_required_columns_exist_in_each_schema():
    assert SCHEMAS.keys() == REQUIRED_COLUMNS.keys()
    for table, columns in REQUIRED_COLUMNS.items():
        assert set(columns) <= SCHEMAS[table].keys(), table
        pl.DataFrame(schema=SCHEMAS[table])


def test_policy_file_loads_and_rejects_typos():
    assert get_policy().approval_limit == 5000
    with pytest.raises(ValidationError):
        Policy.model_validate(get_policy().model_dump() | {"aproval_limit": 1})
