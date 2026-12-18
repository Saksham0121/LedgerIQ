from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.core import limits
from app.core.config import get_settings
from app.core.security import DUMMY_HASH, create_access_token, password_hash
from app.models import User
from app.services import audit

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105 (not a password)


class DemoAccount(BaseModel):
    email: str
    password: str


class Me(BaseModel):
    email: str
    role: str


LOGIN_LIMIT = (10, 300)  # attempts per address per 5 minutes


@router.post("/login")
def login(body: LoginRequest, request: Request, db: DbSession) -> Token:
    ip = limits.client_ip(request)
    limits.check(f"login:{ip}", *LOGIN_LIMIT)
    email = body.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    valid = password_hash.verify(body.password, user.password_hash if user else DUMMY_HASH)
    if not (user and valid and user.is_active):
        audit.record(db, user, "login_failed", email=email[:254], ip=ip)
        db.commit()
        raise HTTPException(401, "Wrong email or password")
    audit.record(db, user, "login", ip=ip)
    db.commit()
    return Token(access_token=create_access_token(user.id))


@router.get("/me")
def me(user: CurrentUser) -> Me:
    return Me(email=user.email, role=user.role)


@router.get("/demo")
def demo_account() -> DemoAccount:
    """The shared read-only login a public demo shows on its sign-in page; 404 elsewhere."""
    settings = get_settings()
    if not (settings.demo_mode and settings.demo_email and settings.demo_password):
        raise HTTPException(404, "This server has no demo account")
    return DemoAccount(
        email=settings.demo_email.strip().lower(),
        password=settings.demo_password.get_secret_value(),
    )
