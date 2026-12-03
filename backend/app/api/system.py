from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path
from rq.exceptions import NoSuchJobError
from rq.job import Job

from app.api.deps import require_role
from app.core.redis import get_queue, get_redis
from app.workers import tasks

router = APIRouter(prefix="/system", tags=["system"], dependencies=[Depends(require_role("admin"))])

JobId = Annotated[str, Path(pattern=r"^[0-9a-f-]{32,36}$")]


@router.post("/ping", status_code=202)
def enqueue_ping() -> dict:
    """Enqueue a no-op job to prove the queue and worker are running."""
    job = get_queue().enqueue(tasks.ping, job_timeout=30, result_ttl=300, failure_ttl=300)
    return {"job_id": job.id}


@router.get("/ping/{job_id}")
def ping_status(job_id: JobId) -> dict:
    try:
        job = Job.fetch(job_id, connection=get_redis())
    except NoSuchJobError:
        raise HTTPException(status_code=404, detail="Job not found") from None
    return {"job_id": job.id, "status": job.get_status(), "result": job.return_value()}
