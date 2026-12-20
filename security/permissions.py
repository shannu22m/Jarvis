"""
JARVIS — Security Permission & Confirmation Gate
════════════════════════════════════════════════

Centralizes user approval for sensitive or destructive operations:
  - Sending emails or WhatsApp messages
  - Closing/killing running applications
  - Deleting or overwriting files
  - Executing shell/system commands
  - Financial or account actions

In desktop mode, emits EVT_CONFIRMATION_REQUIRED so JarvisApp can display
a Qt confirmation dialog on the main thread and block safely until resolved.
In headless/CLI/test mode (no UI listener), fails CLOSED (returns False)
unless a custom callback handler is explicitly registered.
"""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from typing import Callable, Optional

from config.constants import EVT_CONFIRMATION_REQUIRED
from config.settings import settings
from core.event_bus import event_bus
from core.logger import get_logger

log = get_logger(__name__)

# Actions that always require explicit approval when confirmation is enabled
SENSITIVE_CATEGORIES = frozenset({
    "delete_file",
    "close_app",
    "send_email",
    "send_message",
    "system_command",
    "financial_action",
    "browser_submit",
})


@dataclass
class PendingRequest:
    request_id: str
    action: str
    description: str
    category: str
    event: threading.Event = field(default_factory=threading.Event)
    approved: bool = False


class PermissionManager:
    """Thread-safe confirmation gate for sensitive JARVIS actions."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pending: dict[str, PendingRequest] = {}
        self._custom_handler: Optional[Callable[[str, str, str], bool]] = None

    def set_handler(self, handler: Optional[Callable[[str, str, str], bool]]) -> None:
        """
        Register a synchronous approval handler(action, description, category) -> bool.
        Useful for CLI prompts and unit tests.
        """
        with self._lock:
            self._custom_handler = handler

    def require_approval(
        self,
        action: str,
        description: str,
        category: str = "system_command",
        timeout: float = 60.0,
    ) -> bool:
        """
        Request explicit user confirmation before executing a sensitive action.

        Returns True only if explicitly approved. Fails closed (False) on
        timeout or when no UI/handler is available.
        """
        if not settings.require_action_confirmation:
            log.warning(
                f"Permission check bypassed (require_action_confirmation=False): "
                f"{category} / {action}"
            )
            return True

        with self._lock:
            handler = self._custom_handler

        if handler is not None:
            approved = bool(handler(action, description, category))
            log.info(
                f"Permission {'APPROVED' if approved else 'DENIED'} by handler: "
                f"{category} / {action}"
            )
            return approved

        # Fail closed if no UI listener is subscribed to the confirmation event
        if event_bus.subscriber_count(EVT_CONFIRMATION_REQUIRED) == 0:
            log.warning(
                f"Permission DENIED (no confirmation listener attached): "
                f"{category} / {action} — {description}"
            )
            return False

        req_id = uuid.uuid4().hex[:10]
        req = PendingRequest(
            request_id=req_id,
            action=action,
            description=description,
            category=category,
        )
        with self._lock:
            self._pending[req_id] = req

        event_bus.emit(
            EVT_CONFIRMATION_REQUIRED,
            {
                "id": req_id,
                "action": action,
                "description": description,
                "category": category,
            },
        )

        responded = req.event.wait(timeout=timeout)
        with self._lock:
            self._pending.pop(req_id, None)

        if not responded:
            log.warning(f"Permission TIMED OUT (denied): {category} / {action}")
            return False

        log.info(
            f"Permission {'APPROVED' if req.approved else 'DENIED'} by user: "
            f"{category} / {action}"
        )
        return req.approved

    def resolve_request(self, request_id: str, approved: bool) -> bool:
        """Resolve a pending UI confirmation request by ID."""
        with self._lock:
            req = self._pending.get(request_id)
        if req is None:
            return False
        req.approved = bool(approved)
        req.event.set()
        return True


permission_manager = PermissionManager()
