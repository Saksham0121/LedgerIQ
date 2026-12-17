from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import select

from app.api.deps import Admin, DbSession
from app.models import AuditLog, User

router = APIRouter(prefix="/audit", tags=["audit"])


class AuditOut(BaseModel):
    id: int
    at: datetime
    user: str | None
    action: str
    details: dict


@router.get("")
def audit_log(
    db: DbSession,
    user: Admin,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    before: int | None = None,
) -> list[AuditOut]:
    """Newest first. Pass the last id as `before` for the next page."""
    query = select(AuditLog, User.email).outerjoin(User, User.id == AuditLog.user_id)
    if before is not None:
        query = query.where(AuditLog.id < before)
    rows = db.execute(query.order_by(AuditLog.id.desc()).limit(limit))
    return [
        AuditOut(id=a.id, at=a.created_at, user=email, action=a.action, details=a.details)
        for a, email in rows
    ]
