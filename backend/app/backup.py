"""Back up the SQLite database (issue #10, SDP risk 4).

Run from the backend/ folder:
    python -m app.backup

Writes backups/eventtracker-YYYY-MM-DD.db and keeps the newest 7 copies.
Running it twice on one day replaces that day's copy. It is safe to run
while the server is running: SQLite's backup API copies a consistent
snapshot.
"""

import argparse
import sqlite3
from datetime import date
from pathlib import Path

DEFAULT_KEEP = 7
PREFIX = "eventtracker-"


def backup_database(
    db_path: Path, backup_dir: Path, keep: int = DEFAULT_KEEP, today: date | None = None
) -> Path:
    """Copy `db_path` into `backup_dir` and delete all but the newest `keep` copies."""
    if not db_path.is_file():
        raise FileNotFoundError(f"No database at {db_path}")
    backup_dir.mkdir(parents=True, exist_ok=True)
    target = backup_dir / f"{PREFIX}{(today or date.today()).isoformat()}.db"

    source = sqlite3.connect(db_path)
    copy = sqlite3.connect(target)
    try:
        source.backup(copy)
    finally:
        copy.close()
        source.close()

    # ISO dates sort in time order, so the newest copies come last.
    for old in sorted(backup_dir.glob(f"{PREFIX}*.db"))[:-keep]:
        old.unlink()
    return target


def sqlite_path(database_url: str) -> Path:
    prefix = "sqlite:///"
    if not database_url.startswith(prefix) or database_url == prefix:
        raise ValueError(
            f"Only file-based SQLite databases can be backed up: {database_url}"
        )
    return Path(database_url.removeprefix(prefix))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Back up the SQLite database.")
    parser.add_argument(
        "--dir", type=Path, default=Path("backups"), help="backup folder"
    )
    parser.add_argument("--keep", type=int, default=DEFAULT_KEEP, help="copies to keep")
    args = parser.parse_args(argv)

    from app.config import get_settings

    target = backup_database(
        sqlite_path(get_settings().database_url), args.dir, keep=max(args.keep, 1)
    )
    print(f"Backed up to {target}")


if __name__ == "__main__":
    main()
