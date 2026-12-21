"""SQLite backups: consistent copy, verification, rotation, off-site copy that may be unavailable."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from app.dbtools import backup as backup_mod
from app.dbtools.backup import OFFSITE_FAILED, BackupError, rotation_victims, run_backup, verify


@pytest.fixture()
def source(tmp_path: Path) -> Path:
    path = tmp_path / "chordcraft.db"
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT)")
        db.execute("CREATE TABLE songs (id INTEGER PRIMARY KEY, user_id INTEGER REFERENCES users(id))")
        db.executemany("INSERT INTO users (name) VALUES (?)", [("ana",), ("ion",)])
        db.executemany("INSERT INTO songs (user_id) VALUES (?)", [(1,), (1,), (2,)])
    return path


def test_copy_is_verified_and_matches_the_source(source: Path, tmp_path: Path) -> None:
    # A writer keeps the WAL open: its rows must be in the copy too.
    writer = sqlite3.connect(source)
    writer.execute("INSERT INTO users (name) VALUES ('nou')")
    writer.commit()
    result = run_backup(source, tmp_path / "backups")
    writer.close()
    assert result.tables == {"songs": 3, "users": 3} and result.exit_code == 0
    assert verify(result.path) == result.tables
    # one self-contained file, even though the source is in WAL mode
    with sqlite3.connect(result.path) as copy:
        assert copy.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    assert sorted(p.name for p in result.path.parent.iterdir()) == [result.path.name]


def test_a_bad_copy_is_set_aside_and_reported(source: Path, tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    def broken_copy(src: Path, target: Path) -> dict[str, int]:
        target.write_bytes(b"SQLite format 3\x00" + b"\xff" * 4096)  # truncated / corrupt
        return {"songs": 3, "users": 2}

    monkeypatch.setattr(backup_mod, "_copy", broken_copy)
    with pytest.raises(BackupError):
        run_backup(source, tmp_path / "backups")
    files = list((tmp_path / "backups").iterdir())
    assert [p.suffix for p in files] == [".invalid"]  # never taken for a good backup


def test_row_count_mismatch_is_an_error(source: Path, tmp_path: Path) -> None:
    result = run_backup(source, tmp_path / "backups")
    with pytest.raises(BackupError, match="rânduri"):
        verify(result.path, {"songs": 3, "users": 99})


def test_rotation_keeps_daily_and_weekly_and_never_labelled(tmp_path: Path) -> None:
    start = datetime(2026, 12, 21, 3, 0, 0)
    files = [tmp_path / f"chordcraft-{(start - timedelta(days=d)):%Y%m%d-%H%M%S}.db" for d in range(60)]
    files.append(tmp_path / f"chordcraft-{start:%Y%m%d}-120000.db")  # a second copy on the newest day
    labelled = [tmp_path / "chordcraft-20261001-101010-before-migration-0002-0003.db", tmp_path / "chordcraft-20261101-101010-before-update.db"]
    victims = set(rotation_victims(files + labelled, keep_daily=14, keep_weekly=8))
    kept = set(files) - victims
    assert not victims & set(labelled)
    assert tmp_path / f"chordcraft-{start:%Y%m%d}-120000.db" in kept  # newest of its day
    assert tmp_path / f"chordcraft-{start:%Y%m%d}-030000.db" in victims
    days = {p.name[11:19] for p in kept}
    assert len(days) <= 14 + 8 and all(f"{(start - timedelta(days=d)):%Y%m%d}" in days for d in range(1, 14))
    assert f"{(start - timedelta(days=59)):%Y%m%d}" not in days


def test_rotation_deletes_only_automatic_files(source: Path, tmp_path: Path) -> None:
    folder = tmp_path / "backups"
    folder.mkdir()
    old = [folder / f"chordcraft-2025010{d}-030000.db" for d in range(1, 10)]
    for path in old:
        path.write_bytes(b"x")
    (folder / "notes.txt").write_text("keep")
    (folder / "chordcraft-20250101-030000-before-update.db").write_bytes(b"x")
    result = run_backup(source, folder, keep_daily=2, keep_weekly=1)
    names = {p.name for p in folder.iterdir()}
    assert {"notes.txt", "chordcraft-20250101-030000-before-update.db", result.path.name} <= names
    assert len(result.removed) == 8  # 9 old + 1 new; 2 newest days kept


def test_labelled_backup_is_not_rotated(source: Path, tmp_path: Path) -> None:
    result = run_backup(source, tmp_path / "backups", label="before-update", keep_daily=0, keep_weekly=0)
    assert result.path.exists() and result.path.name.endswith("-before-update.db") and result.removed == []
    with pytest.raises(BackupError):
        run_backup(source, tmp_path / "backups", label="../../evil")


def test_offsite_copy_when_available(source: Path, tmp_path: Path) -> None:
    offsite = tmp_path / "OneDrive" / "ChordCraft"
    offsite.mkdir(parents=True)
    result = run_backup(source, tmp_path / "backups", offsite_dir=offsite)
    assert result.offsite == offsite / result.path.name and verify(result.offsite) == result.tables
    assert [p.name for p in offsite.iterdir()] == [result.path.name]


@pytest.mark.parametrize("make_offsite", ["missing", "is_a_file", "copy_fails"])
def test_unavailable_offsite_keeps_the_local_backup(source: Path, tmp_path: Path, monkeypatch, make_offsite: str) -> None:  # type: ignore[no-untyped-def]
    offsite = tmp_path / "USB"
    if make_offsite == "is_a_file":
        offsite.write_text("not a folder")
    elif make_offsite == "copy_fails":
        offsite.mkdir()

        def failing_copy(*_args, **_kwargs):  # type: ignore[no-untyped-def]
            raise OSError("No space left on device")

        monkeypatch.setattr(backup_mod.shutil, "copy2", failing_copy)
    result = run_backup(source, tmp_path / "backups", offsite_dir=offsite)
    assert result.exit_code == OFFSITE_FAILED and result.offsite is None and result.offsite_error
    assert verify(result.path) == result.tables  # the local copy is complete and valid
    assert not (tmp_path / "USB").is_dir() or make_offsite == "copy_fails"  # never created on the wrong disk


def test_cli_exit_codes(source: Path, tmp_path: Path, monkeypatch, capsys) -> None:  # type: ignore[no-untyped-def]
    from app import cli
    from app.core.config import get_settings

    monkeypatch.setattr(cli, "_sqlite_path", lambda: source)
    monkeypatch.setattr(get_settings(), "backup_offsite_dir", tmp_path / "absent")
    assert cli.main(["backup"]) == OFFSITE_FAILED
    assert "copia locală este validă" in capsys.readouterr().out
    monkeypatch.setattr(get_settings(), "backup_offsite_dir", None)
    assert cli.main(["backup", "--label", "before-update"]) == 0
    monkeypatch.setattr(cli, "_sqlite_path", lambda: tmp_path / "nu-exista.db")
    assert cli.main(["backup"]) == 1
