"""Management commands.

    python -m app.cli init-db                 apply database migrations (creates the DB if missing)
    python -m app.cli seed                    insert demo content (idempotent)
    python -m app.cli backup                  copy the SQLite database to data/backups/
    python -m app.cli reset-db --confirm RESET   delete ALL data and recreate an empty database
    python -m app.cli promote <username>      grant the moderator role
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import select

from app.core.config import get_settings
from app.db.models import User
from app.db.session import session_factory

BACKEND_DIR = Path(__file__).resolve().parents[1]


def alembic_config() -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.set_main_option("sqlalchemy.url", get_settings().sqlalchemy_url)
    return config


def init_db() -> None:
    get_settings().ensure_dirs()
    command.upgrade(alembic_config(), "head")
    print(f"Baza de date este la zi: {get_settings().sqlalchemy_url}")


def seed() -> None:
    from app.seed import seed as run_seed

    with session_factory()() as db:
        count = run_seed(db)
    print(f"Date demonstrative: {count} aranjamente noi adăugate.")


def _sqlite_path() -> Path:
    url = get_settings().sqlalchemy_url
    if not url.startswith("sqlite:///"):
        raise SystemExit("Comanda este disponibilă doar pentru SQLite.")
    return Path(url.removeprefix("sqlite:///"))


def backup() -> Path:
    settings = get_settings()
    settings.ensure_dirs()
    source = _sqlite_path()
    if not source.exists():
        raise SystemExit("Baza de date nu există încă.")
    target = settings.backup_dir / f"chordcraft-{datetime.now():%Y%m%d-%H%M%S}.db"
    with sqlite3.connect(source) as src, sqlite3.connect(target) as dst:
        src.backup(dst)  # consistent online copy (safe while the server runs)
    print(f"Copie de siguranță creată: {target}")
    return target


def reset_db(confirm: str | None) -> None:
    if confirm != "RESET":
        raise SystemExit("Refuzat. Pentru a șterge TOATE datele rulează: python -m app.cli reset-db --confirm RESET")
    path = _sqlite_path()
    if path.exists():
        backup()
        for suffix in ("", "-wal", "-shm"):
            Path(str(path) + suffix).unlink(missing_ok=True)
    init_db()
    print("Baza de date a fost reinițializată (o copie a fost salvată în backups/).")


def promote(username: str) -> None:
    with session_factory()() as db:
        user = db.scalar(select(User).where(User.username == username))
        if user is None:
            raise SystemExit(f"Utilizatorul {username!r} nu există.")
        user.role = "moderator"
        db.commit()
    print(f"{username} este acum moderator.")


def main(argv: list[str] | None = None) -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")  # Windows consoles default to cp1252
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init-db")
    sub.add_parser("seed")
    sub.add_parser("backup")
    reset = sub.add_parser("reset-db")
    reset.add_argument("--confirm")
    prom = sub.add_parser("promote")
    prom.add_argument("username")
    args = parser.parse_args(argv)
    if args.cmd == "init-db":
        init_db()
    elif args.cmd == "seed":
        seed()
    elif args.cmd == "backup":
        backup()
    elif args.cmd == "reset-db":
        reset_db(args.confirm)
    elif args.cmd == "promote":
        promote(args.username)


if __name__ == "__main__":
    sys.exit(main())
