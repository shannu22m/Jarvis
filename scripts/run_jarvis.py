"""
JARVIS — Development Entry Point

Run this script to launch JARVIS in development mode:

    python scripts/run_jarvis.py

What it does:
  1. Adds the project root to sys.path
  2. Sets up the Loguru logger
  3. Creates all runtime data directories
  4. Instantiates JarvisApp (PySide6 QApplication)
  5. Registers shutdown hooks
  6. Calls app.start() → begins wake-word detection
  7. Enters the Qt event loop

Press Ctrl+C in the terminal OR right-click the tray icon → Quit to exit.
"""

import sys
from pathlib import Path

# ── Ensure project root is on sys.path (allows `python scripts/run_jarvis.py`) ─
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main() -> None:
    # ── 1. Logger ─────────────────────────────────────────────────────────────
    from config.constants import LOGS_DIR
    from config.settings import settings
    from core.logger import setup_logger

    setup_logger(debug=settings.is_debug, logs_dir=LOGS_DIR)

    from loguru import logger
    logger.info(f"Starting JARVIS v{settings.model_config.get('version', '0.1.0')} "
                f"[{settings.jarvis_env}]")

    # ── 2. Runtime directories ────────────────────────────────────────────────
    from modules.desktop_core.lifecycle import ensure_runtime_dirs
    ensure_runtime_dirs()

    # ── 3. Create QApplication ────────────────────────────────────────────────
    from modules.desktop_core.app import JarvisApp
    app = JarvisApp()

    # ── 4. Shutdown hooks ─────────────────────────────────────────────────────
    from modules.desktop_core.lifecycle import register_shutdown_hooks
    register_shutdown_hooks(app)

    # ── 5. Start background services & enter Qt event loop ───────────────────
    app.start()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
