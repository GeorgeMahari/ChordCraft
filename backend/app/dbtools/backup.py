"""Verified, rotated SQLite backups: `python -m app.cli backup`.

1. Copy: the SQLite online backup API, inside a read transaction on the source, so the copy
   is consistent even while the server writes (WAL content included).
2. Verify the copy: PRAGMA integrity_check, foreign_key_check, and the row count of every
   table compared with the source as of the same transaction. A copy that fails is renamed
   `*.invalid`, nothing is rotated, and the command fails.
3. Rotate automatic backups (`chordcraft-YYYYMMDD-HHMMSS.db`): keep the newest of each of
   the last `keep_daily` days and of each of the last `keep_weekly` ISO weeks. Labelled
   backups (`...-before-update.db`, `...-before-migration-...db`) are never deleted.
4. Off-site copy (optional): the verified file is copied to CHORDCRAFT_BACKUP_OFFSITE_DIR, which
   must already exist (a missing folder means an unplugged drive or a sync client that is not
   running: it is never created on the wrong disk). If it fails, the local backup still stands
   and the command exits with code 2, so the scheduler shows a warning.
"""

from __future__ import annotations

import re
import shutil
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

AUTO_NAME = re.compile(r"^chordcraft-(\d{8})-(\d{6})\.db$")
LABEL = re.compile(r"^[a-z0-9][a-z0-9-]{0,48}$")

OK, FAILED, OFFSITE_FAILED = 0, 1, 2


class BackupError(Exception):
    pass


@dataclass
class BackupResult:
    path: Path
    tables: dict[str, int]
    removed: list[Path] = field(default_factory=list)
    offsite: Path | None = None
    offsite_error: str | None = None

    @property
    def exit_code(self) -> int:
        return OFFSITE_FAILED if self.offsite_error else OK


def _table_counts(connection: sqlite3.Connection) -> dict[str, int]:
    names = [r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    return {name: connection.execute(f'SELECT count(*) FROM "{name}"').fetchone()[0] for name in names}


def verify(path: Path, expected: dict[str, int] | None = None) -> dict[str, int]:
    """Check a backup file; returns its row counts. Raises BackupError on any problem."""
    try:
        connection = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    except sqlite3.Error as exc:
        raise BackupError(f"nu se poate deschide: {exc}") from exc
    try:
        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise BackupError(f"integrity_check: {integrity}")
        violations = connection.execute("PRAGMA foreign_key_check").fetchall()
        if violations:
            raise BackupError(f"{len(violations)} încălcări de chei străine")
        counts = _table_counts(connection)
    except sqlite3.DatabaseError as exc:
        raise BackupError(f"fișier corupt: {exc}") from exc
    finally:
        connection.close()
    if expected is not None and counts != expected:
        diff = sorted(set(counts.items()) ^ set(expected.items()))
        raise BackupError(f"numărul de rânduri diferă de sursă: {diff}")
    return counts


def _copy(source: Path, target: Path) -> dict[str, int]:
    """Consistent copy; returns the source's row counts as of the copied state."""
    src = sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True, isolation_level=None)
    dst = sqlite3.connect(target)
    try:
        src.execute("BEGIN")  # one read snapshot for the copy and the counts
        src.backup(dst)
        counts = _table_counts(src)
        src.execute("COMMIT")
        # The copy inherits WAL mode from the source; a backup must be one self-contained file
        # (opening a WAL file, even read-only, creates -wal/-shm files next to it).
        dst.execute("PRAGMA journal_mode=DELETE")
        return counts
    finally:
        dst.close()
        src.close()


def rotation_victims(files: list[Path], keep_daily: int, keep_weekly: int) -> list[Path]:
    """Automatic backups that fall outside the daily and weekly windows."""
    dated: list[tuple[datetime, Path]] = []
    for path in files:
        match = AUTO_NAME.match(path.name)
        if match:
            dated.append((datetime.strptime(match.group(1) + match.group(2), "%Y%m%d%H%M%S"), path))
    dated.sort(reverse=True)  # newest first
    keep: set[Path] = set()
    days: list[object] = []
    weeks: list[object] = []
    for moment, path in dated:
        day, week = moment.date(), moment.isocalendar()[:2]
        if day not in days:
            days.append(day)
            if len(days) <= keep_daily:
                keep.add(path)
        if week not in weeks:
            weeks.append(week)
            if len(weeks) <= keep_weekly:
                keep.add(path)
    return [path for _, path in dated if path not in keep]


def rotate(directory: Path, keep_daily: int, keep_weekly: int) -> list[Path]:
    victims = rotation_victims([p for p in directory.iterdir() if p.is_file()], keep_daily, keep_weekly)
    for path in victims:
        path.unlink()
        for suffix in ("-wal", "-shm", "-journal"):
            Path(str(path) + suffix).unlink(missing_ok=True)
    return victims


def run_backup(source: Path, backup_dir: Path, *, label: str | None = None, keep_daily: int = 14, keep_weekly: int = 8,
               offsite_dir: Path | None = None, rotate_old: bool = True) -> BackupResult:
    if not source.is_file():
        raise BackupError(f"baza de date nu există: {source}")
    if label is not None and not LABEL.match(label):
        raise BackupError("eticheta poate conține doar litere mici, cifre și -")
    backup_dir.mkdir(parents=True, exist_ok=True)
    name = f"chordcraft-{datetime.now():%Y%m%d-%H%M%S}" + (f"-{label}" if label else "") + ".db"
    target = backup_dir / name
    if target.exists():
        raise BackupError(f"există deja {target.name}; încearcă din nou peste o secundă")
    expected = _copy(source, target)
    try:
        counts = verify(target, expected)
    except BackupError:
        target.rename(target.with_suffix(".db.invalid"))
        raise
    result = BackupResult(target, counts)
    if rotate_old and label is None:
        result.removed = rotate(backup_dir, keep_daily, keep_weekly)
    if offsite_dir is not None:
        try:
            if not offsite_dir.is_dir():
                raise OSError(f"folderul nu există sau nu este accesibil: {offsite_dir}")
            copy = offsite_dir / target.name
            shutil.copy2(target, copy)
            verify(copy, counts)
            result.offsite = copy
            if rotate_old and label is None:
                rotate(offsite_dir, keep_daily, keep_weekly)
        except (OSError, BackupError) as exc:
            result.offsite_error = str(exc)
    return result
