"""Database engine and session factory (SQLite through SQLAlchemy)."""

from collections.abc import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    """Parent class of every SQLAlchemy model."""


def make_engine(url: str, **options):
    if not url.startswith("sqlite"):
        return create_engine(url, **options)
    # check_same_thread=False lets FastAPI use the SQLite connection from
    # different worker threads.
    engine = create_engine(url, connect_args={"check_same_thread": False}, **options)
    event.listen(engine, "connect", _enforce_foreign_keys)
    return engine


def _enforce_foreign_keys(connection, _record) -> None:
    """SQLite ignores foreign keys, and so every ON DELETE rule in the models,
    unless each new connection turns them on."""
    connection.execute("PRAGMA foreign_keys=ON")


engine = make_engine(get_settings().database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one database session per request (SDD CD-2)."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
