"""Database engine and session handling (SQLAlchemy 2.0, psycopg 3, synchronous)."""

from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from .config import get_settings

_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def make_engine(url: str) -> Engine:
    # Errors end up in the logs, so they don't show the values a statement was called with.
    return create_engine(url, pool_pre_ping=True, hide_parameters=True)


def configure(url: str | None = None) -> None:
    """(Re)create the engine. Tests call this with the test database URL."""
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = make_engine(url or get_settings().database_url)
    _session_factory = sessionmaker(bind=_engine, expire_on_commit=False)


def engine() -> Engine:
    if _engine is None:
        configure()
    assert _engine is not None
    return _engine


def session_factory() -> sessionmaker[Session]:
    if _session_factory is None:
        configure()
    assert _session_factory is not None
    return _session_factory


def get_db() -> Iterator[Session]:
    with session_factory()() as session:
        yield session
