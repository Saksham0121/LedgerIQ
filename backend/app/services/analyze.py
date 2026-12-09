"""The analysis job: rules -> statistics -> ML -> consolidate -> evaluate, one dataset at a time."""

import logging
from datetime import UTC, datetime

from redis.exceptions import RedisError
from sqlalchemy.orm import Session

from app.core.db import get_engine
from app.core.redis import get_queue
from app.models import Dataset, Job
from app.services import consolidate, evaluate
from app.services.detect import ml, rules_engine, stats
from app.services.ingest.job import LONGEST_JOB, fail, progress
from app.services.llm import explain, merchants

log = logging.getLogger(__name__)
TASK = "app.workers.tasks.analyze_dataset"
TIMEOUT = LONGEST_JOB

# each step and the progress reached when it finishes
STEPS = [
    ("merchant categories", merchants.classify_unknown, 15),
    ("rules", rules_engine.run, 30),
    ("statistics", stats.run, 50),
    ("machine learning", ml.run, 75),
    ("consolidation", consolidate.run, 90),
    ("evaluation", evaluate.run, 100),
]


def start(db: Session, dataset: Dataset) -> Job:
    """Record the job, then queue it. Raises RedisError if the queue is unreachable."""
    job = Job(type="analyze", dataset_id=dataset.id)
    db.add(job)
    db.commit()
    try:
        get_queue().enqueue(TASK, job.id, job_timeout=TIMEOUT)
    except RedisError:
        fail(db, job, "The job queue is unavailable")
        raise
    return job


def run(job_id: int) -> None:
    with Session(get_engine()) as db:
        job = db.get(Job, job_id)
        if job is None:
            log.warning("analysis job %s no longer exists", job_id)
            return
        dataset = db.get(Dataset, job.dataset_id)
        job.status, job.started_at = "running", datetime.now(UTC)
        progress(db, job, 5)
        step = STEPS[0][0]
        try:
            for step, function, done in STEPS:
                started = datetime.now(UTC)
                result = function(db, dataset)
                seconds = (datetime.now(UTC) - started).total_seconds()
                log.info("dataset %s %s in %.1fs: %s", dataset.id, step, seconds, result)
                progress(db, job, done)
            dataset.status = "analyzed"
            job.status, job.finished_at = "finished", datetime.now(UTC)
            db.commit()
            try:
                explain.start(db, dataset)  # chained: the top cases get explanations next
            except RedisError:
                log.warning("dataset %s: could not queue explanations", dataset.id)
        except Exception as error:
            db.rollback()
            # the dataset itself is fine; only this run failed
            fail(db, job, f"Analysis failed at {step} ({type(error).__name__}); see the worker log")
            raise
