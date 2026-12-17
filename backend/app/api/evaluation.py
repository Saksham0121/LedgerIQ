from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from app.api.datasets import get_dataset
from app.api.deps import CurrentUser, DbSession
from app.models import DetectorWeight, EvalResult
from app.services import consolidate

router = APIRouter(prefix="/eval", tags=["evaluation"])


class WeightOut(BaseModel):
    detector_name: str
    base: float
    confirmed: int
    dismissed: int
    weight: float  # what the next analysis uses


@router.get("/weights")
def weights(db: DbSession, user: CurrentUser) -> list[WeightOut]:
    """Each detector's base weight, the reviews it got and the weight the next analysis uses."""
    counts = consolidate.feedback_counts(db)
    return [
        WeightOut(
            detector_name=w.detector_name,
            base=w.weight,
            confirmed=counts.get(w.detector_name, {}).get("confirm", 0),
            dismissed=counts.get(w.detector_name, {}).get("dismiss", 0),
            weight=round(w.weight * consolidate.factor(counts.get(w.detector_name)), 4),
        )
        for w in db.scalars(select(DetectorWeight).order_by(DetectorWeight.detector_name))
    ]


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
