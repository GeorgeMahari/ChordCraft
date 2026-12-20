"""Shared FastAPI dependencies: database session and current user resolution."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.security import SESSION_COOKIE, hash_token
from app.db.models import AuthSession, User
from app.db.session import get_db

DbSession = Annotated[Session, Depends(get_db)]


def _aware(value: datetime) -> datetime:
    # SQLite returns naive datetimes; values are always written in UTC.
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def get_optional_user(request: Request, db: DbSession) -> User | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    session = db.scalar(select(AuthSession).where(AuthSession.token_hash == hash_token(token)))
    if session is None:
        return None
    if _aware(session.expires_at) < datetime.now(timezone.utc):
        db.delete(session)
        db.commit()
        return None
    return session.user


def get_current_user(user: Annotated[User | None, Depends(get_optional_user)]) -> User:
    if user is None:
        raise AppError(401, "unauthorized", "Trebuie să fii autentificat pentru această acțiune.")
    return user


def get_moderator(user: Annotated[User, Depends(get_current_user)]) -> User:
    if user.role != "moderator":
        raise AppError(403, "forbidden", "Acțiune rezervată moderatorilor.")
    return user


OptionalUser = Annotated[User | None, Depends(get_optional_user)]
CurrentUser = Annotated[User, Depends(get_current_user)]
Moderator = Annotated[User, Depends(get_moderator)]
