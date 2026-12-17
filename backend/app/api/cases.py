from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import exists, func, or_, select

from app.api.datasets import get_dataset
from app.api.deps import CurrentUser, DbSession, Editor
from app.models import Case, CaseExplanation, Feedback, Finding, FindingRaw, User
from app.services import audit, consolidate

router = APIRouter(prefix="/cases", tags=["cases"])
SORTS = {
    "-risk": Case.risk_score.desc(),
    "risk": Case.risk_score.asc(),
    "-exposure": Case.exposure.desc(),
    "exposure": Case.exposure.asc(),
}


class CaseOut(BaseModel):
    id: int
    pattern: str
    entity: str
    severity: str
    department: str | None
    risk_score: float
    exposure: Decimal
    status: str
    findings: int
    detectors: list[str]
    title: str | None  # from the explanation, when there is one


class CasePage(BaseModel):
    items: list[CaseOut]
    total: int
    limit: int
    offset: int


@router.get("")
def list_cases(
    db: DbSession,
    user: CurrentUser,
    dataset_id: int,
    severity: Literal["low", "medium", "high"] | None = None,
    detector: str | None = Query(None, max_length=100),
    department: str | None = Query(None, max_length=100),
    entity: str | None = Query(None, max_length=200, description="vendor or employee ID"),
    min_exposure: Annotated[Decimal | None, Query(ge=0)] = None,
    max_exposure: Annotated[Decimal | None, Query(ge=0)] = None,
    status: Literal["open", "confirmed", "dismissed", "needs_info"] | None = None,
    sort: Literal["-risk", "risk", "-exposure", "exposure"] = "-risk",
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> CasePage:
    get_dataset(db, dataset_id)
    filters = [Case.dataset_id == dataset_id]
    for column, value in (
        (Case.severity, severity),
        # the overview groups cases with no department under "unknown"
        (func.coalesce(Case.department, "unknown"), department),
        (Case.entity, entity),
        (Case.status, status),
    ):
        if value is not None:
            filters.append(column == value)
    if min_exposure is not None:
        filters.append(Case.exposure >= min_exposure)
    if max_exposure is not None:
        filters.append(Case.exposure <= max_exposure)
    if detector:
        badge = exists().where(Finding.case_id == Case.id, Finding.detectors.contains([detector]))
        filters.append(or_(Case.pattern == detector, badge))

    total = db.scalar(select(func.count()).select_from(Case).where(*filters))
    rows = db.execute(
        select(Case, CaseExplanation.explanation["title"].astext)
        .outerjoin(CaseExplanation, CaseExplanation.case_id == Case.id)
        .where(*filters)
        .order_by(SORTS[sort], Case.id)
        .limit(limit)
        .offset(offset)
    ).all()
    badges: dict[int, set[str]] = {}
    counts: dict[int, int] = {}
    for case_id, detectors in db.execute(
        select(Finding.case_id, Finding.detectors).where(
            Finding.case_id.in_([case.id for case, _ in rows])
        )
    ):
        badges.setdefault(case_id, set()).update(detectors)
        counts[case_id] = counts.get(case_id, 0) + 1
    items = [
        CaseOut(
            id=case.id,
            pattern=case.pattern,
            entity=case.entity,
            severity=case.severity,
            department=case.department,
            risk_score=case.risk_score,
            exposure=case.exposure,
            status=case.status,
            findings=counts.get(case.id, 0),
            detectors=sorted(badges.get(case.id, ())),
            title=title,
        )
        for case, title in rows
    ]
    return CasePage(items=items, total=total, limit=limit, offset=offset)


def find_case(db, case_id: int) -> Case:
    case = db.get(Case, case_id) if 0 < case_id < 2**31 else None
    if case is None:
        raise HTTPException(404, "Case not found")
    return case


@router.get("/{case_id}")
def case_detail(case_id: int, db: DbSession, user: CurrentUser) -> dict:
    """Everything for the case page: its transactions with each detector's details (SHAP reasons
    included), the transactions they were matched against, the explanation and the reviews."""
    case = find_case(db, case_id)
    dataset = get_dataset(db, case.dataset_id)
    findings = db.scalars(
        select(Finding).where(Finding.case_id == case.id).order_by(Finding.risk_score.desc())
    ).all()
    ids = [f.txn_id for f in findings]
    hits: dict[str, list[FindingRaw]] = {}
    for hit in db.scalars(
        select(FindingRaw).where(FindingRaw.dataset_id == dataset.id, FindingRaw.txn_id.in_(ids))
    ):
        hits.setdefault(hit.txn_id, []).append(hit)
    matched = {
        h.details["matched_txn_id"]
        for found in hits.values()
        for h in found
        if isinstance(h.details.get("matched_txn_id"), str)
    }
    rows = consolidate.transaction_rows(Path(dataset.parquet_path), ids + sorted(matched))
    explanation = db.scalar(select(CaseExplanation).where(CaseExplanation.case_id == case.id))
    return {
        "id": case.id,
        "dataset_id": case.dataset_id,
        "pattern": case.pattern,
        "entity": case.entity,
        "severity": case.severity,
        "department": case.department,
        "risk_score": case.risk_score,
        "exposure": case.exposure,
        "status": case.status,
        "explanation": explanation.explanation if explanation else None,
        "feedback": [
            {"decision": f.decision, "comment": f.comment, "by": email, "at": f.created_at}
            for f, email in db.execute(
                select(Feedback, User.email)
                .outerjoin(User, User.id == Feedback.user_id)
                .where(Feedback.case_id == case.id)
                .order_by(Feedback.id.desc())
            )
        ],
        "findings": [
            {
                "txn_id": f.txn_id,
                "risk_score": f.risk_score,
                "exposure": f.exposure,
                "detectors": f.detectors,
                "transaction": rows.get(f.txn_id),
                "hits": [
                    {
                        "detector": h.detector,
                        "detector_name": h.detector_name,
                        "score": h.score,
                        "severity": h.severity,
                        "exposure": h.exposure,
                        "details": h.details,
                    }
                    for h in hits.get(f.txn_id, [])
                ],
                "matched": [
                    rows[h.details["matched_txn_id"]]
                    for h in hits.get(f.txn_id, [])
                    if h.details.get("matched_txn_id") in rows
                ],
            }
            for f in findings
        ],
    }


class FeedbackBody(BaseModel):
    decision: Literal["confirm", "dismiss", "needs_info"]
    comment: str | None = Field(None, max_length=2000)


@router.post("/{case_id}/feedback", status_code=201)
def give_feedback(case_id: int, body: FeedbackBody, db: DbSession, user: Editor) -> dict:
    """A reviewer's decision. It sets the case status, survives re-runs and tunes the weights."""
    case = find_case(db, case_id)
    found = db.execute(select(Finding.txn_id, Finding.detectors).where(Finding.case_id == case.id))
    txn_ids, detectors = set(), set()
    for txn_id, names in found:
        txn_ids.add(txn_id)
        detectors.update(names)
    db.add(
        Feedback(
            case_id=case.id,
            dataset_id=case.dataset_id,
            pattern=case.pattern,
            entity=case.entity,
            detectors=sorted(detectors),
            txn_ids=sorted(txn_ids),
            user_id=user.id,
            decision=body.decision,
            comment=(body.comment or "").strip() or None,
        )
    )
    case.status = consolidate.STATUS[body.decision]
    audit.record(db, user, "feedback", case_id=case.id, decision=body.decision)
    db.commit()
    return {"status": case.status}
