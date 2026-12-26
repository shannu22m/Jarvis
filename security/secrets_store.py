"""
JARVIS — Secure Local Secret Storage (Windows DPAPI)
════════════════════════════════════════════════════

Stores sensitive local tokens (backend Bearer auth token, JWT signing key,
OAuth refresh/access tokens) encrypted at rest using Windows Data Protection
API (DPAPI via pywin32 `win32crypt`), bound to the current Windows user account.

Falls back to restricted local files under `data/.secrets/` only when DPAPI
is unavailable (e.g., non-Windows environments). Never stores secrets in Git.
"""

from __future__ import annotations

import base64
import json
import os
import secrets
from pathlib import Path
from typing import Optional

from config.constants import DATA_DIR
from core.logger import get_logger

log = get_logger(__name__)

_SECRETS_DIR = DATA_DIR / ".secrets"


def _has_dpapi() -> bool:
    try:
        import win32crypt  # type: ignore  # noqa: F401
        return os.name == "nt"
    except ImportError:
        return False


def _secret_path(name: str) -> Path:
    safe_name = "".join(c for c in name if c.isalnum() or c in ("-", "_", "."))
    if not safe_name:
        raise ValueError("Secret name must contain alphanumeric characters")
    _SECRETS_DIR.mkdir(parents=True, exist_ok=True)
    return _SECRETS_DIR / f"{safe_name}.dpapi"


def store_secret(name: str, value: str, directory: Optional[Path] = None) -> Path:
    """Encrypt and persist a secret string bound to the current Windows user."""
    target_dir = directory or _SECRETS_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    safe_name = "".join(c for c in name if c.isalnum() or c in ("-", "_", "."))
    if not safe_name:
        raise ValueError("Invalid secret name")
    path = target_dir / f"{safe_name}.dpapi"

    raw = value.encode("utf-8")
    if _has_dpapi():
        import win32crypt  # type: ignore

        encrypted = win32crypt.CryptProtectData(raw, f"JARVIS:{safe_name}", None, None, None, 0)
        payload = {"scheme": "dpapi", "data": base64.b64encode(encrypted).decode("ascii")}
    else:
        payload = {"scheme": "raw_local", "data": base64.b64encode(raw).decode("ascii")}

    path.write_text(json.dumps(payload), encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def load_secret(name: str, directory: Optional[Path] = None) -> Optional[str]:
    """Load and decrypt a previously stored secret, or None if missing/corrupt."""
    target_dir = directory or _SECRETS_DIR
    safe_name = "".join(c for c in name if c.isalnum() or c in ("-", "_", "."))
    path = target_dir / f"{safe_name}.dpapi"
    if not path.exists():
        return None

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        scheme = payload.get("scheme")
        raw = base64.b64decode(payload["data"])
        if scheme == "dpapi":
            if not _has_dpapi():
                log.warning(f"Cannot decrypt DPAPI secret '{safe_name}' on non-Windows host")
                return None
            import win32crypt  # type: ignore

            _desc, decrypted = win32crypt.CryptUnprotectData(raw, None, None, None, 0)
            return decrypted.decode("utf-8")
        if scheme == "raw_local":
            return raw.decode("utf-8")
        return None
    except Exception as exc:
        log.warning(f"Failed to load secret '{safe_name}': {type(exc).__name__}")
        return None


def delete_secret(name: str, directory: Optional[Path] = None) -> bool:
    """Remove a stored secret file if present."""
    target_dir = directory or _SECRETS_DIR
    safe_name = "".join(c for c in name if c.isalnum() or c in ("-", "_", "."))
    path = target_dir / f"{safe_name}.dpapi"
    if path.exists():
        path.unlink()
        return True
    return False


def get_or_create_secret(name: str, num_bytes: int = 32, directory: Optional[Path] = None) -> str:
    """Retrieve a secret or generate and securely store a new CSPRNG hex token."""
    existing = load_secret(name, directory=directory)
    if existing:
        return existing
    token = secrets.token_hex(num_bytes)
    store_secret(name, token, directory=directory)
    return token


def using_dpapi() -> bool:
    """Return True when Windows DPAPI encryption is active."""
    return _has_dpapi()
