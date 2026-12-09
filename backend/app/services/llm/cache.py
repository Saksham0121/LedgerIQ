"""LLM answers stored in Postgres, keyed by sha256(prompt template version + input facts), so the
same question is never paid for twice."""

import hashlib
import json

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import LLMCache


def key(template_version: str, facts) -> str:
    payload = json.dumps([template_version, facts], sort_keys=True, default=str)
    return hashlib.sha256(payload.encode()).hexdigest()


def get(db: Session, cache_key: str) -> dict | None:
    hit = db.get(LLMCache, cache_key)
    return hit.response if hit else None


def put(db: Session, cache_key: str, response: dict, model: str) -> None:
    db.execute(
        insert(LLMCache)
        .values(key=cache_key, response=response, model=model)
        .on_conflict_do_nothing(index_elements=["key"])
    )
