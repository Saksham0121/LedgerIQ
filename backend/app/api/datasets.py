from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from app.api.deps import DbSession, require_role
from app.core.config import get_settings
from app.models import Dataset, User
from app.services.ingest import storage
from app.services.schema import SCHEMAS

router = APIRouter(prefix="/datasets", tags=["datasets"])

Editor = Annotated[User, Depends(require_role("admin", "reviewer"))]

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
    limit = get_settings().max_upload_mb * storage.CHUNK
    storage.save_upload(upload.file, storage.upload_dir(dataset.id) / kind, filename, limit)
    files = storage.uploaded_files(dataset.id)
    dataset.source_files = [f"{k}/{path.name}" for k, path in files.items()]
    dataset.status = "uploaded"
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
        if raw_id and not str(raw_id).isdigit():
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
