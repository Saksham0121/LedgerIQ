from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.core.security import read_access_token
from app.models import User

bearer = HTTPBearer(auto_error=False)
DbSession = Annotated[Session, Depends(get_db)]


def get_current_user(
    db: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> User:
    if not get_settings().auth_required:
        admins = select(User).where(User.role == "admin", User.is_active).order_by(User.id)
        if admin := db.scalar(admins.limit(1)):
            return admin
    user_id = read_access_token(credentials.credentials) if credentials else None
    # Role and active flag come from the database, so changes apply to existing tokens.
    user = db.get(User, user_id) if user_id is not None else None
    if user is None or not user.is_active:
        raise HTTPException(401, "Not authenticated", headers={"WWW-Authenticate": "Bearer"})
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_role(*roles: str):
    def check(user: CurrentUser) -> User:
        if user.role not in roles:
            raise HTTPException(403, "Not allowed for your role")
        return user

    return check


Admin = Annotated[User, Depends(require_role("admin"))]
Editor = Annotated[User, Depends(require_role("admin", "reviewer"))]  # viewers only read
