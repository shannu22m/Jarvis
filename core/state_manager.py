"""
JARVIS — State Manager

Tracks the system's current operational state and broadcasts
state-change events via the event bus.

States:
    STARTING  → App is initialising
    IDLE      → Waiting for wake word (background listening)
    LISTENING → Wake word detected; recording user speech
    THINKING  → LLM is processing the request
    SPEAKING  → TTS is playing the response
    EXECUTING → Running a desktop automation task
    SLEEPING  → Intentionally paused/muted by user
    ERROR     → A non-fatal error occurred

Usage::

    from core.state_manager import state_manager, JarvisState
    state_manager.set_state(JarvisState.LISTENING)
    print(state_manager.label)   # "Listening…"
"""

import threading
from enum import Enum
from typing import Callable

from loguru import logger


class JarvisState(Enum):
    STARTING = "starting"
    IDLE = "idle"
    LISTENING = "listening"
    THINKING = "thinking"
    SPEAKING = "speaking"
    EXECUTING = "executing"
    SLEEPING = "sleeping"
    ERROR = "error"


# Human-readable labels shown in the tray / UI
STATE_LABELS: dict[JarvisState, str] = {
    JarvisState.STARTING:  "Starting…",
    JarvisState.IDLE:      "Idle",
    JarvisState.LISTENING: "Listening…",
    JarvisState.THINKING:  "Thinking…",
    JarvisState.SPEAKING:  "Speaking…",
    JarvisState.EXECUTING: "Executing…",
    JarvisState.SLEEPING:  "Sleeping",
    JarvisState.ERROR:     "Error",
}


class StateManager:
    """
    Thread-safe finite-state machine for JARVIS operational states.
    Emits 'system.state_changed' on every transition.
    """

    def __init__(self) -> None:
        self._state: JarvisState = JarvisState.STARTING
        self._lock = threading.RLock()

    # ── Read ──────────────────────────────────────────────────────────────────

    @property
    def state(self) -> JarvisState:
        with self._lock:
            return self._state

    @property
    def label(self) -> str:
        """Human-readable label for the current state."""
        return STATE_LABELS.get(self.state, "Unknown")

    def is_idle(self) -> bool:
        return self.state == JarvisState.IDLE

    def is_available(self) -> bool:
        """True if JARVIS can accept a new wake-word activation."""
        return self.state in (JarvisState.IDLE, JarvisState.SLEEPING)

    # ── Write ─────────────────────────────────────────────────────────────────

    def set_state(self, new_state: JarvisState) -> None:
        """
        Transition to *new_state* and emit 'system.state_changed'.
        Safe to call from any thread.
        """
        with self._lock:
            old_state = self._state
            if old_state == new_state:
                return
            self._state = new_state

        logger.debug(f"State  {old_state.value} → {new_state.value}")

        # Lazy import to avoid circular dependency at module-load time
        from core.event_bus import event_bus
        from config.constants import EVT_STATE_CHANGED

        event_bus.emit(
            EVT_STATE_CHANGED,
            {
                "old": old_state,
                "new": new_state,
                "label": STATE_LABELS[new_state],
            },
        )


# ── Global singleton ──────────────────────────────────────────────────────────
state_manager = StateManager()
