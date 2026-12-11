"""SQLAlchemy database engine and session management."""

import threading
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import settings


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


def create_db_engine(database_url: str | None = None):
    """Create a SQLAlchemy engine configured for thread-safe SQLite in-memory use."""
    url = database_url or settings.database_url
    connect_args = {}
    kwargs: dict = {}
    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
        if ":memory:" in url:
            kwargs["poolclass"] = StaticPool
    return create_engine(url, connect_args=connect_args, echo=False, **kwargs)


engine = create_db_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

# Serializes SQLite write transactions across worker threads on shared in-memory DB.
db_write_lock = threading.RLock()


def get_session() -> Session:
    """Open a new SQLAlchemy session."""
    return SessionLocal()
