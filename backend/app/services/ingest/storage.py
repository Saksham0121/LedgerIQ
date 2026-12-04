"""Where uploaded and cleaned files live, and the checks a file must pass to get in."""

import re
import zipfile
from pathlib import Path
from typing import BinaryIO

from app.core.config import get_settings

SUFFIXES = (".csv", ".xlsx")
CHUNK = 1024 * 1024
MAX_XLSX_UNPACKED = 1024 * CHUNK  # an xlsx is a zip: refuse zip bombs


class UploadError(ValueError):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def upload_dir(dataset_id: int) -> Path:
    return get_settings().data_dir / "uploads" / str(dataset_id)


def parquet_dir(dataset_id: int) -> Path:
    return get_settings().data_dir / "parquet" / str(dataset_id)


def uploaded_files(dataset_id: int) -> dict[str, Path]:
    """kind -> file. Each kind has its own folder holding exactly one file."""
    root = upload_dir(dataset_id)
    return {p.parent.name: p for p in sorted(root.glob("*/*")) if p.suffix in SUFFIXES}


def safe_name(filename: str) -> str:
    """The client's file name, reduced to something that cannot escape its folder."""
    name = re.sub(r"[^A-Za-z0-9._-]", "_", filename.replace("\\", "/").split("/")[-1])
    name = name.lstrip(".")[-100:]
    suffix = Path(name).suffix.lower()
    if suffix not in SUFFIXES:
        raise UploadError(415, "Only .csv and .xlsx files are accepted")
    return Path(name).stem + suffix


def _check_content(path: Path, suffix: str) -> None:
    """The extension is only a claim, so look inside."""
    if suffix == ".csv":
        with path.open("rb") as handle:
            head = handle.read(CHUNK)
        # UTF-16 text is full of NUL bytes too, but it starts with a byte order mark
        if b"\x00" in head and not head.startswith((b"\xff\xfe", b"\xfe\xff")):
            raise UploadError(415, "This is not a text CSV file")
        return
    try:
        with zipfile.ZipFile(path) as book:
            names = book.namelist()
            unpacked = sum(item.file_size for item in book.infolist())
    except zipfile.BadZipFile:
        raise UploadError(415, "This is not an XLSX file") from None
    if "xl/workbook.xml" not in names:
        raise UploadError(415, "This is not an XLSX file")
    if unpacked > MAX_XLSX_UNPACKED:
        raise UploadError(413, "The workbook is too large once unpacked")


def save_upload(source: BinaryIO, folder: Path, name: str, limit: int) -> Path:
    """Copy to disk, enforcing the size limit. Replaces the previous file only on success."""
    folder.mkdir(parents=True, exist_ok=True)
    partial = folder / f"{name}.part"
    try:
        size = 0
        with partial.open("wb") as target:
            while chunk := source.read(CHUNK):
                size += len(chunk)
                if size > limit:
                    raise UploadError(413, f"File is larger than {limit // CHUNK} MB")
                target.write(chunk)
        if size == 0:
            raise UploadError(400, "The file is empty")
        _check_content(partial, Path(name).suffix)
        for old in folder.iterdir():
            if old != partial:
                old.unlink()
        return partial.rename(folder / name)
    finally:
        partial.unlink(missing_ok=True)
