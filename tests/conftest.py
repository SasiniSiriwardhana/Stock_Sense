"""Pytest fixtures providing an isolated test database and FastAPI TestClient.

Each test function receives a clean SQLAlchemy schema backed by SQLite so tests
run deterministically without mutating any local PostgreSQL development database.
"""

import os
from pathlib import Path
from typing import Dict, Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

# Ensure settings load a safe test secret and SQLite dialect before importing app modules
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-stocksense-automated-suite-2026")
os.environ.setdefault("APP_ENV", "testing")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from app.database import Base, get_db  # noqa: E402
from app import models as _models  # noqa: E402, F401
from app.main import app  # noqa: E402


@pytest.fixture()
def db_session(tmp_path: Path) -> Generator[Session, None, None]:
    """Create a fresh SQLite database file per test with foreign keys enabled."""
    db_file = tmp_path / "test_stocksense.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, expire_on_commit=False)

    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """Return a FastAPI TestClient wired to the isolated per-test database session."""

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def admin_headers(client: TestClient) -> Dict[str, str]:
    """Register the first user (auto-promoted to Admin) and return bearer headers."""
    response = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Admin Tester",
            "email": "admin@stocksense.org",
            "password": "StrongPassword123!",
        },
    )
    assert response.status_code == 201, response.text
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def staff_headers(client: TestClient, admin_headers: Dict[str, str]) -> Dict[str, str]:
    """Register a second account (assigned Staff role) and return bearer headers."""
    _ = admin_headers
    response = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Staff Tester",
            "email": "staff@stocksense.org",
            "password": "StaffPassword123!",
        },
    )
    assert response.status_code == 201, response.text
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
