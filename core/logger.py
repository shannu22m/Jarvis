"""
JARVIS — Loguru Logger Factory with Automatic Secret/PII Redaction

Call setup_logger() once at startup (in main.py).
Then call get_logger(__name__) in every module.
Logs go to both stderr (colored) and a daily rotating file.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from loguru import logger

_configured: bool = False

_REDACT_RULES = [
    (re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/=]{12,}", re.IGNORECASE), r"\1[REDACTED]"),
    (re.compile(r"((?:api[_-]?key|token|secret|password)\s*[=:]\s*['\"]?)([^\s'\",;}{]{6,})", re.IGNORECASE), r"\1[REDACTED]"),
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
]


def _redact_patcher(record: dict) -> None:
    """Scrub tokens, secrets, passwords, and email addresses from log messages."""
    msg = record.get("message", "")
    if isinstance(msg, str) and msg:
        for pattern, repl in _REDACT_RULES:
            msg = pattern.sub(repl, msg)
        record["message"] = msg


def setup_logger(debug: bool = True, logs_dir: Path = Path("data/logs")) -> None:
    """Configure loguru sinks once with automatic PII/secret redaction."""
    global _configured
    if _configured:
        return

    logs_dir.mkdir(parents=True, exist_ok=True)
    logger.remove()
    logger.configure(patcher=_redact_patcher)

    console_level = "DEBUG" if debug else "INFO"
    logger.add(
        sys.stderr,
        level=console_level,
        format=(
            "<green>{time:HH:mm:ss}</green> | "
            "<level>{level: <8}</level> | "
            "<cyan>{name}</cyan> — "
            "<level>{message}</level>"
        ),
        colorize=True,
        enqueue=False,
    )

    logger.add(
        str(logs_dir / "{time:YYYY-MM-DD}.log"),
        level="DEBUG",
        format="{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | {name}:{function}:{line} — {message}",
        rotation="00:00",
        retention="7 days",
        compression="zip",
        enqueue=True,
        encoding="utf-8",
    )

    _configured = True
    logger.debug("Logger initialised")


def get_logger(name: str):
    """Return a contextual logger bound to *name* (typically __name__)."""
    return logger.bind(name=name)
