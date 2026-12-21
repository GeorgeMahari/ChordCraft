"""Management commands.

    python -m app.cli init-db                 apply database migrations (creates the DB if missing)
    python -m app.cli seed                    insert demo content (idempotent)
    python -m app.cli backup [--label X]      verified copy of the SQLite database to data/backups/ (rotated)
    python -m app.cli reset-db --confirm RESET   delete ALL data and recreate an empty database
    python -m app.cli promote <username>      grant the moderator role
    python -m app.cli worker-token <name>     make a token for an analysis worker
    python -m app.cli migrate-to-postgres --check | --execute
                                              copy the SQLite data to PostgreSQL (see the command's help)
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import make_url, select

from app.core.config import get_settings
from app.db.models import User
from app.db.session import session_factory

BACKEND_DIR = Path(__file__).resolve().parents[1]


def alembic_config() -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    # configparser treats % as interpolation; URL-encoded passwords contain it.
    config.set_main_option("sqlalchemy.url", get_settings().migration_url.replace("%", "%%"))
    return config


def safe_url(url: str) -> str:
    """The database URL without its password, for messages and logs."""
    return make_url(url).render_as_string(hide_password=True)


PENDING_EXIT_CODE = 3


def pending_migrations() -> tuple[str | None, list[str]]:
    """Current revision of the database and the revisions not yet applied (oldest first)."""
    from alembic.runtime.migration import MigrationContext
    from alembic.script import ScriptDirectory
    from sqlalchemy import create_engine

    config = alembic_config()
    engine = create_engine(get_settings().migration_url)
    try:
        with engine.connect() as connection:
            current = MigrationContext.configure(connection).get_current_revision()
    finally:
        engine.dispose()
    script = ScriptDirectory.from_config(config)
    pending = [r.revision for r in script.walk_revisions(current or "base", "heads") if r.revision != current]
    return current, list(reversed(pending))


def init_db(apply: bool = False) -> int:
    """Create the database if it is new; update an existing one only with `apply`.

    An existing database holds real data, so its schema is never changed implicitly (for
    example by a launch script): pending migrations are listed and the command stops.
    """
    get_settings().ensure_dirs()
    current, pending = pending_migrations()
    url = safe_url(get_settings().migration_url)
    if not pending:
        print(f"Baza de date este la zi ({current}): {url}")
        return 0
    if current is not None and not apply:
        print(f"Baza de date {url} are migrări neaplicate: {', '.join(pending)} (acum: {current}).")
        print("Fă o copie (python -m app.cli backup), apoi aplică-le cu: python -m app.cli init-db --apply")
        return PENDING_EXIT_CODE
    command.upgrade(alembic_config(), "head")
    print(f"Baza de date este la zi: {url}")
    return 0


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


def backup(label: str | None = None, rotate_old: bool = True) -> int:
    """Verified, rotated copy of the SQLite database (see app/dbtools/backup.py)."""
    from app.dbtools.backup import BackupError, run_backup

    settings = get_settings()
    settings.ensure_dirs()
    try:
        result = run_backup(
            _sqlite_path(), settings.backup_dir, label=label, keep_daily=settings.backup_keep_daily,
            keep_weekly=settings.backup_keep_weekly, offsite_dir=settings.backup_offsite_dir, rotate_old=rotate_old,
        )
    except BackupError as exc:
        print(f"{datetime.now():%Y-%m-%d %H:%M:%S} BACKUP EȘUAT: {exc}")
        return 1
    rows = sum(result.tables.values())
    print(f"{datetime.now():%Y-%m-%d %H:%M:%S} Copie verificată (integrity ok, {rows} rânduri în {len(result.tables)} tabele): {result.path}")
    for path in result.removed:
        print(f"  rotație: șters {path.name}")
    if result.offsite:
        print(f"  copie externă: {result.offsite}")
    if result.offsite_error:
        print(f"  ATENȚIE: copia externă a eșuat ({result.offsite_error}); copia locală este validă.")
    return result.exit_code


def reset_db(confirm: str | None) -> None:
    if confirm != "RESET":
        raise SystemExit("Refuzat. Pentru a șterge TOATE datele rulează: python -m app.cli reset-db --confirm RESET")
    path = _sqlite_path()
    if path.exists():
        if backup("before-reset") == 1:
            raise SystemExit("Copia de siguranță a eșuat; nu am șters nimic.")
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


def download_models(high_accuracy: bool) -> None:
    """Fetch every pretrained model now, so the first analysis does not have to wait for it."""
    from app.audio.chords_btc import BtcChordRecognizer
    from app.audio.lyrics import WhisperTranscriber
    from app.audio.models import configure_model_cache, fetch_pinned

    ok, reason = BtcChordRecognizer().available()
    if not ok:
        raise SystemExit(reason)
    root = configure_model_cache()
    from beat_this.inference import load_checkpoint
    from demucs.pretrained import get_model
    from faster_whisper import download_model

    from app.audio.separation import DemucsSeparator
    from app.audio.vendor.btc import CHECKPOINT_SHA256, CHECKPOINT_URL

    print("Acorduri (BTC)...")
    fetch_pinned(CHECKPOINT_URL, CHECKPOINT_SHA256, "btc_large_voca.pt")
    print("Ritm (beat_this)...")
    load_checkpoint("final0")
    print("Separare voce (Demucs)...")
    get_model(DemucsSeparator.name)
    for name in WhisperTranscriber.MODELS if high_accuracy else WhisperTranscriber.MODELS[:1]:
        print(f"Versuri (Whisper {name})...")
        download_model(name)
    print(f"Modelele sunt în {root}")


def worker_token(name: str) -> None:
    """Print a new worker token and the line to add to the API server's configuration.

    Nothing is stored: the token goes only to the worker machine, its hash only to the API.
    """
    import hashlib
    import re
    import secrets

    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name):
        raise SystemExit("Numele workerului: litere, cifre, - și _ (maximum 64).")
    token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode()).hexdigest()
    print("Pe calculatorul workerului (variabilă de mediu, nu într-un fișier din proiect):")
    print(f"  CHORDCRAFT_WORKER_TOKEN={token}")
    print("Pe serverul API (adaugă la lista separată prin virgule):")
    print(f"  CHORDCRAFT_WORKER_TOKEN_HASHES={name}:{digest}")
    print("Tokenul nu este salvat nicăieri; dacă îl pierzi, generează altul.")


def main(argv: list[str] | None = None) -> int | None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")  # Windows consoles default to cp1252
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)
    init = sub.add_parser("init-db")
    init.add_argument("--apply", action="store_true", help="apply pending migrations to an existing database")
    sub.add_parser("seed")
    back = sub.add_parser("backup", help="verified copy of the SQLite database, with rotation")
    back.add_argument("--label", help="e.g. before-update; labelled copies are never rotated away")
    back.add_argument("--no-rotate", action="store_true")
    reset = sub.add_parser("reset-db")
    reset.add_argument("--confirm")
    prom = sub.add_parser("promote")
    prom.add_argument("username")
    models = sub.add_parser("download-models")
    models.add_argument("--high-accuracy", action="store_true", help="also fetch the larger Whisper model (about 1.6 GB)")
    token = sub.add_parser("worker-token")
    token.add_argument("name")
    from app.dbtools.migrate_to_postgres import add_arguments as add_migration_arguments

    add_migration_arguments(sub.add_parser("migrate-to-postgres", help="copy SQLite data to PostgreSQL"))
    args = parser.parse_args(argv)
    if args.cmd == "init-db":
        return init_db(args.apply)
    elif args.cmd == "seed":
        seed()
    elif args.cmd == "backup":
        return backup(args.label, not args.no_rotate)
    elif args.cmd == "reset-db":
        reset_db(args.confirm)
    elif args.cmd == "promote":
        promote(args.username)
    elif args.cmd == "download-models":
        download_models(args.high_accuracy)
    elif args.cmd == "worker-token":
        worker_token(args.name)
    elif args.cmd == "migrate-to-postgres":
        from app.dbtools.migrate_to_postgres import run as run_migration

        return run_migration(args)


if __name__ == "__main__":
    sys.exit(main())
