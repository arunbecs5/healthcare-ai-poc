from __future__ import annotations

import os
import secrets
from functools import lru_cache
from pathlib import Path

from cryptography.fernet import Fernet
from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict


def _secret_dir() -> Path:
    return Path(os.environ.get("SECRET_DIR", "./data/secrets"))


def _materialize_secret(env_name: str, filename: str, factory) -> None:
    if os.environ.get(env_name, "").strip():
        return
    directory = _secret_dir()
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / filename
    if path.exists():
        value = path.read_text(encoding="utf-8").strip()
    else:
        value = factory()
        path.write_text(value, encoding="utf-8")
        try:
            path.chmod(0o600)
        except OSError:
            pass
    os.environ[env_name] = value


def ensure_runtime_secrets() -> None:
    """Keep encryption and signing keys out of PostgreSQL.

    An empty environment value is filled from SECRET_DIR, which is a file on
    disk (or a Docker volume), never a database column.
    """
    load_dotenv(override=False)
    _materialize_secret("ENCRYPTION_KEY", "fernet.key", lambda: Fernet.generate_key().decode())
    _materialize_secret("JWT_SECRET", "jwt.secret", lambda: secrets.token_urlsafe(48))


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = "development"
    database_url: str = "postgresql+psycopg://healthcare:healthcare@localhost:5432/healthcare"
    qdrant_url: str = "http://localhost:6333"
    redis_url: str | None = None
    encryption_key: str = ""
    jwt_secret: str = ""
    jwt_expire_minutes: int = 480
    cors_origins: str = "http://localhost:5173,http://localhost:8080"
    admin_email: str = "admin@northwind-poc.local"
    admin_password: str = "ChangeMe-POC-2026!"
    admin_name: str = "POC Administrator"
    operator_password: str = "Operator-POC-2026!"
    viewer_password: str = "Viewer-POC-2026!"
    upload_dir: str = "./data/uploads"
    audio_dir: str = "./data/audio"
    sample_data_dir: str = "../sample-data"
    max_upload_mb: int = 20
    run_startup_hooks: bool = True
    rate_limit_enabled: bool = True
    cookie_name: str = "hva_session"

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def cookie_secure(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    ensure_runtime_secrets()
    settings = Settings()
    try:
        Fernet(settings.encryption_key.encode("utf-8"))
    except Exception as exc:
        raise RuntimeError("ENCRYPTION_KEY must be a url-safe base64 Fernet key") from exc
    if len(settings.jwt_secret) < 16:
        raise RuntimeError("JWT_SECRET must be at least 16 characters")
    return settings
