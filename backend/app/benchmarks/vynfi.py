"""Scale test on VynFi Journal Entries (Hugging Face, Apache-2.0): map the 1M-line version,
ingest it the way an upload is ingested, then time the real analysis job.

    python -m app.benchmarks.vynfi /path/to/vynfi   # folder with train-*.parquet and
                                                     # chart_of_accounts.parquet
"""

import argparse
import logging
import platform
import resource
import time
from pathlib import Path

import polars as pl
from sqlalchemy.orm import Session

from app.core.db import get_engine
from app.models import Dataset, Job
from app.services import analyze, enrich
from app.services.ingest import clean, storage

# VynFi column -> canonical column, as a user would confirm it on the mapping screen
GL_MAPPING = {
    "txn_id": "txn_id",
    "document_id": "journal_id",
    "posting_date": "posting_date",
    "company_code": "entity",
    "business_unit": "business_unit",
    "cost_center": "cost_center",
    "gl_account": "gl_account",
    "account_description": "gl_account_name",
    "debit_amount": "debit",
    "credit_amount": "credit",
    "currency": "currency",
    "trading_partner": "vendor_id",
    "line_text": "description",
    "created_by": "created_by",
    "reference": "invoice_number",
    "source_system": "source_system",
}
COA_MAPPING = {"account_number": "gl_account", "short_description": "name", "account_type": "type"}


def as_text(frame: pl.DataFrame) -> pl.DataFrame:
    """What a CSV export looks like on arrival: every value is text."""
    return frame.with_columns(pl.all().cast(pl.String))


def load(source: Path) -> tuple[dict[str, pl.DataFrame], int]:
    # shards disagree on the type of columns we don't use, so read only the ones we map
    columns = [c for c in GL_MAPPING if c != "txn_id"] + [
        "line_number",
        "is_anomaly",
        "is_fraud",
        "fraud_type",
        "anomaly_type",
    ]
    lines = pl.concat(
        [pl.read_parquet(path, columns=columns) for path in sorted(source.glob("train-*.parquet"))],
        how="vertical_relaxed",
    ).with_columns(txn_id=pl.col("document_id") + "-" + pl.col("line_number").cast(pl.String))
    gl, _ = clean.clean(as_text(lines.select(list(GL_MAPPING))), "gl_lines", GL_MAPPING, "vynfi")
    coa_raw = pl.read_parquet(source / "chart_of_accounts.parquet").select(list(COA_MAPPING))
    coa, _ = clean.clean(as_text(coa_raw), "coa", COA_MAPPING, "vynfi_coa")
    # VynFi marks its own planted anomalies and frauds: they become our labels
    labels = lines.filter(pl.col("is_anomaly") | pl.col("is_fraud")).select(
        "txn_id",
        anomaly_type=pl.coalesce("fraud_type", "anomaly_type", pl.lit("unlabelled")),
        exposure_amount=(pl.col("debit_amount").fill_null(0) - pl.col("credit_amount").fill_null(0))
        .abs()
        .cast(pl.Decimal(18, 2)),
    )
    return {"gl_lines": gl, "coa": coa, "labels": labels}, lines.height


def peak_mb() -> float:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024  # Linux reports KiB


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source", type=Path)
    source = parser.parse_args().source
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("app.services.detect.rules_engine").setLevel(logging.WARNING)

    started = time.perf_counter()
    frames, rows = load(source)
    frames = enrich.enrich(frames)
    with Session(get_engine()) as db:
        dataset = Dataset(name="VynFi journal entries 1M (benchmark)", status="ready")
        db.add(dataset)
        db.commit()
        folder = storage.parquet_dir(dataset.id)
        folder.mkdir(parents=True, exist_ok=True)
        for kind, frame in frames.items():
            frame.write_parquet(folder / f"{kind}.parquet")
        dataset.parquet_path = str(folder)
        dataset.row_counts = {k: f.height for k, f in frames.items()}
        job = Job(type="analyze", dataset_id=dataset.id)
        db.add(job)
        db.commit()
        dataset_id, job_id = dataset.id, job.id
    ingest_seconds, ingest_peak = time.perf_counter() - started, peak_mb()

    started = time.perf_counter()
    analyze.run(job_id)
    analyze_seconds = time.perf_counter() - started

    print(f"\nplatform: {platform.machine()}, Python {platform.python_version()}")
    print(f"dataset {dataset_id}: {rows:,} journal lines, {frames['labels'].height:,} labelled")
    print(f"map + clean + enrich + write: {ingest_seconds:.1f}s, peak {ingest_peak:.0f} MB")
    print(f"analysis job:                 {analyze_seconds:.1f}s, peak {peak_mb():.0f} MB")


if __name__ == "__main__":
    main()
