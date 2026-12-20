from __future__ import annotations

from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict

T = TypeVar("T")

Difficulty = Literal["beginner", "intermediate", "advanced"]
ArrangementType = Literal["chords", "chords_lyrics", "tab", "fingerstyle", "bass"]
SpellingOption = Literal["auto", "sharp", "flat"]
NamingOption = Literal["standard", "latin", "german"]


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class StrictInput(BaseModel):
    """Request bodies reject unknown fields (protection against mass assignment)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int
    pages: int


class Message(BaseModel):
    message: str
