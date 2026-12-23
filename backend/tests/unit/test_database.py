"""Tests for the database engine (NFR-1)."""

import pytest
from sqlalchemy import text

from app.database import make_engine


@pytest.fixture
def engine(tmp_path):
    engine = make_engine(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    yield engine
    engine.dispose()


def test_a_hundred_requests_can_use_the_database_at_once(engine):
    """A request that has to wait for a connection freezes the app: it blocks a
    server thread that the requests holding the connections need to finish."""
    connections = [engine.connect() for _ in range(100)]

    assert [c.scalar(text("SELECT 1")) for c in connections] == [1] * 100
    for connection in connections:
        connection.close()
