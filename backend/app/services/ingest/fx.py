from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, PositiveFloat

FX_FILE = Path(__file__).resolve().parents[3] / "config" / "fx_rates.yaml"


class FxRates(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base: str
    rates: dict[str, PositiveFloat]


@lru_cache
def get_fx() -> FxRates:
    return FxRates.model_validate(yaml.safe_load(FX_FILE.read_text()))
