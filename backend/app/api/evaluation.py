from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.api.datasets import get_dataset
from app.api.deps import CurrentUser, DbSession
from app.models import EvalResult

router = APIRouter(prefix="/eval", tags=["evaluation"])


@router.get("/{dataset_id}")
def latest(dataset_id: int, db: DbSession, user: CurrentUser) -> dict:
    """The newest evaluation of the dataset (demo data only: it needs planted labels)."""
    get_dataset(db, dataset_id)
    result = db.scalar(
        select(EvalResult)
        .where(EvalResult.dataset_id == dataset_id)
        .order_by(EvalResult.id.desc())
        .limit(1)
    )
    if result is None:
        raise HTTPException(404, "No evaluation yet: run an analysis on a dataset with labels")
    return {"dataset_id": dataset_id, "created_at": result.created_at, "metrics": result.metrics}
