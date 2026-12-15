from __future__ import annotations

import re

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings

_SECRET_PATTERNS = (
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9_\-\.]+"),
    re.compile(r"(?i)(api[_-]?key[\"'\s:=]+)[A-Za-z0-9_\-\.]+"),
    re.compile(r"\b(?:gsk_|sk-|hf_|fw_|r8_)[A-Za-z0-9_\-]+"),
)


def _fernet() -> Fernet:
    return Fernet(get_settings().encryption_key.encode("utf-8"))


def encrypt_secret(value: str) -> str:
    return _fernet().encrypt(value.encode("utf-8")).decode("utf-8")


def decrypt_secret(value: str) -> str:
    try:
        return _fernet().decrypt(value.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Stored credential could not be decrypted with the current encryption key") from exc


def secret_hint(value: str) -> str:
    tail = value[-4:] if len(value) >= 4 else "••••"
    return f"••••{tail}"


def redact(text: str, limit: int = 500) -> str:
    cleaned = text or ""
    for pattern in _SECRET_PATTERNS:
        cleaned = pattern.sub(lambda match: (match.group(1) + "[redacted]") if match.lastindex else "[redacted]", cleaned)
    return cleaned[:limit]
