from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.core.security import DUMMY_HASH, create_access_token, password_hash
from app.models import User

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105 (not a password)


class Me(BaseModel):
    email: str
    role: str


# shortcut: no rate limit on login yet, add it with the Day 14 hardening.
@router.post("/login")
def login(body: LoginRequest, db: DbSession) -> Token:
    user = db.scalar(select(User).where(User.email == body.email.strip().lower()))
    valid = password_hash.verify(body.password, user.password_hash if user else DUMMY_HASH)
    if not (user and valid and user.is_active):
        raise HTTPException(401, "Wrong email or password")
    return Token(access_token=create_access_token(user.id))


@router.get("/me")
def me(user: CurrentUser) -> Me:
    return Me(email=user.email, role=user.role)
