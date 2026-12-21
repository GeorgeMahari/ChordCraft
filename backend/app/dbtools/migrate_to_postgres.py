"""Copy the ChordCraft data from SQLite to PostgreSQL (Supabase) and prove nothing changed.

    python -m app.cli migrate-to-postgres --source data/chordcraft.db --check
    python -m app.cli migrate-to-postgres --source data/chordcraft.db --execute

The target is CHORDCRAFT_MIGRATION_DATABASE_URL (the table owner: it must also move the ID
sequences). Give it as an environment variable, never on the command line or in a file.
The target schema must already exist (`python -m app.cli init-db`) and be empty.

- The source file is never modified: it is copied first (SQLite online backup, so the server
  may keep running), and the copy is brought to the latest schema.
- Values PostgreSQL would refuse or change are reported before anything is written: text
  longer than its column, NUL characters, dates without a time zone (SQLite stores them
  without one; they were written in UTC and are copied as UTC).
- The copy runs in a single transaction. Inside it, every table is read back from
  PostgreSQL and compared with the source, row count and a SHA-256 of all its values in
  primary-key order. `--check` then rolls everything back; `--execute` commits only if every
  table matches. Either way the result is all or nothing.
- A report (tables, rows, checksums; no data, no secrets) is written to data/backups/.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import tempfile
from collections.abc import Iterable, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import Connection, DateTime, Integer, MetaData, String, Table, create_engine, func, make_url, select, text

from app.core.config import PROJECT_ROOT, get_settings
from app.db.models import Base

BATCH = 500


class MigrationError(Exception):
    pass


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--source", default=None, help="SQLite file (default: the configured local database)")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="copy, verify, then roll back (writes nothing)")
    mode.add_argument("--execute", action="store_true", help="copy, verify, and commit if everything matches")


# ----------------------------------------------------------------------------- source


def default_source() -> Path:
    return get_settings().resolved_data_dir / "chordcraft.db"


def snapshot(source: Path, folder: Path) -> Path:
    """Consistent copy of the source database, opened read-only."""
    if not source.is_file():
        raise MigrationError(f"Baza SQLite nu există: {source}")
    target = folder / "source-copy.db"
    with sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True) as src, sqlite3.connect(target) as dst:
        src.backup(dst)
    return target


def upgrade_copy(copy: Path) -> str:
    """Bring the copy (never the original) to the latest schema; returns its revision."""
    backend = PROJECT_ROOT / "backend"
    config = Config(str(backend / "alembic.ini"))
    config.set_main_option("script_location", str(backend / "alembic"))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{copy.as_posix()}".replace("%", "%%"))
    config.attributes["configure_logger"] = False
    command.upgrade(config, "head")
    return revision_of(create_engine(f"sqlite:///{copy.as_posix()}"))


def revision_of(engine: Any) -> str | None:
    with engine.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()


# ----------------------------------------------------------------------------- values


def as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def canonical(value: Any) -> Any:
    """A representation that is equal on both sides when the stored value is the same."""
    if isinstance(value, datetime):
        return as_utc(value).isoformat(timespec="microseconds")
    if isinstance(value, float):
        return repr(value)
    return value


def table_digest(rows: Iterable[Sequence[Any]]) -> tuple[int, str]:
    digest, count = hashlib.sha256(), 0
    for row in rows:
        digest.update(json.dumps([canonical(v) for v in row], ensure_ascii=False, default=str).encode())
        digest.update(b"\n")
        count += 1
    return count, digest.hexdigest()


def ordered(table: Table) -> Any:
    return select(*table.columns).order_by(*table.primary_key.columns)


def problems_in(table: Table, rows: list[dict[str, Any]]) -> list[str]:
    """Values PostgreSQL would refuse or store differently."""
    found = []
    for row in rows:
        ident = ", ".join(f"{c.name}={row[c.name]}" for c in table.primary_key.columns)
        for column in table.columns:
            value = row[column.name]
            if isinstance(value, str):
                if "\x00" in value:
                    found.append(f"{table.name}[{ident}].{column.name}: conține caracterul NUL")
                if isinstance(column.type, String) and column.type.length and len(value) > column.type.length:
                    found.append(f"{table.name}[{ident}].{column.name}: {len(value)} caractere, coloana permite {column.type.length}")
            if value is None and not column.nullable:
                found.append(f"{table.name}[{ident}].{column.name}: lipsește, dar coloana este obligatorie")
    return found


def prepared(table: Table, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    datetimes = [c.name for c in table.columns if isinstance(c.type, DateTime)]
    for row in rows:
        for name in datetimes:
            if row[name] is not None:
                row[name] = as_utc(row[name])
    return rows


# ----------------------------------------------------------------------------- copy


def copy_all(source: Connection, target: Connection, tables: list[Table]) -> list[dict[str, Any]]:
    report = []
    for table in tables:
        rows = [dict(r._mapping) for r in source.execute(ordered(table))]
        issues = problems_in(table, rows)
        if issues:
            raise MigrationError("Date incompatibile cu PostgreSQL:\n  " + "\n  ".join(issues[:50]))
        prepared(table, rows)
        for start in range(0, len(rows), BATCH):
            target.execute(table.insert(), rows[start:start + BATCH])
        report.append({"table": table.name, "rows": len(rows)})
    return report


def reset_sequences(target: Connection, tables: list[Table]) -> None:
    """IDs were copied explicitly; the next generated ID must follow the largest copied one."""
    for table in tables:
        pk = list(table.primary_key.columns)
        if len(pk) == 1 and isinstance(pk[0].type, Integer):
            target.execute(
                text(
                    f"SELECT setval(pg_get_serial_sequence(:table, :column), COALESCE(MAX({pk[0].name}), 1), MAX({pk[0].name}) IS NOT NULL) "
                    f"FROM {table.name}"
                ),
                {"table": table.name, "column": pk[0].name},
            )


def verify(source: Connection, target: Connection, tables: list[Table], report: list[dict[str, Any]]) -> list[str]:
    mismatches = []
    for table, entry in zip(tables, report):
        source_count, source_hash = table_digest(source.execute(ordered(table)))
        target_count, target_hash = table_digest(target.execute(ordered(table)))
        entry.update(sha256=source_hash, verified=source_count == target_count and source_hash == target_hash)
        if not entry["verified"]:
            mismatches.append(f"{table.name}: sursa {source_count} rânduri ({source_hash[:12]}), ținta {target_count} rânduri ({target_hash[:12]})")
    return mismatches


def ensure_empty(target: Connection, tables: list[Table]) -> None:
    filled = [t.name for t in tables if target.execute(select(func.count()).select_from(t)).scalar()]
    if filled:
        raise MigrationError("Baza țintă conține deja date în: " + ", ".join(filled) + ". Migrarea se face doar într-o bază goală.")


def migrate(source_file: Path, target_url: str, execute: bool) -> dict[str, Any]:
    if not target_url.startswith("postgresql"):
        raise MigrationError("Ținta trebuie să fie PostgreSQL (CHORDCRAFT_MIGRATION_DATABASE_URL).")
    tables = [t for t in Base.metadata.sorted_tables]  # parents before children
    with tempfile.TemporaryDirectory(prefix="chordcraft-migration-") as folder:
        copy = snapshot(source_file, Path(folder))
        source_revision = upgrade_copy(copy)
        source_engine = create_engine(f"sqlite:///{copy.as_posix()}")
        target_engine = create_engine(target_url)
        try:
            target_revision = revision_of(target_engine)
            if target_revision != source_revision:
                raise MigrationError(
                    f"Schema țintă este la versiunea {target_revision}, sursa la {source_revision}. Rulează întâi init-db pe țintă."
                )
            with source_engine.connect() as source, target_engine.connect() as target:
                transaction = target.begin()
                try:
                    ensure_empty(target, tables)
                    report = copy_all(source, target, tables)
                    reset_sequences(target, tables)
                    mismatches = verify(source, target, tables, report)
                    if mismatches:
                        raise MigrationError("Verificarea a eșuat; nimic nu a fost salvat:\n  " + "\n  ".join(mismatches))
                    if execute:
                        transaction.commit()
                    else:
                        transaction.rollback()
                except BaseException:
                    if transaction.is_active:
                        transaction.rollback()
                    raise
        finally:
            source_engine.dispose()
            target_engine.dispose()
    return {
        "mode": "execute" if execute else "check",
        "committed": execute,
        "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": str(source_file),
        "target": make_url(target_url).render_as_string(hide_password=True),
        "schema_revision": source_revision,
        "tables": report,
        "total_rows": sum(e["rows"] for e in report),
    }


def run(args: argparse.Namespace) -> int:
    settings = get_settings()
    source = Path(args.source).resolve() if args.source else default_source()
    if not settings.migration_database_url:
        print("Setează CHORDCRAFT_MIGRATION_DATABASE_URL (variabilă de mediu) cu adresa bazei PostgreSQL țintă.")
        return 2
    try:
        result = migrate(source, settings.migration_url, execute=args.execute)
    except MigrationError as exc:
        print(f"OPRIT: {exc}")
        return 1
    settings.ensure_dirs()
    report_file = settings.backup_dir / f"migration-{result['mode']}-{datetime.now():%Y%m%d-%H%M%S}.json"
    report_file.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    width = max(len(e["table"]) for e in result["tables"])
    for entry in result["tables"]:
        print(f"  {entry['table']:<{width}}  {entry['rows']:>6} rânduri  sha256 {entry['sha256'][:16]}  {'OK' if entry['verified'] else 'DIFERIT'}")
    verdict = "copiate și salvate" if result["committed"] else "copiate, verificate și anulate (verificare, nimic salvat)"
    print(f"{result['total_rows']} rânduri {verdict}. Ținta: {result['target']}. Raport: {report_file}")
    return 0
