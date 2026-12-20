from __future__ import annotations

from datetime import datetime

from pydantic import EmailStr, Field, field_validator

from app.schemas.common import ORMModel, StrictInput


class RegisterInput(StrictInput):
    username: str = Field(min_length=3, max_length=32, pattern=r"^[A-Za-z0-9_.-]+$")
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)

    @field_validator("password")
    @classmethod
    def password_strength(cls, value: str) -> str:
        if value.isdigit() or value.isalpha():
            raise ValueError("Parola trebuie să conțină atât litere, cât și cifre sau simboluri.")
        return value


class LoginInput(StrictInput):
    login: str = Field(min_length=1, max_length=254, description="Nume de utilizator sau email")
    password: str = Field(min_length=1, max_length=128)


class ProfileUpdate(StrictInput):
    display_name: str | None = Field(default=None, max_length=64)
    bio: str | None = Field(default=None, max_length=500)


class PublicUser(ORMModel):
    id: int
    username: str
    display_name: str | None
    bio: str | None
    created_at: datetime


class PrivateUser(PublicUser):
    email: str
    role: str
