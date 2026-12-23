"""Database engine and session helpers with per-URL caching (B16)."""

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from services.common.config import get_settings

_ENGINES: dict[str, Engine] = {}
_SESSION_FACTORIES: dict[str, sessionmaker[Session]] = {}


def get_engine(database_url: str | None = None) -> Engine:
    """Return a cached SQLAlchemy engine for the configured database URL."""
    url = database_url or get_settings().database_url
    engine = _ENGINES.get(url)
    if engine is None:
        connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
        engine = create_engine(url, pool_pre_ping=True, connect_args=connect_args)
        _ENGINES[url] = engine
    return engine


def get_session_factory(database_url: str | None = None) -> sessionmaker[Session]:
    """Return a cached sessionmaker for the configured database URL."""
    url = database_url or get_settings().database_url
    factory = _SESSION_FACTORIES.get(url)
    if factory is None:
        factory = sessionmaker(bind=get_engine(url), autoflush=False, autocommit=False)
        _SESSION_FACTORIES[url] = factory
    return factory


@contextmanager
def session_scope(database_url: str | None = None) -> Iterator[Session]:
    """Provide a transactional scope around a series of operations."""
    factory = get_session_factory(database_url)
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
