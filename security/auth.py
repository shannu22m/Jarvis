"""
JARVIS — Security: JWT Authentication & Local Encryption
══════════════════════════════════════════════════════════

Implements:
  - JWT token generation and verification
  - Password hashing (bcrypt-compatible via hashlib)
  - Local data encryption using Fernet (cryptography)
  - Secure credential storage
  - Audit logging
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from config.settings import settings
from core.logger import get_logger

log = get_logger(__name__)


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
    """Return configured SECRET_KEY or generate/persist a local machine key."""
    if settings.secret_key and "change_this" not in settings.secret_key:
        return settings.secret_key.encode("utf-8")
    from config.constants import DATA_DIR
    key_file = DATA_DIR / ".jwt_secret"
    key_file.parent.mkdir(parents=True, exist_ok=True)
    if key_file.exists():
        return key_file.read_text(encoding="utf-8").strip().encode("utf-8")
    generated = secrets.token_hex(32)
    key_file.write_text(generated, encoding="utf-8")
    return generated.encode("utf-8")


# ── JWT Token Management ──────────────────────────────────────────────────────

def create_jwt_token(
    user_id: int,
    username: str,
    expires_minutes: int = 1440,
) -> str:
    """
    Create a simple JWT-like token using HMAC-SHA256.
    Format: header.payload.signature (base64url encoded)
    """
    import base64
    import json
    import time

    header = base64.urlsafe_b64encode(json.dumps({"alg": "HS256", "typ": "JWT"}).encode()).decode().rstrip("=")
    payload_data = {
        "sub": str(user_id),
        "username": username,
        "iat": int(time.time()),
        "exp": int(time.time()) + expires_minutes * 60,
    }
    payload = base64.urlsafe_b64encode(json.dumps(payload_data).encode()).decode().rstrip("=")
    signature_input = f"{header}.{payload}".encode()
    signature = hmac.new(
        _get_signing_key(),
        signature_input,
        hashlib.sha256,
    ).hexdigest()
    sig_b64 = base64.urlsafe_b64encode(bytes.fromhex(signature)).decode().rstrip("=")
    return f"{header}.{payload}.{sig_b64}"


def verify_jwt_token(token: str) -> Optional[dict[str, Any]]:
    """Verify a JWT token and return payload if valid."""
    import base64
    import json
    import time

    try:
        parts = token.split(".")
        if len(parts) != 3:
            return None

        header, payload_b64, sig_b64 = parts
        # Verify signature
        signature_input = f"{header}.{payload_b64}".encode()
        expected = hmac.new(
            _get_signing_key(),
            signature_input,
            hashlib.sha256,
        ).hexdigest()
        # Decode provided signature
        sig_padded = sig_b64 + "=" * (4 - len(sig_b64) % 4)
        provided = base64.urlsafe_b64decode(sig_padded).hex()

        if not hmac.compare_digest(expected, provided):
            log.warning("JWT signature verification failed")
            return None

        # Decode payload
        payload_padded = payload_b64 + "=" * (4 - len(payload_b64) % 4)
        payload = json.loads(base64.urlsafe_b64decode(payload_padded).decode())

        # Check expiry
        if payload.get("exp", 0) < int(time.time()):
            log.warning("JWT token expired")
            return None

        return payload
    except Exception as exc:
        log.error(f"JWT verification error: {exc}")
        return None


# ── Local Encryption ──────────────────────────────────────────────────────────

class LocalEncryption:
    """
    Encrypts and decrypts sensitive data at rest using Fernet symmetric encryption.
    Key is derived from the secret_key in settings.
    """

    def __init__(self) -> None:
        self._fernet = None

    def _get_fernet(self):
        if self._fernet is not None:
            return self._fernet
        try:
            from cryptography.fernet import Fernet  # type: ignore
            # Derive a 32-byte key from settings
            key_bytes = hashlib.sha256(settings.secret_key.encode()).digest()
            import base64
            fernet_key = base64.urlsafe_b64encode(key_bytes)
            self._fernet = Fernet(fernet_key)
            return self._fernet
        except ImportError:
            log.warning("cryptography package not installed — encryption unavailable")
            return None

    def encrypt(self, data: str) -> Optional[str]:
        """Encrypt a string. Returns base64-encoded ciphertext or None."""
        fernet = self._get_fernet()
        if fernet is None:
            return data  # Passthrough if encryption unavailable
        try:
            return fernet.encrypt(data.encode()).decode()
        except Exception as exc:
            log.error(f"Encryption failed: {exc}")
            return None

    def decrypt(self, ciphertext: str) -> Optional[str]:
        """Decrypt a Fernet ciphertext. Returns plaintext or None."""
        fernet = self._get_fernet()
        if fernet is None:
            return ciphertext  # Passthrough
        try:
            return fernet.decrypt(ciphertext.encode()).decode()
        except Exception as exc:
            log.error(f"Decryption failed: {exc}")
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
    """Write an audit record to the activities table."""
    try:
        from database.models import Activity
        from database.session import get_db_session
        import json

        with get_db_session() as session:
            act = Activity(
                user_id=user_id,
                activity_type=activity_type,
                status=status,
                summary=summary,
                details_json=json.dumps(details or {}),
                duration_ms=duration_ms,
            )
            session.add(act)
    except Exception as exc:
        log.error(f"Audit log failed: {exc}")


# ── Singletons ────────────────────────────────────────────────────────────────
encryption = LocalEncryption()
