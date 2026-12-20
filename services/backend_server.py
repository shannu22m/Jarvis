"""
JARVIS — Backend Server Launcher
Run the FastAPI backend as a subprocess alongside the main PySide6 app.
"""

from __future__ import annotations

import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def start_backend_server(host: str = "127.0.0.1", port: int = 8000) -> None:
    """Start the FastAPI backend server in a background daemon thread."""
    def _run():
        try:
            import uvicorn
            from backend.main import app
            uvicorn.run(
                app,
                host=host,
                port=port,
                log_level="warning",
                access_log=False,
            )
        except Exception as exc:
            from loguru import logger
            logger.warning(f"Backend server failed to start: {exc}")

    t = threading.Thread(target=_run, daemon=True, name="BackendServer")
    t.start()
    return t


if __name__ == "__main__":
    import uvicorn
    sys.path.insert(0, str(ROOT))
    from backend.main import app
    uvicorn.run(app, host="127.0.0.1", port=8000, reload=False)
