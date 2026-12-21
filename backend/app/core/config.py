"""Application configuration loaded from environment variables and `.env`."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]
BRANDING_FILE = PROJECT_ROOT / "branding.json"


def load_branding() -> dict[str, str]:
    """Read the central branding file shared by the frontend and backend."""
    try:
        return json.loads(BRANDING_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"name": "ChordCraft", "tagline": "", "description": ""}


def normalize_database_url(url: str) -> str:
    """Use the psycopg 3 driver for PostgreSQL URLs as Supabase and most hosts give them."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url.removeprefix(prefix)
    return url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    env: str = Field(default="development", alias="CHORDCRAFT_ENV")
    data_dir: Path = Field(default=Path("data"), alias="CHORDCRAFT_DATA_DIR")
    database_url: str | None = Field(default=None, alias="CHORDCRAFT_DATABASE_URL")
    # Optional: a more privileged login used only by migrations (on Supabase, the table owner),
    # while the running app uses a role that can only read and write rows.
    migration_database_url: str | None = Field(default=None, alias="CHORDCRAFT_MIGRATION_DATABASE_URL")
    cors_origins: str = Field(
        default="http://localhost:5173,http://127.0.0.1:5173", alias="CHORDCRAFT_CORS_ORIGINS"
    )
    cookie_secure: bool = Field(default=False, alias="CHORDCRAFT_COOKIE_SECURE")
    session_hours: int = Field(default=336, alias="CHORDCRAFT_SESSION_HOURS")
    max_upload_mb: int = Field(default=80, alias="CHORDCRAFT_MAX_UPLOAD_MB")
    max_analysis_seconds: int = Field(default=600, alias="CHORDCRAFT_MAX_ANALYSIS_SECONDS")
    analysis_workers: int = Field(default=1, alias="CHORDCRAFT_ANALYSIS_WORKERS")
    models_dir_override: Path | None = Field(default=None, alias="CHORDCRAFT_MODELS_DIR")
    youtube_api_key: str | None = Field(default=None, alias="YOUTUBE_API_KEY")
    expose_system_info: bool = Field(default=True, alias="CHORDCRAFT_EXPOSE_SYSTEM_INFO")
    # Max JSON request body for non-upload endpoints.
    max_json_body_kb: int = Field(default=512, alias="CHORDCRAFT_MAX_JSON_BODY_KB")

    @property
    def resolved_data_dir(self) -> Path:
        path = self.data_dir if self.data_dir.is_absolute() else PROJECT_ROOT / self.data_dir
        return path.resolve()

    @property
    def tmp_dir(self) -> Path:
        """Disposable analysis files. Never served publicly."""
        return self.resolved_data_dir / "tmp"

    @property
    def models_dir(self) -> Path:
        """Downloaded pretrained models. Safe to delete; they are fetched again when needed."""
        return self.models_dir_override or self.resolved_data_dir / "models"

    @property
    def backup_dir(self) -> Path:
        return self.resolved_data_dir / "backups"

    @property
    def sqlalchemy_url(self) -> str:
        if self.database_url:
            return normalize_database_url(self.database_url)
        return f"sqlite:///{(self.resolved_data_dir / 'chordcraft.db').as_posix()}"

    @property
    def migration_url(self) -> str:
        if self.migration_database_url:
            return normalize_database_url(self.migration_database_url)
        return self.sqlalchemy_url

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.env.lower() == "production"

    @property
    def youtube_configured(self) -> bool:
        return bool(self.youtube_api_key and self.youtube_api_key.strip())

    def ensure_dirs(self) -> None:
        for directory in (self.resolved_data_dir, self.tmp_dir, self.backup_dir):
            directory.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
