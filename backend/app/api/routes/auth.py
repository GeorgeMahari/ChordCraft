from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import delete, or_, select

from app.api.deps import CurrentUser, DbSession, OptionalUser
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.ratelimit import rate_limit
from app.core.security import (
    SESSION_COOKIE,
    clear_session_cookie,
    hash_password,
    hash_token,
    new_token,
    set_session_cookie,
    verify_password,
)
from app.db.models import AuthSession, User
from app.schemas.common import Message
from app.schemas.users import LoginInput, PrivateUser, RegisterInput

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Equalizes timing between "unknown user" and "wrong password".
_DUMMY_HASH = hash_password("timing-equalizer-password-1")


def _start_session(db: DbSession, user: User, response: Response) -> None:
    token = new_token()
    expires = datetime.now(timezone.utc) + timedelta(hours=get_settings().session_hours)
    db.add(AuthSession(user_id=user.id, token_hash=hash_token(token), expires_at=expires))
    db.commit()
    set_session_cookie(response, token)


@router.post("/register", response_model=PrivateUser, status_code=201, dependencies=[Depends(rate_limit("register", 5, 600))])
def register(payload: RegisterInput, db: DbSession, response: Response) -> User:
    email = payload.email.lower()
    existing = db.scalar(select(User).where(or_(User.username == payload.username, User.email == email)))
    if existing is not None:
        field = "username" if existing.username == payload.username else "email"
        message = "Numele de utilizator este deja folosit." if field == "username" else "Adresa de email este deja înregistrată."
        raise AppError(409, "account_exists", message, {"field": field})
    user = User(username=payload.username, email=email, password_hash=hash_password(payload.password))
    db.add(user)
    db.commit()
    _start_session(db, user, response)
    return user


@router.post("/login", response_model=PrivateUser, dependencies=[Depends(rate_limit("login", 10, 300))])
def login(payload: LoginInput, db: DbSession, response: Response) -> User:
    login_value = payload.login.strip()
    user = db.scalar(select(User).where(or_(User.username == login_value, User.email == login_value.lower())))
    if user is None:
        verify_password(_DUMMY_HASH, payload.password)
        raise AppError(401, "invalid_credentials", "Nume de utilizator sau parolă incorectă.")
    if not verify_password(user.password_hash, payload.password):
        raise AppError(401, "invalid_credentials", "Nume de utilizator sau parolă incorectă.")
    _start_session(db, user, response)
    return user


@router.post("/logout", response_model=Message)
def logout(request: Request, response: Response, db: DbSession) -> Message:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        db.execute(delete(AuthSession).where(AuthSession.token_hash == hash_token(token)))
        db.commit()
    clear_session_cookie(response)
    return Message(message="Te-ai deconectat.")


@router.get("/me", response_model=PrivateUser | None)
def me(user: OptionalUser) -> User | None:
    """Current user, or null for anonymous visitors (also issues the CSRF cookie)."""
    return user


@router.post("/logout-all", response_model=Message)
def logout_all(user: CurrentUser, response: Response, db: DbSession) -> Message:
    db.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
    db.commit()
    clear_session_cookie(response)
    return Message(message="Toate sesiunile au fost închise.")
