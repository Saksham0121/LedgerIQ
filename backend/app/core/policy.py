from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

POLICY_FILE = Path(__file__).resolve().parents[2] / "config" / "policy.yaml"


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a typo in the file must fail, not be ignored

    approval_limit: float = Field(gt=0)
    hotel_nightly_cap: float = Field(gt=0)
    mileage_daily_cap_km: float = Field(gt=0)
    mileage_tolerance: float = Field(ge=1)
    late_submit_days: int = Field(gt=0)
    business_hours: tuple[int, int]
    just_below_pct: float = Field(gt=0, lt=1)
    duplicate_window_days: int = Field(gt=0)
    new_vendor_days: int = Field(gt=0)
    reversal_window_days: int = Field(gt=0)
    prohibited_categories: list[str]


@lru_cache
def get_policy() -> Policy:
    return Policy.model_validate(yaml.safe_load(POLICY_FILE.read_text()))
