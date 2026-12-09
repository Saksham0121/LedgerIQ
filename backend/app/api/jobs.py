from datetime import datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

from app.api.deps import CurrentUser, DbSession
from app.models import Job

router = APIRouter(prefix="/jobs", tags=["jobs"])


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    type: str
    dataset_id: int
    status: str
    progress: int
    error: str | None
    note: str | None
    started_at: datetime | None
    finished_at: datetime | None


@router.get("/{job_id}", response_model=JobOut)
def job_status(job_id: int, db: DbSession, user: CurrentUser) -> Job:
    job = db.get(Job, job_id) if 0 < job_id < 2**31 else None
    if job is None:
        raise HTTPException(404, "Job not found")
    return job
