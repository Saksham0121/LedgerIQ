"""Five suggested questions to ask of a dataset, from its schema and the rules that already run."""

from pathlib import Path

from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Dataset
from app.services.detect import rules_engine, sql_guard
from app.services.llm import cache, client

TEMPLATE_VERSION = "hypotheses-v1"
COUNT = 5
# shown when no LLM is configured, so the Ask page is never empty
DEFAULTS = [
    {"title": "Weekend expense claims", "question": "Which expense claims were made on a weekend?"},
    {
        "title": "Vendors paid in round amounts",
        "question": "Which vendors were paid a round amount of 1,000 or more?",
    },
    {"title": "Claims without receipts", "question": "Which claims over 75 have no receipt?"},
    {"title": "Busiest approvers", "question": "Who approved the most ledger entries last month?"},
    {
        "title": "Repeated invoice amounts",
        "question": "Which vendors billed the same amount more than three times?",
    },
]
SYSTEM = f"""Suggest {COUNT} questions an auditor could ask of this accounting data to find
potential anomalies that the existing rules do not already cover. Each question must be
answerable with one SQL query over the listed tables. Short title, plain-English question.
Never suggest anything that accuses a person of fraud."""


class Hypothesis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    question: str


class Hypotheses(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hypotheses: list[Hypothesis]


def suggest(db: Session, dataset: Dataset) -> list[dict]:
    if not client.available():
        return DEFAULTS
    with rules_engine.connect(Path(dataset.parquet_path)) as con:
        tables = {t: sorted(c) for t, c in sql_guard.schema(con).items()}
    facts = {
        "tables": tables,
        "existing_rules": sorted(f"{r.name}: {r.title}" for r in rules_engine.all_rules()),
    }
    key = cache.key(TEMPLATE_VERSION, facts)
    if (hit := cache.get(db, key)) is None:
        try:
            result = client.ask(SYSTEM, facts, Hypotheses)
        except client.LLMError:
            return DEFAULTS
        hit = result.model_dump()
        cache.put(db, key, hit, get_settings().llm_model)
        db.commit()
    return hit["hypotheses"][:COUNT]
