"""
JARVIS — Microphone Audio Stream

Captures raw PCM audio from the default microphone using sounddevice
and makes it available via a thread-safe queue.

Consumers (e.g. WakeWordDetector) call stream.read() in a loop.

Usage::

    from voice.microphone.audio_stream import MicrophoneStream

    mic = MicrophoneStream()
    mic.start()
    while True:
        chunk = mic.read()       # blocks up to `timeout` seconds
        if chunk is not None:
            process(chunk)

    mic.stop()

Hot-plug recovery::

    if not mic.is_healthy:
        mic.restart()
"""

from __future__ import annotations

import queue
import threading
import time

import numpy as np

from config.constants import AUDIO_SAMPLE_RATE, AUDIO_CHUNK_SIZE, AUDIO_CHANNELS
from core.logger import get_logger

log = get_logger(__name__)


class MicrophoneStream:
    """
    Wraps sounddevice.InputStream and exposes audio via a queue.

    Audio format: int16, mono, 16 kHz — matches OpenWakeWord & Faster-Whisper.

    Args:
        sample_rate:   PCM sample rate in Hz (default 16 000).
        chunk_size:    Frames per callback (default 1 280 = 80 ms).
        channels:      Number of channels (default 1 — mono).
        device_index:  sounddevice device index, or None for system default.
        max_queue_size: Maximum queued chunks before frames are dropped.
    """

    def __init__(
        self,
        sample_rate: int = AUDIO_SAMPLE_RATE,
        chunk_size: int = AUDIO_CHUNK_SIZE,
        channels: int = AUDIO_CHANNELS,
        device_index: int | None = None,
        max_queue_size: int = 100,
    ) -> None:
        self.sample_rate = sample_rate
        self.chunk_size = chunk_size
        self.channels = channels
        self.device_index = device_index

        self._queue: queue.Queue[np.ndarray] = queue.Queue(maxsize=max_queue_size)
        self._stream: sd.InputStream | None = None
        self._running = False
        self._healthy = False
        self._frames_read: int = 0
        self._lock = threading.Lock()

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def start(self) -> None:
        """Open the microphone stream. Raises AudioError on failure."""
        from core.exceptions import AudioError

        try:
            import sounddevice as sd  # deferred so import never fails if missing
        except ImportError:
            raise AudioError(
                "sounddevice is not installed. Run: pip install sounddevice"
            )

        with self._lock:
            if self._running:
                log.debug("MicrophoneStream.start() called while already running — ignored")
                return

            log.info(
                f"Opening microphone — device={self.device_index or 'default'}, "
                f"rate={self.sample_rate} Hz, "
                f"chunk={self.chunk_size} samples "
                f"({self.chunk_size / self.sample_rate * 1000:.0f} ms)"
            )
            try:
                self._stream = sd.InputStream(
                    samplerate=self.sample_rate,
                    channels=self.channels,
                    dtype="int16",
                    blocksize=self.chunk_size,
                    device=self.device_index,
                    callback=self._sd_callback,
                    finished_callback=self._on_stream_finished,
                )
                self._stream.start()
                self._running = True
                self._healthy = True
                log.success("Microphone stream started")
            except Exception as exc:
                self._healthy = False
                raise AudioError(f"Could not open microphone: {exc}") from exc

    def stop(self) -> None:
        """Close the microphone stream gracefully."""
        with self._lock:
            self._running = False
            self._healthy = False
            stream = self._stream
            self._stream = None

        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception as exc:
                log.debug(f"Error closing microphone stream: {exc}")

        log.info("Microphone stream stopped")

    def restart(self) -> None:
        """
        Stop and restart the microphone stream.
        Used to recover from hot-plug disconnects.
        """
        log.info("Restarting microphone stream …")
        self.stop()
        time.sleep(0.5)   # Brief pause to let OS release the device
        # Drain stale frames from the queue
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
        self.start()

    # ── Read ──────────────────────────────────────────────────────────────────

    def read(self, timeout: float = 0.1) -> np.ndarray | None:
        """
        Return the next audio chunk, or None if the queue was empty
        within *timeout* seconds.
        """
        try:
            return self._queue.get(timeout=timeout)
        except queue.Empty:
            return None

    # ── Internal ──────────────────────────────────────────────────────────────

    def _sd_callback(
        self,
        indata: np.ndarray,
        frames: int,
        time_info,
        status,   # sd.CallbackFlags — avoid top-level sd reference
    ) -> None:
        """sounddevice callback — called on a dedicated audio thread."""
        if status:
            log.warning(f"Microphone status flags: {status}")
        if not self._running:
            return
        chunk = np.squeeze(indata).astype(np.int16)
        self._frames_read += frames
        try:
            self._queue.put_nowait(chunk)
        except queue.Full:
            pass   # Drop the frame rather than block the audio thread

    def _on_stream_finished(self) -> None:
        """Called by sounddevice when the stream ends unexpectedly."""
        if self._running:
            # Stream died while we thought it was alive — mark unhealthy
            log.warning("Microphone stream finished unexpectedly (device disconnected?)")
            self._healthy = False

    # ── Properties ────────────────────────────────────────────────────────────

    @property
    def is_running(self) -> bool:
        """True if the stream is open and the start() call succeeded."""
        return self._running

    @property
    def is_healthy(self) -> bool:
        """
        True if the stream is running AND sounddevice hasn't reported
        an unexpected finish (e.g. device disconnected).
        """
        return self._running and self._healthy

    @property
    def frames_read(self) -> int:
        """Total number of audio frames captured since start()."""
        return self._frames_read

    @staticmethod
    def list_devices() -> list[dict]:
        """Return a list of available input devices for diagnostic use."""
        import sounddevice as sd  # local import — optional dependency
        devices = []
        for i, dev in enumerate(sd.query_devices()):
            if dev["max_input_channels"] > 0:
                devices.append({"index": i, "name": dev["name"]})
        return devices

    @staticmethod
    def list_output_devices() -> list[dict]:
        """Return a list of available audio output devices."""
        import sounddevice as sd

        devices = []
        for i, dev in enumerate(sd.query_devices()):
            if dev["max_output_channels"] > 0:
                devices.append({"index": i, "name": dev["name"]})
        return devices

    @staticmethod
    def calibrate_ambient_noise(
        duration_seconds: float = 2.0,
        device_index: int | None = None,
    ) -> float:
        """
        Explicit user-initiated ambient noise calibration.
        Samples local audio in memory only (never saved or uploaded) and
        returns a recommended normalized RMS silence threshold.
        """
        import sounddevice as sd
        from voice.stt.transcriber import compute_normalized_rms

        frames = int(AUDIO_SAMPLE_RATE * max(0.5, min(duration_seconds, 10.0)))
        recording = sd.rec(
            frames,
            samplerate=AUDIO_SAMPLE_RATE,
            channels=AUDIO_CHANNELS,
            dtype="int16",
            device=device_index,
        )
        sd.wait()
        rms = compute_normalized_rms(np.squeeze(recording))
        recommended = min(max(rms * 2.5, 0.01), 0.15)
        log.info(f"Ambient noise calibrated: floor_rms={rms:.4f}, recommended_threshold={recommended:.4f}")
        return round(recommended, 4)

    def __repr__(self) -> str:
        return (
            f"<MicrophoneStream rate={self.sample_rate} "
            f"chunk={self.chunk_size} "
            f"device={self.device_index or 'default'} "
            f"running={self._running} healthy={self._healthy}>"
        )
