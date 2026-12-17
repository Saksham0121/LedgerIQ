from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field
from redis.exceptions import RedisError
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from app.api.deps import CurrentUser, DbSession, Editor
from app.core.config import get_settings
from app.models import Dataset, DQReport, User
from app.services import analyze, audit, insights
from app.services.ingest import job, load, mapping, storage
from app.services.schema import SCHEMAS

router = APIRouter(prefix="/datasets", tags=["datasets"])


# Declared by hand: a File() parameter would make FastAPI read the body before checking the token.
UPLOAD_BODY = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["file"],
                    "properties": {
                        "file": {"type": "string", "format": "binary"},
                        "kind": {"type": "string", "enum": list(SCHEMAS), "default": "gl_lines"},
                        "dataset_id": {"type": "integer"},
                        "name": {"type": "string"},
                    },
                }
            }
        },
    }
}


class DatasetOut(BaseModel):
    id: int
    name: str
    status: str
    files: list[str]


def dataset_out(dataset: Dataset) -> DatasetOut:
    return DatasetOut(
        id=dataset.id, name=dataset.name, status=dataset.status, files=dataset.source_files
    )


def get_dataset(db: Session, dataset_id: int) -> Dataset:
    dataset = db.get(Dataset, dataset_id) if 0 < dataset_id < 2**31 else None
    if dataset is None:
        raise HTTPException(404, "Dataset not found")
    return dataset


def refuse_if_busy(db: Session, dataset: Dataset) -> None:
    if job.is_busy(db, dataset.id):
        raise HTTPException(409, "This dataset is still being processed")


class JobStarted(BaseModel):
    dataset_id: int
    job_id: int


def start_ingest(db: Session, dataset: Dataset, demo: bool = False) -> JobStarted:
    return queued(db, dataset, lambda: job.start(db, dataset, demo))


def queued(db: Session, dataset: Dataset, start) -> JobStarted:
    try:
        started = start()
    except RedisError:
        raise HTTPException(503, "The job queue is unavailable, try again shortly") from None
    return JobStarted(dataset_id=dataset.id, job_id=started.id)


def store_file(
    db: Session, user: User, upload: UploadFile, kind: str, dataset_id: int | None, name: str
) -> DatasetOut:
    filename = storage.safe_name(upload.filename or "")
    if dataset_id is None:
        dataset = Dataset(name=(name or filename)[:200], created_by=user.id)
        db.add(dataset)
        db.flush()  # need the id for the folder; rolled back if the file is refused
    else:
        dataset = get_dataset(db, dataset_id)
        refuse_if_busy(db, dataset)
    limit = get_settings().max_upload_mb * storage.CHUNK
    storage.save_upload(upload.file, storage.upload_dir(dataset.id) / kind, filename, limit)
    files = storage.uploaded_files(dataset.id)
    dataset.source_files = [f"{k}/{path.name}" for k, path in files.items()]
    dataset.status = "uploaded"
    audit.record(db, user, "upload", dataset_id=dataset.id, file=filename, kind=kind)
    db.commit()
    return dataset_out(dataset)


@router.post("/upload", status_code=201, openapi_extra=UPLOAD_BODY)
async def upload(request: Request, db: DbSession, user: Editor) -> DatasetOut:
    """One CSV or XLSX file. Pass dataset_id to add more files (e.g. vendors) to a dataset."""
    limit = get_settings().max_upload_mb * storage.CHUNK
    length = request.headers.get("content-length", "")
    if length.isdigit() and int(length) > limit + storage.CHUNK:  # allow for form overhead
        raise HTTPException(413, f"File is larger than {limit // storage.CHUNK} MB")
    async with request.form(max_files=1, max_fields=3) as form:
        file = form.get("file")
        kind = form.get("kind") or "gl_lines"
        raw_id = form.get("dataset_id")
        if not isinstance(file, UploadFile):
            raise HTTPException(422, "Send the file in a form field called 'file'")
        if kind not in SCHEMAS:
            raise HTTPException(422, f"kind must be one of: {', '.join(SCHEMAS)}")
        if raw_id and not str(raw_id).isdecimal():
            raise HTTPException(422, "dataset_id must be a number")
        try:
            return await run_in_threadpool(
                store_file,
                db,
                user,
                file,
                kind,
                int(raw_id) if raw_id else None,
                str(form.get("name") or "").strip(),
            )
        except storage.UploadError as error:
            raise HTTPException(error.status, str(error)) from None


def headers_by_kind(dataset_id: int) -> dict[str, tuple[str, list[str]]]:
    """kind -> (file name, header row) for every uploaded file."""
    files = storage.uploaded_files(dataset_id)
    if not files:
        raise HTTPException(409, "This dataset has no uploaded files")
    try:
        return {
            kind: (path.name, load.read_table(path, headers_only=True).columns)
            for kind, path in files.items()
        }
    except load.LoadError as error:
        raise HTTPException(422, str(error)) from None


@router.get("/{dataset_id}/mapping-suggestion")
def mapping_suggestion(dataset_id: int, db: DbSession, user: CurrentUser) -> dict:
    confirmed = get_dataset(db, dataset_id).mapping or {}
    files = {}
    for kind, (name, headers) in headers_by_kind(dataset_id).items():
        columns = mapping.suggest(headers, kind)
        saved = confirmed.get(kind)
        if saved and set(saved) <= set(headers):  # the same file: keep what the user chose
            columns = [{"source": h, "target": saved.get(h), "confidence": 1.0} for h in headers]
        targets = {c["target"] for c in columns if c["target"]}
        files[kind] = {
            "file": name,
            "columns": columns,
            "targets": list(SCHEMAS[kind]),
            "missing_required": mapping.missing_required(kind, targets),
        }
    return {"files": files}


class MappingBody(BaseModel):
    # kind -> {source header: canonical column}
    mapping: dict[str, dict[str, str]] = Field(max_length=len(SCHEMAS))


def save_mapping(db: Session, dataset: Dataset, confirmed: dict[str, dict[str, str]]) -> None:
    headers = headers_by_kind(dataset.id)
    if set(confirmed) != set(headers):
        raise HTTPException(422, f"Map exactly these files: {', '.join(headers)}")
    problems = [
        problem
        for kind, (_, columns) in headers.items()
        for problem in mapping.check(kind, columns, confirmed[kind])
    ]
    if problems:
        raise HTTPException(422, "; ".join(problems))
    dataset.mapping = confirmed


@router.post("/{dataset_id}/mapping", status_code=202)
def confirm_mapping(dataset_id: int, body: MappingBody, db: DbSession, user: Editor) -> JobStarted:
    """Save the confirmed column mapping and queue the ingest job."""
    dataset = get_dataset(db, dataset_id)
    refuse_if_busy(db, dataset)
    save_mapping(db, dataset, body.mapping)
    audit.record(db, user, "mapping", dataset_id=dataset.id)
    return start_ingest(db, dataset)


@router.post("/demo", status_code=202)
def load_demo(db: DbSession, user: Editor) -> JobStarted:
    """A synthetic company with planted anomalies, no upload needed."""
    dataset = Dataset(name="Demo company (synthetic)", created_by=user.id)
    db.add(dataset)
    db.flush()
    audit.record(db, user, "load_demo", dataset_id=dataset.id)
    return start_ingest(db, dataset, demo=True)


@router.post("/{dataset_id}/analyze", status_code=202)
def analyze_dataset(dataset_id: int, db: DbSession, user: Editor) -> JobStarted:
    """Run every detector, then rank the findings into cases (and score them, on demo data)."""
    dataset = get_dataset(db, dataset_id)
    refuse_if_busy(db, dataset)
    if not dataset.parquet_path:
        raise HTTPException(409, "Load the data first: this dataset has not been ingested")
    audit.record(db, user, "analyze", dataset_id=dataset.id)
    return queued(db, dataset, lambda: analyze.start(db, dataset))


class DatasetSummary(DatasetOut):
    row_counts: dict
    created_at: datetime


class DatasetPage(BaseModel):
    items: list[DatasetSummary]
    total: int


@router.get("")
def list_datasets(
    db: DbSession,
    user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DatasetPage:
    total = db.scalar(select(func.count()).select_from(Dataset))
    rows = db.scalars(select(Dataset).order_by(Dataset.id.desc()).limit(limit).offset(offset))
    return DatasetPage(
        items=[
            DatasetSummary(
                **dataset_out(d).model_dump(), row_counts=d.row_counts, created_at=d.created_at
            )
            for d in rows
        ],
        total=total,
    )


@router.get("/{dataset_id}/overview")
def overview(dataset_id: int, db: DbSession, user: CurrentUser) -> dict:
    """KPIs, money at risk by department and by detector, and the monthly trend."""
    dataset = get_dataset(db, dataset_id)
    if not dataset.parquet_path:
        raise HTTPException(409, "Load the data first: this dataset has not been ingested")
    return insights.overview(db, dataset)


@router.get("/{dataset_id}/quality")
def quality_report(dataset_id: int, db: DbSession, user: CurrentUser) -> dict:
    """The report from the latest successful ingest."""
    dataset = get_dataset(db, dataset_id)
    latest = db.scalar(
        select(DQReport).where(DQReport.dataset_id == dataset.id).order_by(DQReport.id.desc())
    )
    if latest is None:
        raise HTTPException(404, "No quality report yet: map the columns and wait for the job")
    return {"dataset_id": dataset.id, "status": dataset.status, **latest.report}
