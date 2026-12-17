import re
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.api.datasets import JobStarted, get_dataset, queued, refuse_if_busy
from app.api.deps import CurrentUser, DbSession
from app.models import Dataset, Job
from app.services import audit, export

router = APIRouter(tags=["exports"])


class ExportBody(BaseModel):
    format: Literal["xlsx", "pdf"]


@router.post("/datasets/{dataset_id}/export", status_code=202)
def start_export(dataset_id: int, body: ExportBody, db: DbSession, user: CurrentUser) -> JobStarted:
    """Excel (summary, cases, transactions) or a PDF report, built in the background."""
    dataset = get_dataset(db, dataset_id)
    refuse_if_busy(db, dataset)  # a running analysis is rebuilding the cases
    if dataset.status != "analyzed":
        raise HTTPException(409, "Run the analysis first: there are no cases to export yet")
    audit.record(db, user, "export", dataset_id=dataset.id, format=body.format)
    return queued(db, dataset, lambda: export.start(db, dataset, body.format))


@router.get("/exports/{job_id}")
def download_export(job_id: int, db: DbSession, user: CurrentUser) -> FileResponse:
    job = db.get(Job, job_id) if 0 < job_id < 2**31 else None
    if job is None or job.type != "export":
        raise HTTPException(404, "Export not found")
    path = export.path_of(job.id, job.note)
    if job.status != "finished" or not path.exists():
        raise HTTPException(409, "This export is not ready")
    dataset = db.get(Dataset, job.dataset_id)
    name = re.sub(r"[^a-z0-9]+", "-", dataset.name.lower()).strip("-")[:60]
    return FileResponse(
        path,
        media_type=export.FORMATS[job.note],
        filename=f"ledgeriq-{name or 'dataset'}-{job.finished_at:%Y-%m-%d}.{job.note}",
    )
