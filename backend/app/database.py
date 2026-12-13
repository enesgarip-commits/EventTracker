"""Database engine and session factory (SQLite through SQLAlchemy)."""

from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    """Parent class of every SQLAlchemy model."""


def make_engine(url: str):
    # check_same_thread=False lets FastAPI use the SQLite connection from
    # different worker threads.
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    return create_engine(url, connect_args=connect_args)


engine = make_engine(get_settings().database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one database session per request (SDD CD-2)."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
