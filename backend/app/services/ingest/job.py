"""The ingest job: files on disk -> canonical Parquet, with status kept on the jobs row."""

import logging
from datetime import UTC, datetime, timedelta

import polars as pl
from redis.exceptions import RedisError
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.db import get_engine
from app.core.redis import get_queue
from app.data_gen.generate import generate
from app.models import Case, Dataset, DQReport, EvalResult, Finding, FindingRaw, Job
from app.services import enrich
from app.services.ingest import clean, load, quality, storage

log = logging.getLogger(__name__)
TIMEOUT = 600
LONGEST_JOB = 1800  # the analysis job's timeout; any job older than this is presumed dead
TASK = "app.workers.tasks.ingest_dataset"


def is_busy(db: Session, dataset_id: int) -> bool:
    # shortcut: a job whose worker was killed stays "running"; stop trusting it after the timeout
    cutoff = func.now() - timedelta(seconds=LONGEST_JOB + 60)
    query = select(Job.id).where(
        Job.dataset_id == dataset_id,
        Job.status.in_(["queued", "running"]),
        Job.created_at > cutoff,
    )
    return db.scalar(query.limit(1)) is not None


def start(db: Session, dataset: Dataset, demo: bool = False) -> Job:
    """Record the job, then queue it. Raises RedisError if the queue is unreachable."""
    job = Job(type="ingest", dataset_id=dataset.id)
    dataset.status = "processing"
    db.add(job)
    db.commit()  # the worker must be able to see the row
    try:
        get_queue().enqueue(TASK, job.id, demo, job_timeout=TIMEOUT)
    except RedisError:
        fail(db, job, "The job queue is unavailable", dataset)
        raise
    return job


def fail(db: Session, job: Job, message: str, dataset: Dataset | None = None) -> None:
    """Mark the job failed (and the dataset, when its data is now unusable)."""
    job.status, job.error, job.finished_at = "failed", message[:500], datetime.now(UTC)
    if dataset is not None:
        dataset.status = "failed"
    db.commit()


def progress(db: Session, job: Job, percent: int) -> None:
    job.progress = percent
    db.commit()


def _from_uploads(db: Session, job: Job, dataset: Dataset) -> tuple[dict, dict]:
    files = storage.uploaded_files(dataset.id)
    frames, reports = {}, {}
    for number, (kind, path) in enumerate(files.items()):
        frames[kind], reports[kind] = clean.clean(
            load.read_table(path), kind, dataset.mapping[kind], path.name
        )
        progress(db, job, 5 + 80 * (number + 1) // len(files))
    clean.separate_ids(frames, reports)
    return frames, reports


def _from_generator(db: Session, job: Job) -> tuple[dict, dict]:
    generated = generate()
    labels = generated.pop("labels")  # ground truth, kept for evaluating detectors
    frames = {kind: clean.finish(frame, "synthetic") for kind, frame in generated.items()}
    reports = {
        kind: {"file": "synthetic", "rows_read": f.height, "rows_written": f.height}
        for kind, f in frames.items()
    }
    frames["labels"] = labels
    progress(db, job, 85)
    return frames, reports


def _write(dataset_id: int, frames: dict[str, pl.DataFrame]) -> str:
    folder = storage.parquet_dir(dataset_id)
    folder.mkdir(parents=True, exist_ok=True)
    for stale in folder.glob("*.parquet"):
        stale.unlink()
    for kind, frame in frames.items():
        frame.write_parquet(folder / f"{kind}.parquet")
    return str(folder)


def run(job_id: int, demo: bool = False) -> None:
    with Session(get_engine()) as db:
        job = db.get(Job, job_id)
        if job is None:
            log.warning("ingest job %s no longer exists", job_id)
            return
        dataset = db.get(Dataset, job.dataset_id)
        job.status, job.started_at = "running", datetime.now(UTC)
        progress(db, job, 5)
        try:
            frames, reports = _from_generator(db, job) if demo else _from_uploads(db, job, dataset)
            frames = enrich.enrich(frames)
            dataset.parquet_path = _write(dataset.id, frames)
            dataset.row_counts = {kind: r["rows_written"] for kind, r in reports.items()}
            dataset.status = "ready"
            db.add(DQReport(dataset_id=dataset.id, report=quality.build_report(frames, reports)))
            # results of an earlier analysis describe the old rows
            for model in (FindingRaw, Finding, Case, EvalResult):
                db.execute(delete(model).where(model.dataset_id == dataset.id))
            if dropped := sum(r.get("rows_dropped", 0) for r in reports.values()):
                job.note = f"{dropped:,} row(s) could not be loaded: see Data quality"
            job.status, job.progress, job.finished_at = "finished", 100, datetime.now(UTC)
            db.commit()
        except Exception as error:
            db.rollback()
            # our own messages are safe to show; anything else could carry internals
            message = (
                str(error)
                if isinstance(error, load.LoadError)
                else f"Ingestion failed ({type(error).__name__}); see the worker log"
            )
            fail(db, job, message, dataset)
            raise
