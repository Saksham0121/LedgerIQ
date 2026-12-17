"""Who did what: one audit_log row per user action, committed with the action itself."""

from sqlalchemy.orm import Session

from app.models import AuditLog, User


def record(db: Session, user: User | None, action: str, **details) -> None:
    """Adds the row; the caller's commit saves it together with what it describes."""
    db.add(AuditLog(user_id=user.id if user else None, action=action, details=details))
