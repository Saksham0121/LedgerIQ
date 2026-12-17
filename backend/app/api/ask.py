from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.api.datasets import get_dataset
from app.api.deps import CurrentUser, DbSession
from app.core import limits
from app.models import Dataset
from app.services import audit
from app.services.llm import client, hypotheses, nl_to_sql

router = APIRouter(prefix="/ask", tags=["ask"])
ASK_LIMIT = (20, 3600)  # questions per user per hour: each one costs LLM calls


class AskBody(BaseModel):
    dataset_id: int
    question: str = Field(min_length=3, max_length=500)


def ready(db, dataset_id: int) -> Dataset:
    dataset = get_dataset(db, dataset_id)
    if not dataset.parquet_path:
        raise HTTPException(409, "Load the data first: this dataset has not been ingested")
    return dataset


@router.post("")
def ask(body: AskBody, db: DbSession, user: CurrentUser) -> dict:
    """English question -> checked, sandboxed SQL and its results (always with the SQL)."""
    dataset = ready(db, body.dataset_id)
    if not client.available():
        raise HTTPException(
            503, "Ask needs ANTHROPIC_API_KEY or GEMINI_API_KEY to be set on the server"
        )
    limits.check(f"ask:{user.id}", *ASK_LIMIT)
    audit.record(db, user, "ask", dataset_id=dataset.id, question=body.question)
    db.commit()  # kept even if the LLM call fails
    try:
        return nl_to_sql.answer(db, dataset, body.question)
    except client.LLMError as error:
        raise HTTPException(502, str(error)) from None


@router.get("/suggestions")
def suggestions(dataset_id: int, db: DbSession, user: CurrentUser) -> list[dict]:
    """Five questions worth asking of this dataset."""
    return hypotheses.suggest(db, ready(db, dataset_id))
