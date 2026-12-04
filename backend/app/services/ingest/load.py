"""Read a CSV or XLSX file into a frame of strings. Types are decided later, by cleaning."""

import codecs
import csv
import io
from pathlib import Path

import polars as pl

SAMPLE = 64 * 1024


class LoadError(ValueError):
    """The file cannot be read. The message is shown to the user."""


def _decode(data: bytes, partial: bool) -> str:
    """`partial` data may end in the middle of a character, which is not an error."""

    def with_encoding(encoding: str) -> str:
        return codecs.getincrementaldecoder(encoding)().decode(data, final=not partial)

    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return with_encoding("utf-16")
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return with_encoding(encoding)
        except UnicodeDecodeError:
            pass
    return with_encoding("latin-1")  # maps every byte, so never fails


def _delimiter(text: str) -> str:
    header = text.split("\n", 1)[0]
    try:
        return csv.Sniffer().sniff(header, delimiters=",;\t|").delimiter
    except csv.Error:
        return ","


def _read_csv(path: Path, headers_only: bool) -> pl.DataFrame:
    # shortcut: a full read holds the file in memory a few times over; stream it if exports
    # near the 200 MB limit start running the worker out of memory
    if headers_only:
        with path.open("rb") as handle:
            data = handle.read(SAMPLE)
    else:
        data = path.read_bytes()
    text = _decode(data, partial=headers_only)
    return pl.read_csv(
        io.BytesIO(text.encode()),
        separator=_delimiter(text),
        infer_schema=False,
        n_rows=0 if headers_only else None,
    )


def _read_xlsx(path: Path) -> pl.DataFrame:
    # shortcut: first sheet only, add a sheet picker when someone uploads a multi-sheet export
    return pl.read_excel(
        path, sheet_id=1, engine="calamine", infer_schema_length=0, raise_if_empty=False
    )


def read_table(path: Path, headers_only: bool = False) -> pl.DataFrame:
    try:
        if path.suffix == ".csv":
            frame = _read_csv(path, headers_only)
        else:
            frame = _read_xlsx(path)
    except Exception as error:  # polars and calamine raise many unrelated types
        first_line = str(error).strip().split("\n")[0][:200]
        raise LoadError(f"Could not read {path.name}: {first_line}") from None
    if not frame.columns:
        raise LoadError(f"{path.name} has no header row")
    return frame.head(0) if headers_only else frame
