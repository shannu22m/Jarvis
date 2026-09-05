"""
JARVIS — Loguru Logger Factory

Call setup_logger() once at startup (in run_jarvis.py).
Then call get_logger(__name__) in every module.
Logs go to both stderr (colored) and a daily rotating file.
"""

import sys
from pathlib import Path

from loguru import logger

_configured: bool = False


def setup_logger(debug: bool = True, logs_dir: Path = Path("data/logs")) -> None:
    """
    Configure loguru sinks. Safe to call multiple times — configures only once.

    Args:
        debug:    If True, use DEBUG level on stderr; otherwise INFO.
        logs_dir: Directory where daily log files are written.
    """
    global _configured
    if _configured:
        return

    logs_dir.mkdir(parents=True, exist_ok=True)

    # ── Remove loguru's default stderr sink ───────────────────────────────────
    logger.remove()

    # ── Colored console sink ──────────────────────────────────────────────────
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

    # ── Daily rotating file sink ──────────────────────────────────────────────
    logger.add(
        str(logs_dir / "{time:YYYY-MM-DD}.log"),
        level="DEBUG",
        format="{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | {name}:{function}:{line} — {message}",
        rotation="00:00",       # New file each day at midnight
        retention="7 days",     # Keep 7 days of logs
        compression="zip",      # Compress old logs
        enqueue=True,           # Thread-safe async writes
        encoding="utf-8",
    )

    _configured = True
    logger.debug("Logger initialised")


def get_logger(name: str):
    """
    Return a contextual logger bound to *name* (typically __name__).

    Usage::

        from core.logger import get_logger
        log = get_logger(__name__)
        log.info("Hello from my module")
    """
    return logger.bind(name=name)
