from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.api.ask import ready
from app.api.datasets import get_dataset
from app.api.deps import Admin, CurrentUser, DbSession, Editor
from app.models import FindingRaw, Rule
from app.services import audit
from app.services.detect import custom_rules, rules_engine, sql_guard

router = APIRouter(prefix="/rules", tags=["rules"])


class RuleOut(BaseModel):
    id: int
    name: str
    title: str | None
    description: str | None
    severity: str
    requires: list[str]
    enabled: bool
    is_custom: bool
    hits: int | None = None  # in the dataset's last analysis


def rule_out(row: Rule, files: dict) -> RuleOut:
    meta = files.get(row.name)
    return RuleOut(
        id=row.id,
        name=row.name,
        title=meta.title if meta else None,
        description=meta.description if meta else None,
        severity=row.severity,
        requires=row.requires,
        enabled=row.enabled,
        is_custom=row.is_custom,
    )


@router.get("")
def list_rules(db: DbSession, user: CurrentUser, dataset_id: int | None = None) -> list[RuleOut]:
    files = {r.name: r for r in rules_engine.all_rules()}
    rules_engine.sync(db, rules_engine.load_rules())  # a fresh install lists rules before any run
    hits = None
    if dataset_id is not None and get_dataset(db, dataset_id).status == "analyzed":
        hits = dict(
            db.execute(
                select(FindingRaw.detector_name, func.count())
                .where(FindingRaw.dataset_id == dataset_id)
                .group_by(FindingRaw.detector_name)
            ).all()
        )
    rows = db.scalars(select(Rule).order_by(Rule.id))
    return [
        rule_out(r, files).model_copy(
            update={"hits": None if hits is None else hits.get(r.name, 0)}
        )
        for r in rows
    ]


class RulePatch(BaseModel):
    enabled: bool


@router.patch("/{rule_id}")
def set_enabled(rule_id: int, body: RulePatch, db: DbSession, user: Admin) -> RuleOut:
    row = db.get(Rule, rule_id) if 0 < rule_id < 2**31 else None
    if row is None:
        raise HTTPException(404, "Rule not found")
    row.enabled = body.enabled
    audit.record(db, user, "rule_toggle", rule=row.name, enabled=body.enabled)
    db.commit()
    return rule_out(row, {r.name: r for r in rules_engine.all_rules()})


class CustomRule(BaseModel):
    dataset_id: int  # the query is checked and test-run against this dataset
    name: str = Field(max_length=40)
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(max_length=1000)
    severity: Literal["low", "medium", "high"]
    requires: list[str] = Field(max_length=30)
    exposure_expr: str = Field(max_length=200)
    sql: str = Field(min_length=10, max_length=20_000)


@router.post("/custom", status_code=201)
def save_custom(body: CustomRule, db: DbSession, user: Editor) -> RuleOut:
    """Save a query from Ask as a rule that runs with every analysis."""
    dataset = ready(db, body.dataset_id)
    meta = body.model_dump(exclude={"dataset_id", "sql"})
    try:
        row = custom_rules.save(db, dataset, meta, body.sql, user.id)
    except (ValueError, sql_guard.SqlRejected) as error:
        raise HTTPException(422, str(error)) from None
    audit.record(db, user, "rule_create", rule=row.name, dataset_id=dataset.id)
    db.commit()
    return rule_out(row, {r.name: r for r in rules_engine.all_rules()})
