from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.api.deps import CurrentUser, DbSession, Editor
from app.models import Suppression, User
from app.services import audit

router = APIRouter(prefix="/suppressions", tags=["suppressions"])


class SuppressionIn(BaseModel):
    entity: str = Field(min_length=1, max_length=200)
    pattern: str = Field(min_length=1, max_length=100)


class SuppressionOut(SuppressionIn):
    id: int
    created_by: str | None


@router.get("")
def list_suppressions(db: DbSession, user: CurrentUser) -> list[SuppressionOut]:
    """Vendor or employee + pattern pairs that analyses no longer flag."""
    rows = db.execute(
        select(Suppression, User.email)
        .outerjoin(User, User.id == Suppression.created_by)
        .order_by(Suppression.id.desc())
    )
    return [
        SuppressionOut(id=s.id, entity=s.entity, pattern=s.pattern, created_by=email)
        for s, email in rows
    ]


@router.post("", status_code=201)
def add_suppression(body: SuppressionIn, db: DbSession, user: Editor) -> SuppressionOut:
    """Applies from the next analysis on. Adding a pair twice is harmless."""
    db.execute(
        insert(Suppression)
        .values(entity=body.entity, pattern=body.pattern, created_by=user.id)
        .on_conflict_do_nothing(index_elements=["entity", "pattern"])
    )
    audit.record(db, user, "suppression_add", entity=body.entity, pattern=body.pattern)
    db.commit()
    row = db.scalar(
        select(Suppression).where(
            Suppression.entity == body.entity, Suppression.pattern == body.pattern
        )
    )
    creator = db.get(User, row.created_by) if row.created_by else None
    return SuppressionOut(
        id=row.id, entity=row.entity, pattern=row.pattern, created_by=creator and creator.email
    )


@router.delete("/{suppression_id}", status_code=204)
def remove_suppression(suppression_id: int, db: DbSession, user: Editor) -> Response:
    row = db.get(Suppression, suppression_id) if 0 < suppression_id < 2**31 else None
    if row is None:
        raise HTTPException(404, "Suppression not found")
    audit.record(db, user, "suppression_remove", entity=row.entity, pattern=row.pattern)
    db.delete(row)
    db.commit()
    return Response(status_code=204)
