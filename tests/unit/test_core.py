"""
Unit tests for Core modules: EventBus, StateManager, and Logger.
"""

import threading
import time
import unittest

from core.event_bus import EventBus
from core.state_manager import JarvisState, StateManager


class TestEventBus(unittest.TestCase):
    """Test suite for EventBus publish/subscribe system."""

    def setUp(self):
        self.bus = EventBus()

    def test_subscribe_and_emit(self):
        received = []

        def handler(data):
            received.append(data)

        self.bus.subscribe("test.event", handler)
        self.bus.emit("test.event", {"msg": "hello"})

        self.assertEqual(len(received), 1)
        self.assertEqual(received[0], {"msg": "hello"})

    def test_unsubscribe(self):
        received = []

        def handler(data):
            received.append(data)

        self.bus.subscribe("test.event", handler)
        self.bus.unsubscribe("test.event", handler)
        self.bus.emit("test.event", {"msg": "ignored"})

        self.assertEqual(len(received), 0)

    def test_subscribe_once(self):
        received = []

        def handler(data):
            received.append(data)

        self.bus.subscribe_once("test.once", handler)
        self.bus.emit("test.once", 1)
        self.bus.emit("test.once", 2)

        self.assertEqual(received, [1])

    def test_exception_isolation(self):
        results = []

        def faulty_handler(_):
            raise RuntimeError("Boom!")

        def healthy_handler(data):
            results.append(data)

        self.bus.subscribe("test.fail", faulty_handler)
        self.bus.subscribe("test.fail", healthy_handler)

        # Should not raise exception
        self.bus.emit("test.fail", "success")
        self.assertEqual(results, ["success"])

    def test_multithreaded_emission(self):
        counter = {"count": 0}
        lock = threading.Lock()

        def handler(_):
            with lock:
                counter["count"] += 1

        self.bus.subscribe("thread.event", handler)

        threads = []
        for _ in range(10):
            t = threading.Thread(target=lambda: self.bus.emit("thread.event", None))
            threads.append(t)
            t.start()

        for t in threads:
            t.join()

        self.assertEqual(counter["count"], 10)


class TestStateManager(unittest.TestCase):
    """Test suite for StateManager state transitions and gating."""

    def setUp(self):
        self.manager = StateManager()

    def test_initial_state(self):
        self.assertEqual(self.manager.state, JarvisState.STARTING)
        self.assertFalse(self.manager.is_available())

        # Once transitioned to IDLE
        self.manager.set_state(JarvisState.IDLE)
        self.assertEqual(self.manager.state, JarvisState.IDLE)
        self.assertTrue(self.manager.is_available())

    def test_state_transitions(self):
        self.manager.set_state(JarvisState.IDLE)
        self.assertTrue(self.manager.is_available())

        self.manager.set_state(JarvisState.LISTENING)
        self.assertEqual(self.manager.state, JarvisState.LISTENING)
        self.assertFalse(self.manager.is_available())

        self.manager.set_state(JarvisState.THINKING)
        self.assertEqual(self.manager.state, JarvisState.THINKING)

        self.manager.set_state(JarvisState.SPEAKING)
        self.assertEqual(self.manager.state, JarvisState.SPEAKING)

        self.manager.set_state(JarvisState.IDLE)
        self.assertEqual(self.manager.state, JarvisState.IDLE)
        self.assertTrue(self.manager.is_available())

    def test_state_change_notification(self):
        notifications = []

        def on_change(event_data):
            notifications.append(event_data)

        from core.event_bus import event_bus
        event_bus.subscribe("system.state_changed", on_change)

        try:
            self.manager.set_state(JarvisState.LISTENING)
            self.assertTrue(any(n.get("new") == JarvisState.LISTENING for n in notifications))
        finally:
            event_bus.unsubscribe("system.state_changed", on_change)


if __name__ == "__main__":
    unittest.main()
