"""
JARVIS — Main Application (QApplication subclass)

Orchestrates all desktop components cleanly across threads:
  - Qt Main Thread: SystemTray, JarvisPopup, DashboardWindow, Reminder timer
  - Daemon Thread: WakeWordDetector (Mic → Silero VAD → OpenWakeWord)
  - Daemon Thread: ConversationEngine (STT → MasterAgent → TTS)

Key design rule: NEVER touch Qt widgets from a non-main thread.
"""

from __future__ import annotations

import sys
import threading
from datetime import datetime, timezone

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication

from config.constants import (
    APP_NAME,
    APP_VERSION,
    EVT_CONFIRMATION_REQUIRED,
    EVT_CONVERSATION_RESPONSE,
    EVT_STATE_CHANGED,
    EVT_WAKE_WORD_DETECTED,
    GREETING_MESSAGE,
)
from config.settings import settings
from core.event_bus import event_bus
from core.logger import get_logger
from core.state_manager import JarvisState, state_manager

log = get_logger(__name__)


# ─── Thread-Safe Qt Signal Bridge ─────────────────────────────────────────────

class _Signals(QObject):
    """Marshals event-bus payloads from worker threads onto the Qt main thread."""

    wake_word = Signal(dict)              # {"score": float, "model": str}
    state_changed = Signal(str)           # human-readable label
    conversation_response = Signal(str)   # response text
    confirmation_required = Signal(dict)  # {"id": str, "action": str, "description": str}
    reminder_due = Signal(str, str)       # (title, message)


# ─── Main Application ─────────────────────────────────────────────────────────

class JarvisApp(QApplication):
    """The single QApplication instance for JARVIS."""

    def __init__(self) -> None:
        super().__init__(sys.argv)
        self.setQuitOnLastWindowClosed(False)
        self.setApplicationName(APP_NAME)
        self.setApplicationVersion(APP_VERSION)

        self._shutting_down = False
        self._dashboard = None
        self._mic_muted = False

        # ── Signal bridge ──────────────────────────────────────────────────────
        self._sig = _Signals()
        self._sig.wake_word.connect(self._on_wake_word_main)
        self._sig.state_changed.connect(self._on_state_main)
        self._sig.conversation_response.connect(self._on_response_main)
        self._sig.confirmation_required.connect(self._on_confirmation_main)
        self._sig.reminder_due.connect(self._on_reminder_main)

        # ── Lazy-import heavy modules to keep startup fast ──────────────────
        from ai.conversation import conversation_engine
        from modules.desktop_core.popup import JarvisPopup
        from modules.desktop_core.tray import SystemTray
        from voice.tts.synthesizer import tts
        from voice.wakeword.detector import WakeWordDetector

        self._tray = SystemTray(self)
        self._tray.show()

        self._popup = JarvisPopup()
        self._tts = tts
        self._detector = WakeWordDetector(
            model_name=settings.wake_word_model,
            threshold=settings.wake_word_threshold,
        )
        self._conv_engine = conversation_engine

        # ── Wire event bus → Qt signals ────────────────────────────────────
        event_bus.subscribe(EVT_WAKE_WORD_DETECTED, self._bridge_wake_word)
        event_bus.subscribe(EVT_STATE_CHANGED, self._bridge_state)
        event_bus.subscribe(EVT_CONVERSATION_RESPONSE, self._bridge_response)
        event_bus.subscribe(EVT_CONFIRMATION_REQUIRED, self._bridge_confirmation)

        # ── APScheduler / fallback reminder polling ─────────────────────────
        self._scheduler = None
        self._reminder_timer = QTimer(self)
        self._reminder_timer.timeout.connect(self._check_reminders)
        self._reminder_timer.setInterval(30_000)

        log.success("JarvisApp ready — full pipeline active")

    # ── Public Lifecycle API ──────────────────────────────────────────────────

    def start(self) -> None:
        """Transition to IDLE and start background services."""
        state_manager.set_state(JarvisState.IDLE)

        threading.Thread(
            target=self._run_detector,
            daemon=True,
            name="DetectorInit",
        ).start()

        self._start_scheduler()
        if self._scheduler is None:
            self._reminder_timer.start()

        self._tray.showMessage(
            APP_NAME,
            f"Running in the background.\nSay 'Hey Jarvis' to activate, {settings.user_name}.",
            msecs=3500,
        )
        log.info("JARVIS is running. Say 'Hey Jarvis' to activate.")

    def toggle_microphone(self) -> bool:
        """Mute/unmute background wake-word listening. Returns new muted state."""
        self._mic_muted = not self._mic_muted
        if self._mic_muted:
            self._detector.pause()
            state_manager.set_state(JarvisState.SLEEPING)
            log.info("Microphone muted (wake-word detection paused)")
        else:
            self._detector.resume()
            state_manager.set_state(JarvisState.IDLE)
            log.info("Microphone unmuted (wake-word detection resumed)")
        return self._mic_muted

    def interrupt_speech(self) -> None:
        """Stop ongoing TTS playback immediately."""
        try:
            self._tts.stop()
            log.info("Speech interrupted by user")
        except Exception as exc:
            log.debug(f"Interrupt speech error: {exc}")

    def quit_jarvis(self) -> None:
        """Idempotent graceful shutdown."""
        if self._shutting_down:
            return
        self._shutting_down = True
        log.info("Shutting down JARVIS…")

        try:
            self._reminder_timer.stop()
        except Exception:
            pass

        if self._scheduler is not None:
            try:
                self._scheduler.shutdown(wait=False)
            except Exception:
                pass

        try:
            self._tts.stop()
        except Exception:
            pass

        try:
            self._detector.stop()
        except Exception:
            pass

        # Detach event bus handlers
        event_bus.unsubscribe(EVT_WAKE_WORD_DETECTED, self._bridge_wake_word)
        event_bus.unsubscribe(EVT_STATE_CHANGED, self._bridge_state)
        event_bus.unsubscribe(EVT_CONVERSATION_RESPONSE, self._bridge_response)
        event_bus.unsubscribe(EVT_CONFIRMATION_REQUIRED, self._bridge_confirmation)

        self.quit()

    def open_dashboard(self, section: str | None = None) -> None:
        """Open the JARVIS dashboard window, optionally jumping to a section."""
        try:
            from modules.dashboard.window import DashboardWindow

            if self._dashboard is None:
                self._dashboard = DashboardWindow()
            if section and hasattr(self._dashboard, "navigate_to"):
                self._dashboard.navigate_to(section)
            self._dashboard.show()
            self._dashboard.raise_()
            self._dashboard.activateWindow()
        except Exception as exc:
            log.error(f"Dashboard open failed: {exc}")

    # ── Event-bus Bridges (background thread safe) ────────────────────────────

    def _bridge_wake_word(self, data: dict) -> None:
        self._sig.wake_word.emit(data or {})

    def _bridge_state(self, data: dict) -> None:
        label = (data or {}).get("label", "Idle")
        self._sig.state_changed.emit(label)

    def _bridge_response(self, data: dict) -> None:
        text = (data or {}).get("text", "")
        if text:
            self._sig.conversation_response.emit(text)

    def _bridge_confirmation(self, data: dict) -> None:
        self._sig.confirmation_required.emit(data or {})

    # ── Qt Slot Handlers (always on Qt main thread) ───────────────────────────

    def _on_wake_word_main(self, data: dict) -> None:
        """Wake word detected → pause detector → greet → full voice turn → resume."""
        if self._mic_muted or not state_manager.is_available():
            log.debug("Wake word received while muted or busy — ignoring")
            return

        score = float(data.get("score", 0.0))
        greeting = settings.greeting_message or GREETING_MESSAGE
        log.info(f"Wake word detected (score={score:.3f})")

        self._popup.show_greeting(greeting)
        self._detector.pause()

        def _run_pipeline() -> None:
            try:
                # 1. Speak greeting synchronously so mic doesn't capture our own voice
                self._tts.speak(greeting)
                # 2. Run the full STT → MasterAgent → TTS turn synchronously in this worker thread
                self._conv_engine.run_conversation_turn()
            except Exception as exc:
                log.error(f"Wake word pipeline error: {exc}")
                state_manager.set_state(JarvisState.IDLE)
            finally:
                # Only resume AFTER the entire conversation turn completes (and if not muted)
                if not self._mic_muted and not self._shutting_down:
                    self._detector.resume()

        threading.Thread(
            target=_run_pipeline,
            daemon=True,
            name="WakeWordPipeline",
        ).start()

    def _on_response_main(self, text: str) -> None:
        """Update popup with the agent response text."""
        if self._popup.isVisible():
            self._popup.show_response(text)

    def _on_state_main(self, label: str) -> None:
        self._tray.update_status(label)

    def _on_confirmation_main(self, data: dict) -> None:
        """Prompt the user before any sensitive/destructive action."""
        from PySide6.QtWidgets import QMessageBox
        from security.permissions import permission_manager

        req_id = data.get("id", "")
        action = data.get("action", "Sensitive Action")
        description = data.get("description", "Do you want to allow this action?")

        reply = QMessageBox.question(
            self._dashboard,
            f"JARVIS Permission Required — {action}",
            f"{description}\n\nAllow JARVIS to proceed?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        permission_manager.resolve_request(
            req_id,
            approved=(reply == QMessageBox.StandardButton.Yes),
        )

    def _on_reminder_main(self, title: str, message: str) -> None:
        self._tray.showMessage(f"Reminder: {title}", message, msecs=8000)
        if state_manager.is_available() and not self._mic_muted:
            threading.Thread(
                target=self._tts.speak,
                args=(f"Reminder: {title}",),
                daemon=True,
                name="ReminderTTS",
            ).start()

    # ── Internal Helpers ──────────────────────────────────────────────────────

    def _run_detector(self) -> None:
        """Start the wake word detector in a separate thread."""
        try:
            self._detector.start()
        except Exception as exc:
            log.error(f"Wake word detector failed to start: {exc}")
            state_manager.set_state(JarvisState.ERROR)

    def _start_scheduler(self) -> None:
        """Start APScheduler if installed for recurring reminders/tasks."""
        try:
            from apscheduler.schedulers.background import BackgroundScheduler

            scheduler = BackgroundScheduler(timezone="UTC")
            scheduler.add_job(
                self._check_reminders,
                "interval",
                seconds=30,
                id="jarvis_reminder_check",
                replace_existing=True,
            )
            scheduler.start()
            self._scheduler = scheduler
            log.info("APScheduler started for background reminder monitoring")
        except ImportError:
            log.debug("APScheduler not installed — using QTimer fallback for reminders")
        except Exception as exc:
            log.warning(f"APScheduler failed to start ({exc}) — using QTimer fallback")

    def _check_reminders(self) -> None:
        """Poll SQLite for due/overdue reminders, reschedule recurring ones, avoid duplicates."""
        try:
            from ai.agents.task import compute_next_occurrence
            from core.timezone_utils import ensure_utc, format_local, now_utc
            from database.models import Reminder
            from database.session import get_db_session

            current_utc = now_utc()

            with get_db_session() as session:
                pending = (
                    session.query(Reminder)
                    .filter(
                        Reminder.is_triggered == False,  # noqa: E712
                        Reminder.is_dismissed == False,  # noqa: E712
                    )
                    .all()
                )
                for reminder in pending:
                    if reminder.remind_at is None:
                        continue
                    due_utc = ensure_utc(reminder.remind_at, assume_local=False)
                    if due_utc <= current_utc:
                        overdue = (current_utc - due_utc).total_seconds() > 300
                        reminder.is_triggered = True
                        label = f"{reminder.title} (overdue)" if overdue else reminder.title
                        msg = reminder.message or f"Scheduled for {format_local(due_utc, '%I:%M %p')}"
                        log.info(f"Reminder triggered: '{label}'")
                        self._sig.reminder_due.emit(label, msg)

                        # Schedule next occurrence for recurring reminders
                        next_utc = compute_next_occurrence(due_utc, reminder.recurrence or "none")
                        if next_utc is not None:
                            while next_utc <= current_utc:
                                stepped = compute_next_occurrence(next_utc, reminder.recurrence)
                                if stepped is None:
                                    break
                                next_utc = stepped
                            session.add(
                                Reminder(
                                    user_id=reminder.user_id,
                                    title=reminder.title,
                                    message=reminder.message,
                                    remind_at=next_utc,
                                    recurrence=reminder.recurrence,
                                )
                            )
        except Exception as exc:
            log.debug(f"Reminder check error: {type(exc).__name__}")
