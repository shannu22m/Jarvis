"""
JARVIS — Thread-Safe Event Bus (Pub/Sub)

Modules communicate by emitting named events rather than calling
each other directly, keeping all modules loosely coupled.

Usage::

    from core.event_bus import event_bus

    # Subscribe
    event_bus.subscribe("wake_word.detected", my_handler)

    # Emit from any thread
    event_bus.emit("wake_word.detected", {"score": 0.92})

    # Unsubscribe
    event_bus.unsubscribe("wake_word.detected", my_handler)
"""

import threading
from collections import defaultdict
from typing import Any, Callable

from loguru import logger


class EventBus:
    """
    Lightweight synchronous publish-subscribe bus.

    - Thread-safe: subscribers and emit() are both protected by an RLock.
    - Callbacks are invoked synchronously in the emitting thread.
      If a callback needs to update Qt UI, it should emit a Qt Signal instead
      of touching widgets directly (see JarvisApp for the pattern).
    """

    def __init__(self) -> None:
        self._subscribers: dict[str, list[Callable]] = defaultdict(list)
        self._lock = threading.RLock()

    # ── Subscription ──────────────────────────────────────────────────────────

    def subscribe(self, event: str, callback: Callable) -> None:
        """Register *callback* to be called whenever *event* is emitted."""
        with self._lock:
            if callback not in self._subscribers[event]:
                self._subscribers[event].append(callback)
        logger.debug(f"EventBus ← subscribed '{event}' → {callback.__qualname__}")

    def unsubscribe(self, event: str, callback: Callable) -> None:
        """Remove *callback* from *event* subscribers (silent if not found)."""
        with self._lock:
            try:
                self._subscribers[event].remove(callback)
            except ValueError:
                pass

    def subscribe_once(self, event: str, callback: Callable) -> None:
        """Subscribe so that *callback* is called only once, then removed."""

        def _wrapper(data: Any) -> None:
            callback(data)
            self.unsubscribe(event, _wrapper)

        _wrapper.__qualname__ = f"once({callback.__qualname__})"
        self.subscribe(event, _wrapper)

    # ── Emission ──────────────────────────────────────────────────────────────

    def emit(self, event: str, data: Any = None) -> None:
        """
        Emit *event* with optional *data* payload.
        All registered callbacks are called in registration order.
        Exceptions in individual callbacks are caught and logged so that
        one bad callback cannot break the others.
        """
        with self._lock:
            callbacks = list(self._subscribers.get(event, []))

        if not callbacks:
            return

        logger.debug(f"EventBus → emitting '{event}' to {len(callbacks)} subscriber(s)")
        for cb in callbacks:
            try:
                cb(data)
            except Exception as exc:
                logger.error(
                    f"EventBus: unhandled exception in callback "
                    f"'{cb.__qualname__}' for event '{event}': {exc}"
                )

    # ── Utility ───────────────────────────────────────────────────────────────

    def clear(self, event: str | None = None) -> None:
        """Remove all subscribers for *event*, or all events if None."""
        with self._lock:
            if event:
                self._subscribers.pop(event, None)
            else:
                self._subscribers.clear()

    def subscriber_count(self, event: str) -> int:
        with self._lock:
            return len(self._subscribers.get(event, []))

    def __repr__(self) -> str:
        with self._lock:
            total = sum(len(v) for v in self._subscribers.values())
        return f"<EventBus events={len(self._subscribers)} subscribers={total}>"


# ── Global singleton ──────────────────────────────────────────────────────────
event_bus = EventBus()
