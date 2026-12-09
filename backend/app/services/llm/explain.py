"""Plain-English explanations for the top cases, from facts only (never the raw dataset).

Each case is turned into a small fact sheet (what the detectors found, key fields of its
transactions, policy values), masked, and looked up in the LLM cache. The cases not cached yet
are sent in batches of similar cases (same pattern), one call per batch.
"""

import logging
from datetime import UTC, datetime
from itertools import groupby
from pathlib import Path
from typing import Literal

import polars as pl
from pydantic import BaseModel, ConfigDict
from redis.exceptions import RedisError
from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_engine
from app.core.policy import get_policy
from app.core.redis import get_queue
from app.models import Case, CaseExplanation, Dataset, Finding, FindingRaw, Job
from app.services.detect import rules_engine
from app.services.ingest.job import fail, progress
from app.services.llm import cache, client
from app.services.llm.pii import Masker

log = logging.getLogger(__name__)
TASK = "app.workers.tasks.explain_cases"
TIMEOUT = 900
TEMPLATE_VERSION = "explain-v1"  # bump when the prompt or fact sheet changes
TOP_N = 50
BATCH = 5
TXNS_PER_CASE = 5
NO_KEY = "Skipped: set ANTHROPIC_API_KEY to get plain-English explanations"

SYSTEM = """You explain potential anomalies found in a company's accounting data to an auditor.

Rules:
- Use only the facts given. Do not invent amounts, dates, people, policies or events.
- Call each case a "potential anomaly" or "unusual". Never say fraud, theft, embezzlement or
  any word that accuses someone: the auditor decides that.
- Tokens such as EMP_3F09A1 or VEN_77C2D0 stand for real employees and vendors. Copy them
  exactly; never guess who they are.
- why_flagged: the concrete facts that triggered the detectors, with numbers.
- possible_innocent_reasons: realistic ordinary explanations (at least one).
- suggested_next_step: one concrete check the auditor can do, such as which document to pull.
- confidence: how strong the evidence is (high when a deterministic rule matched exactly).
- Return one explanation per case, with its case_ref unchanged. Plain English, no markdown."""

# what the non-rule detectors look for, in the words of the README
DETECTORS = {
    "peer_z": "amount far above its peers (same account and vendor, or department and type)",
    "frequency": "many more transactions in a day than this vendor or employee usually has",
    "round_amount": "a whole-hundred amount from someone who almost never uses them",
    "benford": "first digits of this entity's amounts break Benford's law",
    "dept_drift": "a department's month far above its usual spend",
    "isolation_forest": "machine learning found the transaction unusual across many features",
}
TXN_FIELDS = {
    "gl_lines": [
        "txn_id",
        "posting_date",
        "amount",
        "gl_account",
        "gl_account_name",
        "department",
        "vendor_id",
        "vendor_name",
        "invoice_number",
        "created_by",
        "approved_by",
        "description",
    ],
    "expenses": [
        "claim_id",
        "expense_date",
        "submit_date",
        "amount",
        "gl_account",
        "merchant_clean",
        "merchant_category",
        "expense_type",
        "department",
        "employee_id",
        "employee_name",
        "receipt_present",
        "mileage_km",
        "city",
    ],
}


class Explanation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_ref: str
    title: str
    explanation: str
    why_flagged: list[str]
    possible_innocent_reasons: list[str]
    suggested_next_step: str
    confidence: Literal["low", "medium", "high"]


class Explanations(BaseModel):
    model_config = ConfigDict(extra="forbid")

    explanations: list[Explanation]


def _transactions(folder: Path, txn_ids: list[str]) -> dict[str, dict]:
    rows = {}
    for table, fields in TXN_FIELDS.items():
        path = folder / f"{table}.parquet"
        if not path.exists():
            continue
        frame = pl.scan_parquet(path)
        present = [f for f in fields if f in frame.collect_schema()]
        found = frame.select(present).filter(pl.col(present[0]).is_in(txn_ids)).collect()
        rows |= {r[present[0]]: r for r in found.iter_rows(named=True)}
    return rows


def fact_sheets(db: Session, dataset: Dataset, cases: list[Case]) -> dict[int, dict]:
    """case id -> the facts an explanation may use (not masked yet)."""
    findings = db.scalars(
        select(Finding)
        .where(Finding.case_id.in_([c.id for c in cases]))
        .order_by(Finding.risk_score.desc())
    ).all()
    txn_ids = [f.txn_id for f in findings]
    raw: dict[str, list[FindingRaw]] = {}
    for hit in db.scalars(
        select(FindingRaw).where(
            FindingRaw.dataset_id == dataset.id, FindingRaw.txn_id.in_(txn_ids)
        )
    ):
        raw.setdefault(hit.txn_id, []).append(hit)
    rows = _transactions(Path(dataset.parquet_path), txn_ids)
    rules = {r.name: f"{r.title}: {r.description}" for r in rules_engine.load_rules()}
    by_case: dict[int, list[Finding]] = {}
    for finding in findings:
        by_case.setdefault(finding.case_id, []).append(finding)

    sheets = {}
    for case in cases:
        members = by_case.get(case.id, [])
        sheets[case.id] = {
            "pattern": case.pattern,
            "what_the_detector_checks": rules.get(case.pattern) or DETECTORS.get(case.pattern),
            "entity": case.entity,
            "exposure": str(case.exposure),
            "transactions_in_case": len(members),
            "transactions": [
                {
                    "fields": rows.get(f.txn_id, {"txn_id": f.txn_id}),
                    "detectors": [
                        {
                            "name": h.detector_name,
                            "severity": h.severity,
                            "exposure": str(h.exposure),
                            "details": h.details,
                        }
                        for h in raw.get(f.txn_id, [])
                    ],
                }
                for f in members[:TXNS_PER_CASE]
            ],
            "policy": get_policy().model_dump(),
        }
    return sheets


def explain(db: Session, dataset: Dataset, top_n: int = TOP_N) -> dict:
    """Explain the dataset's top cases; returns counts of what was cached, asked and stored."""
    if not client.available():
        return {"skipped": NO_KEY}
    cases = db.scalars(
        select(Case)
        .where(Case.dataset_id == dataset.id)
        .order_by(Case.risk_score.desc(), Case.id)
        .limit(top_n)
    ).all()
    masker = Masker.for_dataset(Path(dataset.parquet_path))
    sheets = {cid: masker.mask(sheet) for cid, sheet in fact_sheets(db, dataset, cases).items()}
    keys = {cid: cache.key(TEMPLATE_VERSION, sheet) for cid, sheet in sheets.items()}

    answers: dict[int, dict] = {}
    for cid, cache_key in keys.items():
        if (hit := cache.get(db, cache_key)) is not None:
            answers[cid] = hit
    cached = len(answers)

    todo = [c for c in cases if c.id not in answers]
    calls = 0
    model = get_settings().llm_model
    for _, group in groupby(sorted(todo, key=lambda c: c.pattern), key=lambda c: c.pattern):
        group = list(group)
        for start in range(0, len(group), BATCH):
            batch = group[start : start + BATCH]
            refs = {f"C{i + 1}": case.id for i, case in enumerate(batch)}
            facts = {"cases": [{"case_ref": ref} | sheets[cid] for ref, cid in refs.items()]}
            try:
                result = client.ask(SYSTEM, facts, Explanations)
            except client.LLMError as error:
                log.warning("explanations for %s cases skipped: %s", len(batch), error)
                continue
            finally:
                calls += 1
            for item in result.explanations:
                cid = refs.get(item.case_ref)
                if cid is None or cid in answers:
                    continue  # a ref we didn't send, or a duplicate
                answers[cid] = item.model_dump(exclude={"case_ref"})
                cache.put(db, keys[cid], answers[cid], model)

    db.execute(delete(CaseExplanation).where(CaseExplanation.case_id.in_(list(answers))))
    if answers:
        db.execute(
            insert(CaseExplanation),
            [
                {"case_id": cid, "explanation": masker.unmask(answer), "model": model}
                for cid, answer in answers.items()
            ],
        )
    db.commit()
    return {"cases": len(cases), "cached": cached, "calls": calls, "explained": len(answers)}


def start(db: Session, dataset: Dataset) -> Job:
    """Queue the explanation job. Raises RedisError if the queue is unreachable."""
    job = Job(type="explain", dataset_id=dataset.id)
    db.add(job)
    db.commit()
    try:
        get_queue().enqueue(TASK, job.id, job_timeout=TIMEOUT)
    except RedisError:
        fail(db, job, "The job queue is unavailable")
        raise
    return job


def run(job_id: int, top_n: int = TOP_N) -> None:
    with Session(get_engine()) as db:
        job = db.get(Job, job_id)
        if job is None:
            return
        dataset = db.get(Dataset, job.dataset_id)
        job.status, job.started_at = "running", datetime.now(UTC)
        progress(db, job, 5)
        try:
            result = explain(db, dataset, top_n)
            log.info("dataset %s explanations: %s", dataset.id, result)
            job.note = result.get("skipped") or (
                f"{result['explained']} of {result['cases']} cases explained "
                f"({result['cached']} from cache, {result['calls']} API calls)"
            )
            job.status, job.progress, job.finished_at = "finished", 100, datetime.now(UTC)
            db.commit()
        except Exception as error:
            db.rollback()
            fail(db, job, f"Explanations failed ({type(error).__name__}); see the worker log")
            raise
