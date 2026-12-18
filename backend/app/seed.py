"""Create the first admin: `python -m app.seed`. Never changes an existing admin.
In demo mode it also creates (or updates) the read-only demo login."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_engine
from app.core.security import password_hash
from app.models import User


def seed_admin(db: Session, email: str | None, password: str | None) -> str:
    email = (email or "").strip().lower()
    if "@" not in email:
        raise SystemExit("Set ADMIN_EMAIL in .env")
    if db.scalar(select(User).where(User.email == email)):
        return f"{email} already exists, left unchanged"
    if not password or len(password) < 12 or "CHANGE_ME" in password:
        raise SystemExit("Set ADMIN_PASSWORD in .env (at least 12 characters)")
    db.add(User(email=email, password_hash=password_hash.hash(password), role="admin"))
    db.commit()
    return f"created admin {email}"


def main() -> None:
    settings = get_settings()
    password = settings.admin_password.get_secret_value() if settings.admin_password else None
    with Session(get_engine()) as db:
        print(seed_admin(db, settings.admin_email, password))
        if settings.demo_mode:
            from app import demo

            print(f"demo login {demo.ensure_user(db).email} ready")


if __name__ == "__main__":
    main()
