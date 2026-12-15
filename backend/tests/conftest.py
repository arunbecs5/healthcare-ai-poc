import os
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

os.environ["ENCRYPTION_KEY"] = Fernet.generate_key().decode()
os.environ["JWT_SECRET"] = "test-jwt-secret-value-32chars"
os.environ["RUN_STARTUP_HOOKS"] = "false"
os.environ["RATE_LIMIT_ENABLED"] = "false"
os.environ["REDIS_URL"] = ""
os.environ["ENVIRONMENT"] = "test"
os.environ["ADMIN_PASSWORD"] = "Test-Password-123"
os.environ["OPERATOR_PASSWORD"] = "Operator-Password-123"
os.environ["VIEWER_PASSWORD"] = "Viewer-Password-123"
os.environ["INDEX_INLINE"] = "true"

from app.core.config import get_settings
from app.db.base import Base
from app.db import session as session_mod
from app.main import app


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    database = tmp_path / "test.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{database.as_posix()}")
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("AUDIO_DIR", str(tmp_path / "audio"))
    monkeypatch.setenv("SECRET_DIR", str(tmp_path / "secrets"))
    monkeypatch.setenv("SAMPLE_DATA_DIR", str(Path(__file__).resolve().parents[2] / "sample-data"))
    monkeypatch.setenv("QDRANT_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("RUN_STARTUP_HOOKS", "false")
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("INDEX_INLINE", "true")
    get_settings.cache_clear()
    session_mod._engine = None
    session_mod._session_factory = None
    sync_engine = create_engine(f"sqlite:///{database.as_posix()}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    with TestClient(app) as test_client:
        seeded = test_client.post("/api/v1/test/seed")
        assert seeded.status_code == 200, seeded.text
        yield test_client
    session_mod._engine = None
    session_mod._session_factory = None
    get_settings.cache_clear()


def login(client: TestClient, email: str = "admin@northwind-poc.local", password: str = "Test-Password-123") -> dict:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()
