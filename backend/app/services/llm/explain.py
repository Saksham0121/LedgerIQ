"""Plain-English explanations for the top cases, from facts only (never the raw dataset).

Each case is turned into a small fact sheet (what the detectors found, key fields of its
transactions, policy values), masked, and looked up in the LLM cache. The cases not cached yet
are sent a batch at a time, similar cases together and the riskiest pattern first.
"""

import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict
from redis.exceptions import RedisError
from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from app.core.db import get_engine
from app.core.policy import get_policy
from app.core.redis import LLM_QUEUE, get_queue
from app.models import Case, CaseExplanation, Dataset, Finding, FindingRaw, Job
from app.services import consolidate
from app.services.detect import rules_engine
from app.services.ingest.job import fail, progress
from app.services.llm import cache, client
from app.services.llm.pii import Masker

log = logging.getLogger(__name__)
TASK = "app.workers.tasks.explain_cases"
TIMEOUT = 900
TEMPLATE_VERSION = "explain-v2"  # bump when the prompt or fact sheet changes
TOP_N = 50
BATCH = 8  # the top 50 take 7 calls: the free Gemini tier allows 20 a day
TXNS_PER_CASE = 5
NO_KEY = "Skipped: set ANTHROPIC_API_KEY or GEMINI_API_KEY to get plain-English explanations"

SYSTEM = """You explain potential anomalies found in a company's accounting data to an auditor.

Rules:
- Use only the facts given. Do not invent amounts, dates, people, policies or events.
- Call each case a "potential anomaly" or "unusual". Never say fraud, theft, embezzlement or
  any word that accuses someone: the auditor decides that.
- Tokens such as EMP_3F09A1 or VEN_77C2D0 stand for real employees and vendors. Copy them
  exactly; never guess who they are.
- title: under 12 words, in sentence case, naming what is unusual. Leave out "potential anomaly".
- Write amounts as money, like $1,234.50.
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
    rows = consolidate.transaction_rows(Path(dataset.parquet_path), txn_ids, TXN_FIELDS)
    rules = {r.name: f"{r.title}: {r.description}" for r in rules_engine.all_rules()}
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

    answers = {cid: hit for cid, k in keys.items() if (hit := cache.get(db, k)) is not None}
    cached = len(answers)
    _store(db, masker, answers)

    todo = [c for c in cases if c.id not in answers]
    patterns = list(dict.fromkeys(c.pattern for c in todo))  # riskiest first
    ids = [c.id for c in sorted(todo, key=lambda c: patterns.index(c.pattern))]
    batches = [ids[i : i + BATCH] for i in range(0, len(ids), BATCH)]
    calls, problem = 0, None
    while batches:
        failed = []
        for batch in batches:
            refs = {f"C{i + 1}": cid for i, cid in enumerate(batch)}
            facts = {"cases": [{"case_ref": ref} | sheets[cid] for ref, cid in refs.items()]}
            calls += 1
            try:
                result = client.ask(SYSTEM, facts, Explanations, max_tokens=16_000)
            except client.LLMError as error:
                log.warning("explanations for %s cases failed: %s", len(batch), error)
                problem = str(error)
                if isinstance(error, client.QuotaError):
                    failed = batches  # ends the loop below too
                    break
                failed.append(batch)
                continue
            new = {
                refs[item.case_ref]: item.model_dump(exclude={"case_ref"})
                for item in result.explanations
                if item.case_ref in refs
            }
            for cid, answer in new.items():
                cache.put(db, keys[cid], answer, client.model_name())
            # stored batch by batch: a time-out later must not lose answers already paid for
            _store(db, masker, new)
            answers |= new
        # an overloaded API fails some batches: try those again, unless nothing got through
        batches = failed if len(failed) < len(batches) else []
    result = {"cases": len(cases), "cached": cached, "calls": calls, "explained": len(answers)}
    return result | {"problem": problem} if len(answers) < len(cases) and problem else result


def _store(db: Session, masker: Masker, answers: dict[int, dict]) -> None:
    if answers:
        db.execute(delete(CaseExplanation).where(CaseExplanation.case_id.in_(list(answers))))
        db.execute(
            insert(CaseExplanation),
            [
                {
                    "case_id": cid,
                    "explanation": masker.unmask(answer),
                    "model": client.model_name(),
                }
                for cid, answer in answers.items()
            ],
        )
    db.commit()


def start(db: Session, dataset: Dataset) -> Job:
    """Queue the explanation job. Raises RedisError if the queue is unreachable."""
    job = Job(type="explain", dataset_id=dataset.id)
    db.add(job)
    db.commit()
    try:
        get_queue(LLM_QUEUE).enqueue(TASK, job.id, job_timeout=TIMEOUT)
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
                + (f". {result['problem']}" if "problem" in result else "")
            )
            job.status, job.progress, job.finished_at = "finished", 100, datetime.now(UTC)
            db.commit()
        except Exception as error:
            db.rollback()
            fail(db, job, f"Explanations failed ({type(error).__name__}); see the worker log")
            raise
