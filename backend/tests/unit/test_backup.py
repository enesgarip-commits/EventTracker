"""Tests for the database backup script (issue #10)."""

import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pytest

from app.backup import backup_database, sqlite_path


@pytest.fixture
def database(tmp_path) -> Path:
    path = tmp_path / "eventtracker.db"
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE users (name TEXT)")
        connection.execute("INSERT INTO users VALUES ('Ayse')")
    return path


def read_names(path: Path) -> list[str]:
    connection = sqlite3.connect(path)
    try:
        return [row[0] for row in connection.execute("SELECT name FROM users")]
    finally:
        connection.close()


def test_backup_copies_the_data(database, tmp_path):
    target = backup_database(database, tmp_path / "backups", today=date(2026, 12, 20))

    assert target.name == "eventtracker-2026-12-20.db"
    assert read_names(target) == ["Ayse"]


def test_same_day_backup_replaces_the_copy(database, tmp_path):
    backups = tmp_path / "backups"
    backup_database(database, backups, today=date(2026, 12, 20))
    with sqlite3.connect(database) as connection:
        connection.execute("INSERT INTO users VALUES ('Mehmet')")

    target = backup_database(database, backups, today=date(2026, 12, 20))

    assert read_names(target) == ["Ayse", "Mehmet"]
    assert len(list(backups.iterdir())) == 1


def test_keeps_only_the_newest_copies(database, tmp_path):
    backups = tmp_path / "backups"
    start = date(2026, 12, 1)
    for day in range(10):
        backup_database(database, backups, keep=3, today=start + timedelta(days=day))

    names = sorted(p.name for p in backups.iterdir())
    assert names == [
        "eventtracker-2026-12-08.db",
        "eventtracker-2026-12-09.db",
        "eventtracker-2026-12-10.db",
    ]


def test_missing_database_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        backup_database(tmp_path / "nope.db", tmp_path / "backups")


def test_sqlite_path_reads_the_file_from_the_url():
    assert sqlite_path("sqlite:///./eventtracker.db") == Path("./eventtracker.db")


@pytest.mark.parametrize("url", ["sqlite://", "sqlite:///", "postgresql://x/y"])
def test_sqlite_path_rejects_other_databases(url):
    with pytest.raises(ValueError):
        sqlite_path(url)
