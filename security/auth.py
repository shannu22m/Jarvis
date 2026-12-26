"""
JARVIS — Security: Authentication, Token Storage, Encryption & Redaction
════════════════════════════════════════════════════════════════════════

Implements:
  - Secure local Bearer API token management (Windows DPAPI backed)
  - HS256 JWT token generation and verification
  - Password hashing (PBKDF2-HMAC-SHA256)
  - Local Fernet symmetric encryption using derived machine signing key
  - Sensitive data redaction helper for logs
  - Database audit logging
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import time
from typing import Any, Optional

from config.settings import settings
from core.logger import get_logger
from security.secrets_store import get_or_create_secret, store_secret

log = get_logger(__name__)

_SECRET_PATTERNS = [
    re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/=]{12,}", re.IGNORECASE),
    re.compile(r"((?:api[_-]?key|token|secret|password)\s*[=:]\s*['\"]?)([^\s'\",;}{]{6,})", re.IGNORECASE),
    re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
]


def redact_sensitive(text: str) -> str:
    """Redact bearer tokens, API secrets, passwords, and email addresses for logs."""
    if not text:
        return text
    result = _SECRET_PATTERNS[0].sub(r"\1[REDACTED]", text)
    result = _SECRET_PATTERNS[1].sub(r"\1[REDACTED]", result)
    result = _SECRET_PATTERNS[2].sub("[REDACTED_EMAIL]", result)
    return result


# ── Password Hashing ──────────────────────────────────────────────────────────

def hash_password(password: str) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256."""
    salt = secrets.token_hex(16)
    key = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        iterations=100_000,
    )
    return f"{salt}:{key.hex()}"


def verify_password(plain: str, hashed: str) -> bool:
    """Verify a plain password against a hashed one."""
    try:
        salt, key_hex = hashed.split(":")
        expected = hashlib.pbkdf2_hmac(
            "sha256",
            plain.encode("utf-8"),
            salt.encode("utf-8"),
            iterations=100_000,
        )
        return hmac.compare_digest(expected.hex(), key_hex)
    except Exception:
        return False


def _get_signing_key() -> bytes:
    """Return configured SECRET_KEY or a DPAPI-protected local machine key."""
    if settings.secret_key and "change_this" not in settings.secret_key:
        return settings.secret_key.encode("utf-8")
    from config.constants import DATA_DIR

    # Migrate legacy plaintext key file if present
    legacy = DATA_DIR / ".jwt_secret"
    if legacy.exists():
        val = legacy.read_text(encoding="utf-8").strip()
        if val:
            store_secret("jwt_signing_key", val)
            return val.encode("utf-8")
    return get_or_create_secret("jwt_signing_key", num_bytes=32).encode("utf-8")


def get_api_token() -> str:
    """Return the local backend API Bearer token (env override or DPAPI-stored)."""
    env_tok = getattr(settings, "backend_api_token", "") or ""
    if env_tok.strip():
        return env_tok.strip()
    return get_or_create_secret("backend_api_token", num_bytes=32)


def verify_api_token(provided: str) -> bool:
    """Constant-time verification of a Bearer API token."""
    if not provided:
        return False
    expected = get_api_token()
    return hmac.compare_digest(provided.strip().encode("utf-8"), expected.encode("utf-8"))


# ── JWT Token Management ──────────────────────────────────────────────────────

def create_jwt_token(
    user_id: int,
    username: str,
    expires_minutes: int = 1440,
) -> str:
    """Create a signed HS256 JWT token."""
    header = base64.urlsafe_b64encode(
        json.dumps({"alg": "HS256", "typ": "JWT"}).encode()
    ).decode().rstrip("=")
    payload_data = {
        "sub": str(user_id),
        "username": username,
        "iat": int(time.time()),
        "exp": int(time.time()) + expires_minutes * 60,
    }
    payload = base64.urlsafe_b64encode(json.dumps(payload_data).encode()).decode().rstrip("=")
    signature_input = f"{header}.{payload}".encode()
    signature = hmac.new(_get_signing_key(), signature_input, hashlib.sha256).hexdigest()
    sig_b64 = base64.urlsafe_b64encode(bytes.fromhex(signature)).decode().rstrip("=")
    return f"{header}.{payload}.{sig_b64}"


def verify_jwt_token(token: str) -> Optional[dict[str, Any]]:
    """Verify a JWT token and return payload if valid."""
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return None

        header, payload_b64, sig_b64 = parts
        signature_input = f"{header}.{payload_b64}".encode()
        expected = hmac.new(_get_signing_key(), signature_input, hashlib.sha256).hexdigest()
        sig_padded = sig_b64 + "=" * (4 - len(sig_b64) % 4)
        provided = base64.urlsafe_b64decode(sig_padded).hex()

        if not hmac.compare_digest(expected, provided):
            log.warning("JWT signature verification failed")
            return None

        payload_padded = payload_b64 + "=" * (4 - len(payload_b64) % 4)
        payload = json.loads(base64.urlsafe_b64decode(payload_padded).decode())

        if payload.get("exp", 0) < int(time.time()):
            log.warning("JWT token expired")
            return None

        return payload
    except Exception as exc:
        log.error(f"JWT verification error: {type(exc).__name__}")
        return None


# ── Local Encryption ──────────────────────────────────────────────────────────

class LocalEncryption:
    """Encrypts and decrypts sensitive data at rest using Fernet."""

    def __init__(self) -> None:
        self._fernet = None

    def _get_fernet(self):
        if self._fernet is not None:
            return self._fernet
        try:
            from cryptography.fernet import Fernet  # type: ignore

            key_bytes = hashlib.sha256(_get_signing_key()).digest()
            fernet_key = base64.urlsafe_b64encode(key_bytes)
            self._fernet = Fernet(fernet_key)
            return self._fernet
        except ImportError:
            log.warning("cryptography package not installed — encryption unavailable")
            return None

    def encrypt(self, data: str) -> Optional[str]:
        """Encrypt a string. Returns base64-encoded ciphertext or None on error."""
        fernet = self._get_fernet()
        if fernet is None:
            return None
        try:
            return fernet.encrypt(data.encode("utf-8")).decode("utf-8")
        except Exception as exc:
            log.error(f"Encryption failed: {type(exc).__name__}")
            return None

    def decrypt(self, ciphertext: str) -> Optional[str]:
        """Decrypt a Fernet ciphertext. Returns plaintext or None on error."""
        fernet = self._get_fernet()
        if fernet is None:
            return None
        try:
            return fernet.decrypt(ciphertext.encode("utf-8")).decode("utf-8")
        except Exception as exc:
            log.error(f"Decryption failed: {type(exc).__name__}")
            return None


# ── Audit Logging ─────────────────────────────────────────────────────────────

def audit_log(
    activity_type: str,
    summary: str,
    status: str = "success",
    user_id: Optional[int] = None,
    details: Optional[dict] = None,
    duration_ms: Optional[int] = None,
) -> None:
    """Write a redacted audit record to the activities table."""
    try:
        from database.models import Activity
        from database.session import get_db_session

        with get_db_session() as session:
            act = Activity(
                user_id=user_id,
                activity_type=activity_type,
                status=status,
                summary=redact_sensitive(summary)[:500],
                details_json=redact_sensitive(json.dumps(details or {})),
                duration_ms=duration_ms,
            )
            session.add(act)
    except Exception as exc:
        log.debug(f"Audit log skipped: {type(exc).__name__}")


# ── Singletons ────────────────────────────────────────────────────────────────
encryption = LocalEncryption()
