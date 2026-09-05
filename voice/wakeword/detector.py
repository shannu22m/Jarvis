"""
JARVIS — Wake Word Detector
═══════════════════════════

Continuously reads audio from the microphone, optionally pre-filters frames
through Silero VAD, then feeds speech frames to OpenWakeWord.  When the
confidence score for the configured model exceeds the threshold, it emits
``'wake_word.detected'`` on the global event bus.

Architecture::

    MicrophoneStream  ──►  SileroVAD.is_speech()  ──►  OpenWakeWord.predict()
                               │  False: skip               │  score >= threshold
                               └──────────────────►  event_bus.emit('wake_word.detected')

Threading model
───────────────
- The detector runs on a **daemon thread** (never the Qt main thread).
- ``pause()`` / ``resume()`` are thread-safe and take effect within one
  audio chunk (~80 ms).
- State-gating: if the system state_manager reports the system is busy
  (SPEAKING / THINKING / EXECUTING), detection results are silently
  suppressed to prevent spurious double-triggers.

First-run note
──────────────
OpenWakeWord downloads model weights (~15 MB) from its GitHub release on the
first run only.  An internet connection is required for that initial download.
Run ``python scripts/download_wakeword_model.py`` to pre-fetch weights.

Usage::

    detector = WakeWordDetector()
    detector.start()          # spawns daemon thread + mic stream
    ...
    detector.pause()          # suppress detection (e.g. while speaking)
    detector.resume()         # re-enable detection
    detector.stop()           # full shutdown
    print(detector.stats)     # {"frames": 0, "detections": 0, "last_score": 0.0}
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Literal

import numpy as np

from config.constants import (
    DEFAULT_WAKE_WORD,
    DEFAULT_WAKE_WORD_THRESHOLD,
    EVT_WAKE_WORD_DETECTED,
    EVT_WAKE_WORD_LISTENING,
    VAD_ENABLED,
    WAKE_WORD_COOLDOWN_SECONDS,
)
from core.event_bus import event_bus
from core.exceptions import AudioError, WakeWordError
from core.logger import get_logger
from voice.microphone.audio_stream import MicrophoneStream

log = get_logger(__name__)

# ── Back-off constants ────────────────────────────────────────────────────────
_MAX_CONSECUTIVE_ERRORS = 10    # After this many consecutive errors, back off
_BACKOFF_SLEEP_SECONDS = 5.0    # Sleep duration during back-off


# ── Detector Status ───────────────────────────────────────────────────────────

DetectorStatus = Literal["stopped", "running", "paused"]


@dataclass
class DetectorStats:
    """Live statistics for the wake word detector."""
    frames_processed: int = 0
    frames_passed_vad: int = 0
    detections: int = 0
    last_score: float = 0.0
    consecutive_errors: int = 0

    def reset(self) -> None:
        self.frames_processed = 0
        self.frames_passed_vad = 0
        self.detections = 0
        self.last_score = 0.0
        self.consecutive_errors = 0

    def as_dict(self) -> dict:
        return {
            "frames_processed": self.frames_processed,
            "frames_passed_vad": self.frames_passed_vad,
            "detections": self.detections,
            "last_score": round(self.last_score, 4),
            "consecutive_errors": self.consecutive_errors,
        }


# ── Main Class ────────────────────────────────────────────────────────────────

class WakeWordDetector:
    """
    OpenWakeWord-based wake word detector with optional Silero VAD pre-filter.

    Parameters
    ----------
    model_name : str
        OpenWakeWord model identifier (e.g. ``"hey_jarvis"``).
    threshold : float
        Confidence score threshold to trigger detection (0.0–1.0).
    use_vad : bool
        Whether to enable Silero VAD pre-filtering.  Defaults to the
        ``VAD_ENABLED`` constant.  Set to ``False`` to bypass VAD entirely.
    device_index : int | None
        sounddevice device index.  ``None`` uses the system default microphone.
    """

    def __init__(
        self,
        model_name: str = DEFAULT_WAKE_WORD,
        threshold: float = DEFAULT_WAKE_WORD_THRESHOLD,
        use_vad: bool = VAD_ENABLED,
        device_index: int | None = None,
    ) -> None:
        self.model_name = model_name
        self.threshold = threshold
        self.use_vad = use_vad

        self._model = None
        self._vad = None
        self._mic = MicrophoneStream(device_index=device_index)

        self._running = False
        self._paused = False
        self._pause_event = threading.Event()
        self._pause_event.set()   # not paused initially

        self._thread: threading.Thread | None = None
        self._stats = DetectorStats()
        self._lock = threading.Lock()

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def start(self) -> None:
        """
        Load models, start the microphone, and begin detection in a daemon thread.
        Raises WakeWordError if the model cannot be loaded.
        Raises AudioError if the microphone cannot be opened.
        """
        with self._lock:
            if self._running:
                log.debug("WakeWordDetector.start() called while already running — ignored")
                return

        self._load_model()

        if self.use_vad:
            self._load_vad()

        self._mic.start()
        self._running = True
        self._paused = False
        self._pause_event.set()

        self._thread = threading.Thread(
            target=self._detect_loop,
            daemon=True,
            name="WakeWordDetector",
        )
        self._thread.start()

        event_bus.emit(EVT_WAKE_WORD_LISTENING, {"model": self.model_name})
        log.success(
            f"Wake word detector active — listening for '{self.model_name}' "
            f"(threshold={self.threshold:.2f}, vad={self.use_vad})"
        )

    def stop(self) -> None:
        """Signal the detection loop to exit and stop the microphone."""
        self._running = False
        self._pause_event.set()   # Unblock if paused so thread can exit

        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3.0)

        self._mic.stop()
        log.info("Wake word detector stopped")

    def pause(self) -> None:
        """
        Temporarily suspend detection (e.g. while JARVIS is speaking).
        Frames are still read from the mic and discarded to keep the queue clear.
        Call ``resume()`` to re-enable.
        """
        if not self._paused:
            self._paused = True
            self._pause_event.clear()
            log.debug("Wake word detector paused")

    def resume(self) -> None:
        """Re-enable detection after a pause()."""
        if self._paused:
            self._paused = False
            self._pause_event.set()
            # Reset OpenWakeWord buffers to avoid stale context causing a
            # false trigger immediately after resuming.
            self._reset_model()
            if self._vad:
                self._vad.reset()
            log.debug("Wake word detector resumed")

    def reset_stats(self) -> None:
        """Reset all detection counters to zero."""
        with self._lock:
            self._stats.reset()

    # ── Properties ────────────────────────────────────────────────────────────

    @property
    def status(self) -> DetectorStatus:
        """Returns ``'stopped'``, ``'paused'``, or ``'running'``."""
        if not self._running:
            return "stopped"
        if self._paused:
            return "paused"
        return "running"

    @property
    def stats(self) -> dict:
        """Read-only snapshot of current detection statistics."""
        with self._lock:
            return self._stats.as_dict()

    @property
    def is_healthy(self) -> bool:
        """True if the detector thread and microphone are both alive."""
        thread_ok = self._thread is not None and self._thread.is_alive()
        return self._running and thread_ok and self._mic.is_healthy

    # ── Private — Model Loading ───────────────────────────────────────────────

    def _load_model(self) -> None:
        log.info(f"Loading OpenWakeWord model: '{self.model_name}' …")
        try:
            from openwakeword.model import Model  # type: ignore

            self._model = Model(
                wakeword_models=[self.model_name],
                inference_framework="onnx",
            )
            log.success("OpenWakeWord model loaded")
        except ImportError:
            raise WakeWordError(
                "openwakeword is not installed. Run: pip install openwakeword"
            )
        except Exception as exc:
            raise WakeWordError(
                f"Failed to load OpenWakeWord model '{self.model_name}': {exc}"
            ) from exc

    def _load_vad(self) -> None:
        from voice.vad.silero_vad import SileroVAD

        self._vad = SileroVAD()
        self._vad.load()

        if not self._vad.available:
            log.warning(
                "Silero VAD unavailable — continuing without VAD pre-filter. "
                "All audio frames will be sent to OpenWakeWord."
            )

    def _reset_model(self) -> None:
        """Clear OpenWakeWord's internal prediction buffers."""
        try:
            if self._model is not None:
                self._model.reset()
        except Exception as exc:
            log.debug(f"Model reset warning: {exc}")

    # ── Private — Detection Loop ──────────────────────────────────────────────

    def _detect_loop(self) -> None:
        """
        Main inference loop — runs on the WakeWordDetector daemon thread.

        On repeated consecutive errors it backs off for a few seconds
        rather than spinning hot and flooding the logs.
        """
        log.debug("Wake word inference loop started")

        while self._running:
            # ── Hot-plug recovery ─────────────────────────────────────────────
            if not self._mic.is_healthy:
                log.warning("Microphone appears unhealthy — attempting restart …")
                try:
                    self._mic.restart()
                    self._stats.consecutive_errors = 0
                    log.success("Microphone restarted after hot-plug event")
                except AudioError as exc:
                    log.error(f"Microphone restart failed: {exc}")
                    time.sleep(_BACKOFF_SLEEP_SECONDS)
                    continue

            # ── Pause gate ────────────────────────────────────────────────────
            # Block here (while draining the mic queue) when paused
            if self._paused:
                chunk = self._mic.read(timeout=0.1)  # drain to keep queue clear
                continue

            # ── Read audio chunk ──────────────────────────────────────────────
            chunk = self._mic.read(timeout=0.1)
            if chunk is None:
                continue

            with self._lock:
                self._stats.frames_processed += 1

            # ── VAD pre-filter ────────────────────────────────────────────────
            if self._vad is not None and self._vad.available:
                if not self._vad.is_speech(chunk):
                    continue   # Silent frame — skip OpenWakeWord entirely

            with self._lock:
                self._stats.frames_passed_vad += 1

            # ── State gate ────────────────────────────────────────────────────
            # Skip inference if the system is already busy (prevents re-trigger)
            if self._system_is_busy():
                continue

            # ── OpenWakeWord inference ────────────────────────────────────────
            try:
                predictions: dict = self._model.predict(chunk)
                score: float = float(predictions.get(self.model_name, 0.0))

                with self._lock:
                    self._stats.last_score = score
                    self._stats.consecutive_errors = 0   # reset on success

                if score >= self.threshold:
                    self._on_detection(score)

            except Exception as exc:
                with self._lock:
                    self._stats.consecutive_errors += 1
                    errors = self._stats.consecutive_errors

                log.warning(f"Prediction error (skipping frame): {exc}")

                if errors >= _MAX_CONSECUTIVE_ERRORS:
                    log.error(
                        f"Too many consecutive errors ({errors}). "
                        f"Backing off for {_BACKOFF_SLEEP_SECONDS}s …"
                    )
                    time.sleep(_BACKOFF_SLEEP_SECONDS)
                    with self._lock:
                        self._stats.consecutive_errors = 0

        log.debug("Wake word inference loop exited")

    def _on_detection(self, score: float) -> None:
        """Called when the confidence score crosses the threshold."""
        with self._lock:
            self._stats.detections += 1

        log.success(
            f"🎤  Wake word detected!  "
            f"score={score:.3f}  model='{self.model_name}'"
        )

        event_bus.emit(
            EVT_WAKE_WORD_DETECTED,
            {"score": score, "model": self.model_name},
        )

        # ── Cooldown: prevents double-triggering within the window ────────────
        log.debug(f"Entering cooldown ({WAKE_WORD_COOLDOWN_SECONDS}s) …")
        time.sleep(WAKE_WORD_COOLDOWN_SECONDS)

        # Clear internal state so stale context from the wake phrase itself
        # doesn't immediately re-trigger after the cooldown expires.
        self._reset_model()
        if self._vad is not None:
            self._vad.reset()

    # ── Private — Helpers ─────────────────────────────────────────────────────

    @staticmethod
    def _system_is_busy() -> bool:
        """
        Returns True if the system is in a state where we should suppress
        wake-word detection (e.g. already speaking or processing a query).
        """
        try:
            from core.state_manager import state_manager, JarvisState

            return state_manager.state in (
                JarvisState.SPEAKING,
                JarvisState.THINKING,
                JarvisState.EXECUTING,
            )
        except Exception:
            return False   # If state_manager is unavailable, allow detection

    def __repr__(self) -> str:
        return (
            f"<WakeWordDetector model='{self.model_name}' "
            f"threshold={self.threshold} "
            f"status='{self.status}'>"
        )
