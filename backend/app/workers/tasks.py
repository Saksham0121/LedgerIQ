from datetime import UTC, datetime

from app.services import analyze, export
from app.services.ingest import job
from app.services.llm import explain


def ping() -> dict:
    """No-op job used to check the API -> Redis -> worker path end to end."""
    return {"pong": True, "at": datetime.now(UTC).isoformat()}


def ingest_dataset(job_id: int, demo: bool = False) -> None:
    job.run(job_id, demo)


def analyze_dataset(job_id: int) -> None:
    analyze.run(job_id)


def explain_cases(job_id: int) -> None:
    explain.run(job_id)


def export_dataset(job_id: int) -> None:
    export.run(job_id)
