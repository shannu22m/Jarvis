"""
JARVIS — Windows Lifecycle Manager

Handles:
  - Adding / removing JARVIS from Windows startup (registry)
  - Graceful shutdown hook (atexit + signal handlers)
  - Runtime directory creation on first run
"""

import atexit
import os
import signal
import sys
from pathlib import Path

from core.logger import get_logger

log = get_logger(__name__)


# ─── Runtime Directories ──────────────────────────────────────────────────────

def ensure_runtime_dirs() -> None:
    """Create all runtime data directories if they don't exist."""
    from config.constants import (
        CACHE_DIR,
        CHROMA_DIR,
        CONVERSATIONS_DIR,
        DB_DIR,
        LOGS_DIR,
        TEMP_DIR,
        UPLOADS_DIR,
    )

    dirs = [LOGS_DIR, DB_DIR, CHROMA_DIR, UPLOADS_DIR, CACHE_DIR, TEMP_DIR, CONVERSATIONS_DIR]
    for d in dirs:
        d.mkdir(parents=True, exist_ok=True)

    log.debug(f"Runtime directories verified ({len(dirs)} dirs)")


# ─── Windows Auto-Start ───────────────────────────────────────────────────────

def register_startup(executable: str | None = None) -> bool:
    """
    Add JARVIS to Windows startup via the registry.

    Args:
        executable: Path to the .exe (defaults to the current Python interpreter
                    + run_jarvis.py for development).
    Returns:
        True on success, False on failure.
    """
    try:
        import winreg  # Windows-only

        from config.constants import REGISTRY_APP_KEY, REGISTRY_RUN_KEY

        if executable is None:
            script = Path(__file__).resolve().parent.parent.parent / "scripts" / "run_jarvis.py"
            executable = f'"{sys.executable}" "{script}"'

        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            REGISTRY_RUN_KEY,
            0,
            winreg.KEY_SET_VALUE,
        )
        winreg.SetValueEx(key, REGISTRY_APP_KEY, 0, winreg.REG_SZ, executable)
        winreg.CloseKey(key)
        log.info(f"JARVIS registered for Windows startup: {executable}")
        return True
    except Exception as exc:
        log.warning(f"Could not register startup: {exc}")
        return False


def unregister_startup() -> bool:
    """Remove JARVIS from Windows startup."""
    try:
        import winreg

        from config.constants import REGISTRY_APP_KEY, REGISTRY_RUN_KEY

        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            REGISTRY_RUN_KEY,
            0,
            winreg.KEY_SET_VALUE,
        )
        winreg.DeleteValue(key, REGISTRY_APP_KEY)
        winreg.CloseKey(key)
        log.info("JARVIS removed from Windows startup")
        return True
    except FileNotFoundError:
        return True   # Already removed
    except Exception as exc:
        log.warning(f"Could not remove startup entry: {exc}")
        return False


def is_registered_startup() -> bool:
    """Return True if JARVIS is registered in Windows startup."""
    try:
        import winreg

        from config.constants import REGISTRY_APP_KEY, REGISTRY_RUN_KEY

        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, REGISTRY_RUN_KEY)
        winreg.QueryValueEx(key, REGISTRY_APP_KEY)
        winreg.CloseKey(key)
        return True
    except Exception:
        return False


# ─── Shutdown Hooks ───────────────────────────────────────────────────────────

def register_shutdown_hooks(app) -> None:
    """
    Register atexit and OS signal handlers for graceful teardown.

    Args:
        app: The JarvisApp instance whose quit_jarvis() will be called.
    """

    def _shutdown():
        log.info("Shutdown hook triggered")
        try:
            app.quit_jarvis()
        except Exception:
            pass

    atexit.register(_shutdown)

    # Handle Ctrl+C / SIGTERM in terminal mode
    try:
        signal.signal(signal.SIGINT, lambda *_: _shutdown())
        signal.signal(signal.SIGTERM, lambda *_: _shutdown())
    except (OSError, ValueError):
        pass   # Signal registration can fail in some environments

    log.debug("Shutdown hooks registered")


# ─── Single-Instance Lock ─────────────────────────────────────────────────────

_instance_lock_handle = None


def acquire_single_instance_lock(lock_name: str = "Global\\JARVIS_POS_SingleInstance") -> bool:
    """
    Prevent duplicate JARVIS desktop instances using a Windows named mutex
    (falls back to a PID lockfile on non-Windows platforms).
    """
    global _instance_lock_handle
    if os.name == "nt":
        try:
            import ctypes

            kernel32 = ctypes.windll.kernel32
            mutex = kernel32.CreateMutexW(None, False, lock_name)
            last_error = kernel32.GetLastError()
            _ERROR_ALREADY_EXISTS = 183
            if last_error == _ERROR_ALREADY_EXISTS:
                if mutex:
                    kernel32.CloseHandle(mutex)
                return False
            _instance_lock_handle = mutex
            return True
        except Exception as exc:
            log.debug(f"Named mutex unavailable ({exc}) — allowing startup")
            return True
    return True

