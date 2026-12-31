"""SQLAlchemy engine, declarative base, and request-scoped session management.

This module configures PostgreSQL connection pooling for production workloads
while cleanly supporting SQLite overrides during automated integration tests.
"""

from typing import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    """Shared declarative base inherited by every persistent ORM model."""


def _build_engine(database_url: str) -> Engine:
    """Construct a SQLAlchemy engine tuned for the target database dialect."""
    settings = get_settings()

    if database_url.startswith("sqlite"):
        # SQLite requires check_same_thread=False when shared across FastAPI worker threads
        engine = create_engine(
            database_url,
            echo=settings.db_echo,
            connect_args={"check_same_thread": False},
            future=True,
        )

        # Enforce foreign key constraints in SQLite so tests mirror PostgreSQL integrity rules
        @event.listens_for(engine, "connect")
        def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        return engine

    # PostgreSQL engine uses pre-ping to detect dropped connections after idle periods
    return create_engine(
        database_url,
        echo=settings.db_echo,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_pre_ping=True,
        future=True,
    )


settings = get_settings()
engine: Engine = _build_engine(settings.database_url)

# expire_on_commit=False keeps ORM attributes readable during response serialization
SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
    expire_on_commit=False,
)


def get_db() -> Generator[Session, None, None]:
    """Provide a transactional SQLAlchemy session scoped to a single HTTP request.

    Sessions are always closed in the ``finally`` block to prevent connection leaks
    back to the PostgreSQL pool when unhandled exceptions occur.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
