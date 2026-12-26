"""
JARVIS (Just A Rather Very Intelligent System)
══════════════════════════════════════════════
Root Application Entry Point

An AI-Powered Voice-First Personal Operating System running locally
and activated by the wake phrase "Hey Jarvis".

Usage:
    python main.py
    python main.py --debug
    python main.py --init-db
    python main.py --threshold 0.6
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Add project root to sys.path
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def parse_args() -> argparse.Namespace:
    """Parse CLI options for launching JARVIS."""
    parser = argparse.ArgumentParser(
        description="JARVIS — AI-Powered Voice-First Personal Operating System",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Run in verbose debug logging mode",
    )
    parser.add_argument(
        "--init-db",
        action="store_true",
        help="Initialize or verify the SQLite database schemas and exit",
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=None,
        help="Override wake word confidence detection threshold (0.0 to 1.0)",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=None,
        help="Override wake word model name (default: hey_jarvis)",
    )
    return parser.parse_args()


def main() -> None:
    """Initialize system core and launch PySide6 desktop runtime."""
    args = parse_args()

    # 1. Logging setup
    from config.constants import LOGS_DIR
    from config.settings import settings
    from core.logger import setup_logger

    is_debug = args.debug or settings.is_debug
    setup_logger(debug=is_debug, logs_dir=LOGS_DIR)

    from loguru import logger
    logger.info("=" * 60)
    logger.info("Initializing JARVIS Personal Operating System")
    logger.info("=" * 60)

    # 2. Verify runtime directories
    from modules.desktop_core.lifecycle import acquire_single_instance_lock, ensure_runtime_dirs
    ensure_runtime_dirs()

    # 3. Initialize SQLite Database
    from database import init_db
    init_db()

    if args.init_db:
        logger.info("Database initialized successfully. Exiting (--init-db requested).")
        return

    # 3b. Prevent duplicate desktop instances
    if not acquire_single_instance_lock():
        logger.warning("Another JARVIS instance is already running. Exiting cleanly.")
        return

    # 4. Apply CLI overrides to settings
    if args.threshold is not None:
        settings.wake_word_threshold = args.threshold
        logger.info(f"CLI Override: wake_word_threshold set to {args.threshold}")
    if args.model is not None:
        settings.wake_word_model = args.model
        logger.info(f"CLI Override: wake_word_model set to {args.model}")

    # 5. Launch PySide6 Desktop Application
    from modules.desktop_core.app import JarvisApp
    from modules.desktop_core.lifecycle import register_shutdown_hooks

    logger.info("Creating PySide6 application lifecycle...")
    app = JarvisApp()
    register_shutdown_hooks(app)

    # 6. Start internal FastAPI backend server (background daemon)
    try:
        from services.backend_server import start_backend_server
        start_backend_server(host=settings.backend_host, port=settings.backend_port)
        logger.info(f"FastAPI backend started at http://{settings.backend_host}:{settings.backend_port}")
    except Exception as exc:
        logger.warning(f"Backend server failed to start (non-critical): {exc}")

    # 7. Pre-warm memory store (loads ChromaDB + embeddings in background)
    try:
        import threading
        def _warm_memory():
            try:
                from ai.memory.store import memory_store
                memory_store._ensure_initialized()
                logger.info("Memory store initialized.")
            except Exception as e:
                logger.warning(f"Memory warm-up: {e}")
        threading.Thread(target=_warm_memory, daemon=True, name="MemoryWarmup").start()
    except Exception as exc:
        logger.warning(f"Memory warm-up skipped: {exc}")

    # 8. Start background listening service
    app.start()

    # 9. Enter Qt event loop
    logger.info("Entering desktop event loop. System ready.")
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
