"""
JARVIS — Automation Agent (Safety-Gated)
════════════════════════════════════════

Desktop and browser automation with explicit confirmation gates:
  - Open allow-listed desktop applications (safe, no shell=True)
  - Close running applications (requires explicit user confirmation!)
  - List running applications via psutil
  - Type text via PyAutoGUI (requires explicit user confirmation!)
  - Take screenshots saved locally to data/uploads/
  - Volume control via media keys
  - Web search via default browser
  - WhatsApp drafts delegate to CommunicationAgent (approval-gated)
"""

from __future__ import annotations

import re
import shutil
import subprocess
import time
import urllib.parse
import webbrowser
from datetime import datetime
from typing import Optional

from ai.llm.client import llm
from core.logger import get_logger
from security.permissions import permission_manager

log = get_logger(__name__)

_AUTOMATION_SYSTEM = (
    "You are the JARVIS Automation Agent. Describe every action clearly. "
    "Always ask for user confirmation before destructive or sensitive actions."
)

# Allow-listed desktop application map (Windows)
_APP_MAP: dict[str, str] = {
    "chrome": "chrome.exe",
    "google chrome": "chrome.exe",
    "edge": "msedge.exe",
    "firefox": "firefox.exe",
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "word": "winword.exe",
    "excel": "excel.exe",
    "powerpoint": "powerpnt.exe",
    "vlc": "vlc.exe",
    "spotify": "Spotify.exe",
    "vscode": "code.exe",
    "vs code": "code.exe",
    "code": "code.exe",
    "terminal": "wt.exe",
    "cmd": "cmd.exe",
    "powershell": "powershell.exe",
    "task manager": "taskmgr.exe",
    "explorer": "explorer.exe",
    "file explorer": "explorer.exe",
    "paint": "mspaint.exe",
    "whatsapp": "WhatsApp.exe",
}

# Common Windows installation fallbacks when executable isn't on PATH
_FALLBACK_PATHS: dict[str, list[str]] = {
    "chrome.exe": [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ],
    "firefox.exe": [
        r"C:\Program Files\Mozilla Firefox\firefox.exe",
    ],
    "msedge.exe": [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    ],
    "vlc.exe": [
        r"C:\Program Files\VideoLAN\VLC\vlc.exe",
    ],
}


def _resolve_executable(exe: str) -> Optional[str]:
    found = shutil.which(exe)
    if found:
        return found
    import os
    for candidate in _FALLBACK_PATHS.get(exe.lower(), []):
        if os.path.exists(candidate):
            return candidate
    return None


class AutomationAgent:
    """Safety-gated desktop and browser automation controller."""

    def process(
        self,
        user_input: str,
        memory_context: str = "",
    ) -> str:
        text_lower = user_input.lower()

        if any(w in text_lower for w in ("running app", "open apps", "active apps", "what is running", "list apps")):
            return self._list_running_apps()
        if any(w in text_lower for w in ("whatsapp", "send message", "message to")):
            from ai.agents.communication import CommunicationAgent
            return CommunicationAgent().process(user_input, memory_context=memory_context)
        if any(w in text_lower for w in ("screenshot", "screen capture", "capture screen")):
            return self._take_screenshot()
        if any(w in text_lower for w in ("volume up", "volume down", "mute", "unmute")):
            return self._control_volume(user_input)
        if any(w in text_lower for w in ("close", "quit", "exit", "kill")):
            return self._close_application(user_input)
        if any(w in text_lower for w in ("open", "launch", "start", "run")):
            return self._open_application(user_input)
        if any(w in text_lower for w in ("type", "write", "enter text")):
            return self._type_text(user_input)
        if any(w in text_lower for w in ("search", "google", "look up", "browse")):
            return self._web_search(user_input)

        system = _AUTOMATION_SYSTEM
        if memory_context:
            system += f"\n\nCONTEXT:\n{memory_context}"
        return llm.chat(prompt=user_input, system=system)

    def _find_app(self, text_lower: str) -> tuple[Optional[str], Optional[str]]:
        # Match longer keys first ("google chrome" before "chrome")
        for app_key in sorted(_APP_MAP.keys(), key=len, reverse=True):
            if app_key in text_lower:
                return app_key, _APP_MAP[app_key]
        return None, None

    def _open_application(self, text: str) -> str:
        app_name, app_exe = self._find_app(text.lower())
        if not app_exe or not app_name:
            return (
                "I don't recognize that application yet. "
                "Try 'open Chrome', 'open Notepad', 'open Calculator', or 'open VS Code'."
            )

        resolved = _resolve_executable(app_exe) or app_exe
        try:
            subprocess.Popen(
                [resolved],
                shell=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            log.info(f"Opened application: {app_name} ({resolved})")
            return f"Opening {app_name.title()}."
        except FileNotFoundError:
            # Windows URI fallback for built-ins like calc/explorer/settings
            return f"I couldn't find '{app_exe}' on this system. Please check if {app_name.title()} is installed."
        except Exception as exc:
            log.error(f"Failed to open {app_name}: {exc}")
            return f"I couldn't open {app_name.title()}: {exc}"

    def _close_application(self, text: str) -> str:
        app_name, app_exe = self._find_app(text.lower())
        if not app_exe or not app_name:
            return "Which application would you like me to close?"

        approved = permission_manager.require_approval(
            action=f"Close {app_name.title()}",
            description=(
                f"Terminate running '{app_exe}' processes. "
                "Unsaved work in that application may be lost."
            ),
            category="close_app",
        )
        if not approved:
            return f"Cancelled closing {app_name.title()} (confirmation required)."

        try:
            res = subprocess.run(
                ["taskkill", "/IM", app_exe],
                capture_output=True,
                shell=False,
                check=False,
                timeout=10,
            )
            if res.returncode == 0:
                log.info(f"Closed gracefully: {app_exe}")
                return f"Requested {app_name.title()} to close."
            return f"Could not close {app_name.title()} (it may not be running or requires force-close)."
        except Exception as exc:
            log.error(f"Failed to close {app_name}: {exc}")
            return f"I couldn't close {app_name.title()}: {exc}"

    def _list_running_apps(self) -> str:
        try:
            import psutil

            seen: set[str] = set()
            for proc in psutil.process_iter(["name"]):
                name = proc.info.get("name")
                if name:
                    seen.add(name)
            top = sorted(seen)[:20]
            return "Active applications/processes (top 20):\n" + ", ".join(top)
        except Exception as exc:
            return f"Could not inspect running apps: {exc}"

    def _type_text(self, text: str) -> str:
        match = re.search(r'(?:type|write|enter(?:\s+text)?)\s+["\']?(.+?)["\']?\s*$', text, re.IGNORECASE)
        if not match:
            return "What text would you like me to type?"

        to_type = match.group(1).strip()
        approved = permission_manager.require_approval(
            action="Type Text",
            description=f"Type the following text into the currently focused window:\n\"{to_type}\"",
            category="system_command",
        )
        if not approved:
            return "Typing cancelled (confirmation required)."

        try:
            import pyautogui  # type: ignore
            time.sleep(0.4)
            pyautogui.write(to_type, interval=0.03)
            log.info(f"Typed {len(to_type)} chars")
            return f"Typed: '{to_type}'"
        except ImportError:
            return "PyAutoGUI is not installed. Run: pip install pyautogui"
        except Exception as exc:
            log.error(f"Typing failed: {exc}")
            return f"I couldn't type that text: {exc}"

    def _take_screenshot(self) -> str:
        try:
            import pyautogui  # type: ignore
            from config.constants import UPLOADS_DIR

            UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
            filename = f"screenshot_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
            path = UPLOADS_DIR / filename
            screenshot = pyautogui.screenshot()
            screenshot.save(str(path))
            log.info(f"Screenshot saved: {path}")
            return f"Screenshot saved to {filename}."
        except ImportError:
            return "PyAutoGUI is not installed. Run: pip install pyautogui"
        except Exception as exc:
            log.error(f"Screenshot failed: {exc}")
            return f"Screenshot failed: {exc}"

    def _control_volume(self, text: str) -> str:
        text_lower = text.lower()
        try:
            import pyautogui  # type: ignore
            if "up" in text_lower:
                for _ in range(5):
                    pyautogui.press("volumeup")
                return "Volume increased."
            if "down" in text_lower:
                for _ in range(5):
                    pyautogui.press("volumedown")
                return "Volume decreased."
            if "mute" in text_lower or "unmute" in text_lower:
                pyautogui.press("volumemute")
                return "Volume mute toggled."
        except ImportError:
            return "PyAutoGUI is not installed. Run: pip install pyautogui"
        except Exception as exc:
            return f"Volume control failed: {exc}"
        return "Volume command not understood."

    def _web_search(self, text: str) -> str:
        query_match = re.search(
            r"(?:search(?:\s+the\s+web|\s+for)?|google|look\s+up|browse(?:\s+for)?)\s+(.+)",
            text,
            re.IGNORECASE,
        )
        query = query_match.group(1).strip() if query_match else text.strip()
        url = f"https://www.google.com/search?q={urllib.parse.quote(query)}"
        try:
            webbrowser.open(url)
            log.info(f"Web search: '{query}'")
            return f"Searching the web for '{query}'."
        except Exception as exc:
            return f"Couldn't open browser: {exc}"
