"""
JARVIS — Main Application (QApplication subclass)

Orchestrates all Phase 1 components:
  ┌──────────────────────────────────────────┐
  │  Qt Main Thread                          │
  │   JarvisApp                             │
  │     ├── SystemTray                      │
  │     └── JarvisPopup                     │
  └──────────────────────────────────────────┘
        ↑  Qt Signals (thread-safe bridge)
  ┌──────────────────────────────────────────┐
  │  Daemon Thread: WakeWordDetector         │
  │     MicrophoneStream → OpenWakeWord      │
  │     → event_bus.emit(wake_word.detected) │
  └──────────────────────────────────────────┘
        ↓  daemon thread
  ┌──────────────────────────────────────────┐
  │  Daemon Thread: TTS                      │
  │     EdgeTTSSynthesizer → pygame          │
  └──────────────────────────────────────────┘

Key design rule: NEVER touch Qt widgets from a non-main thread.
The _JarvisSignals bridge converts event-bus callbacks (which may
arrive on any thread) into Qt signal emissions, which Qt
automatically delivers on the main thread.
"""

import sys
import threading

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from config.constants import (
    EVT_STATE_CHANGED,
    EVT_WAKE_WORD_DETECTED,
    GREETING_MESSAGE,
)
from core.event_bus import event_bus
from core.logger import get_logger
from core.state_manager import JarvisState, state_manager

log = get_logger(__name__)


# ─── Thread-Safe Qt Signal Bridge ─────────────────────────────────────────────

class _Signals(QObject):
    """
    Qt signals are automatically marshalled to the receiver's thread.
    Using this QObject as the bridge makes cross-thread UI updates safe.
    """
    wake_word = Signal(dict)   # payload: {"score": float, "model": str}
    state_changed = Signal(str)  # payload: label string


# ─── Main Application ─────────────────────────────────────────────────────────

class JarvisApp(QApplication):
    """
    The single QApplication instance for JARVIS.

    Lifecycle:
        app = JarvisApp()
        app.start()           # kicks off background services
        sys.exit(app.exec())  # enters Qt event loop
    """

    def __init__(self) -> None:
        super().__init__(sys.argv)
        self.setQuitOnLastWindowClosed(False)
        self.setApplicationName("JARVIS")
        self.setApplicationVersion("0.1.0")

        # ── Signal bridge ──────────────────────────────────────────────────────
        self._sig = _Signals()
        self._sig.wake_word.connect(self._on_wake_word_main)
        self._sig.state_changed.connect(self._on_state_main)

        # ── Lazy-import heavy modules to keep startup fast ──────────────────
        from modules.desktop_core.popup import JarvisPopup
        from modules.desktop_core.tray import SystemTray
        from voice.tts.synthesizer import tts
        from voice.wakeword.detector import WakeWordDetector

        self._tray = SystemTray(self)
        self._tray.show()

        self._popup = JarvisPopup()
        self._tts = tts
        self._detector = WakeWordDetector()

        # ── Wire event bus → Qt signals ────────────────────────────────────
        event_bus.subscribe(EVT_WAKE_WORD_DETECTED, self._bridge_wake_word)
        event_bus.subscribe(EVT_STATE_CHANGED, self._bridge_state)

        log.success("JarvisApp ready")

    # ── Public ────────────────────────────────────────────────────────────────

    def start(self) -> None:
        """Transition to IDLE and start background services."""
        state_manager.set_state(JarvisState.IDLE)

        threading.Thread(
            target=self._run_detector,
            daemon=True,
            name="DetectorInit",
        ).start()

        self._tray.showMessage(
            "JARVIS",
            "Running in the background.\nSay  'Hey Jarvis'  to activate.",
            msecs=3500,
        )
        log.info("JARVIS is running. Say 'Hey Jarvis' to activate.")

    def quit_jarvis(self) -> None:
        """Graceful shutdown."""
        log.info("Shutting down JARVIS…")
        try:
            self._detector.stop()
        except Exception:
            pass
        self.quit()

    # ── Bridge callbacks (called from detector / event-bus thread) ────────────

    def _bridge_wake_word(self, data: dict) -> None:
        self._sig.wake_word.emit(data or {})

    def _bridge_state(self, data: dict) -> None:
        label = (data or {}).get("label", "Idle")
        self._sig.state_changed.emit(label)

    # ── Qt slot handlers (always on Qt main thread — safe to touch UI) ────────

    def _on_wake_word_main(self, data: dict) -> None:
        """Show popup and speak greeting."""
        if not state_manager.is_available():
            log.debug("Wake word received but system is busy — ignoring")
            return

        state_manager.set_state(JarvisState.SPEAKING)
        self._popup.show_greeting(GREETING_MESSAGE)

        # Pause detection while we're speaking to prevent the TTS audio
        # from triggering another wake-word event.
        self._detector.pause()

        def _speak_then_idle() -> None:
            try:
                self._tts.speak(GREETING_MESSAGE)
            finally:
                state_manager.set_state(JarvisState.IDLE)
                self._detector.resume()

        threading.Thread(target=_speak_then_idle, daemon=True, name="TTS").start()

    def _on_state_main(self, label: str) -> None:
        self._tray.update_status(label)

    # ── Internal ──────────────────────────────────────────────────────────────

    def _run_detector(self) -> None:
        """Start the wake word detector (runs in a separate thread)."""
        try:
            self._detector.start()
        except Exception as exc:
            log.error(f"Wake word detector failed to start: {exc}")
            state_manager.set_state(JarvisState.ERROR)
