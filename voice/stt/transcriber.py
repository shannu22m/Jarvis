"""
JARVIS — Speech-To-Text Module (Faster-Whisper, 100% Offline)
═════════════════════════════════════════════════════════════

Records audio from the microphone until silence is detected (normalized RMS
energy endpoint), then transcribes locally with faster-whisper (CTranslate2).

Fixes applied:
  - Normalizes int16 PCM samples to [-1.0, 1.0] before computing RMS so
    silence endpoint detection actually works (previously compared raw int16
    values against 0.01!).
  - Adds cancel() support for voice interruption.
  - Uses centralized settings (whisper_model, whisper_device, compute_type).
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Optional

import numpy as np

from config.constants import (
    AUDIO_SAMPLE_RATE,
    EVT_STT_FAILED,
    EVT_STT_RESULT,
    EVT_STT_STARTED,
)
from config.settings import settings
from core.event_bus import event_bus
from core.logger import get_logger

log = get_logger(__name__)

# Normalized float32 RMS threshold (audio in [-1.0, 1.0])
_DEFAULT_SILENCE_THRESHOLD = 0.015
_DEFAULT_SILENCE_TIMEOUT_SECS = 1.8
_DEFAULT_MAX_RECORD_SECS = 30.0
_DEFAULT_INITIAL_WAIT_SECS = 6.0


def compute_normalized_rms(chunk: np.ndarray) -> float:
    """
    Compute RMS energy of a PCM chunk normalized to [0.0, 1.0].

    Handles int16, int32, and float32/float64 arrays safely.
    """
    if chunk is None or chunk.size == 0:
        return 0.0
    if np.issubdtype(chunk.dtype, np.integer):
        max_val = float(np.iinfo(chunk.dtype).max)
        arr = chunk.astype(np.float32) / max_val
    else:
        arr = chunk.astype(np.float32)
    return float(np.sqrt(np.mean(arr * arr)))


class WhisperTranscriber:
    """Faster-Whisper powered offline Speech-To-Text engine."""

    def __init__(
        self,
        model_size: str = "base",
        device: str = "cpu",
        compute_type: str = "int8",
        language: Optional[str] = "en",
        silence_threshold: float = _DEFAULT_SILENCE_THRESHOLD,
    ) -> None:
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self.language = language
        self.silence_threshold = silence_threshold
        self._model = None
        self._model_lock = threading.Lock()
        self._cancel_event = threading.Event()

    # ── Public API ────────────────────────────────────────────────────────────

    def cancel(self) -> None:
        """Cancel an in-progress recording cleanly."""
        self._cancel_event.set()

    def listen_and_transcribe(
        self,
        mic_stream=None,
        max_seconds: Optional[float] = None,
        silence_timeout: Optional[float] = None,
        initial_wait: float = _DEFAULT_INITIAL_WAIT_SECS,
    ) -> str:
        """
        Record audio from the microphone until silence follows speech,
        then return the transcribed text (empty string if no speech / cancelled).
        """
        self._cancel_event.clear()
        max_s = max_seconds if max_seconds is not None else settings.stt_max_record_seconds
        sil_t = silence_timeout if silence_timeout is not None else settings.stt_silence_timeout

        event_bus.emit(EVT_STT_STARTED, {})
        log.info("STT: recording…")

        try:
            audio_data = self._record_until_silence(
                mic_stream=mic_stream,
                max_seconds=max_s,
                silence_timeout=sil_t,
                initial_wait=initial_wait,
            )
            if self._cancel_event.is_set():
                log.info("STT: recording cancelled")
                return ""
            if len(audio_data) < int(AUDIO_SAMPLE_RATE * 0.25):
                log.debug("STT: audio too short (<0.25s), ignoring")
                return ""

            text = self.transcribe_array(audio_data)
            event_bus.emit(EVT_STT_RESULT, {"text": text})
            return text

        except Exception as exc:
            log.error(f"STT failed: {exc}")
            event_bus.emit(EVT_STT_FAILED, {"error": str(exc)})
            return ""

    def transcribe_array(self, audio: np.ndarray) -> str:
        """Transcribe a raw 1-D numpy int16 or float32 audio array at 16 kHz."""
        model = self._get_model()

        if audio.dtype == np.int16:
            audio_f32 = audio.astype(np.float32) / 32768.0
        elif audio.dtype != np.float32:
            audio_f32 = audio.astype(np.float32)
        else:
            audio_f32 = audio

        segments, _info = model.transcribe(
            audio_f32,
            language=self.language,
            beam_size=5,
            word_timestamps=False,
            vad_filter=True,
            vad_parameters=dict(min_silence_duration_ms=450),
        )

        result = " ".join(seg.text.strip() for seg in segments if seg.text.strip())
        log.info(f"STT result: '{result}'")
        return result

    def transcribe_file(self, file_path: str | Path) -> str:
        """Transcribe an audio file from disk."""
        model = self._get_model()
        segments, _info = model.transcribe(
            str(file_path),
            language=self.language,
            beam_size=5,
            vad_filter=True,
        )
        return " ".join(seg.text.strip() for seg in segments if seg.text.strip())

    # ── Model Loading ─────────────────────────────────────────────────────────

    def _get_model(self):
        """Lazy-load Faster-Whisper model (thread-safe, cached)."""
        if self._model is not None:
            return self._model

        with self._model_lock:
            if self._model is not None:
                return self._model

            try:
                from faster_whisper import WhisperModel  # type: ignore

                from config.constants import WHISPER_MODELS_DIR
                WHISPER_MODELS_DIR.mkdir(parents=True, exist_ok=True)

                log.info(
                    f"Loading Faster-Whisper '{self.model_size}' on {self.device} "
                    f"[{self.compute_type}]…"
                )
                self._model = WhisperModel(
                    self.model_size,
                    device=self.device,
                    compute_type=self.compute_type,
                    download_root=str(WHISPER_MODELS_DIR),
                )
                log.success(f"Faster-Whisper model loaded: {self.model_size}")
                return self._model
            except ImportError as exc:
                raise RuntimeError(
                    "faster-whisper not installed. Run: pip install faster-whisper"
                ) from exc

    # ── Recording ─────────────────────────────────────────────────────────────

    def _record_until_silence(
        self,
        mic_stream,
        max_seconds: float,
        silence_timeout: float,
        initial_wait: float = _DEFAULT_INITIAL_WAIT_SECS,
    ) -> np.ndarray:
        """
        Record from mic_stream until `silence_timeout` seconds of silence
        follow speech, `initial_wait` expires without speech, or `max_seconds`
        elapses. Returns int16 numpy array.
        """
        own_stream = False
        if mic_stream is None:
            from voice.microphone.audio_stream import MicrophoneStream
            mic_stream = MicrophoneStream()
            mic_stream.start()
            own_stream = True

        chunks: list[np.ndarray] = []
        speech_started = False
        silence_start: Optional[float] = None
        start_ts = time.monotonic()
        deadline = start_ts + max_seconds
        no_speech_deadline = start_ts + initial_wait

        try:
            while time.monotonic() < deadline and not self._cancel_event.is_set():
                if not speech_started and time.monotonic() >= no_speech_deadline:
                    log.debug("STT: no speech detected within initial wait window")
                    break

                chunk = mic_stream.read(timeout=0.1)
                if chunk is None:
                    continue

                rms = compute_normalized_rms(chunk)
                if rms > self.silence_threshold:
                    speech_started = True
                    silence_start = None
                    chunks.append(chunk)
                elif speech_started:
                    chunks.append(chunk)  # keep trailing silence for natural phrasing
                    if silence_start is None:
                        silence_start = time.monotonic()
                    elif time.monotonic() - silence_start >= silence_timeout:
                        log.debug("STT: silence detected — stopping recording")
                        break
        finally:
            if own_stream:
                mic_stream.stop()

        if not chunks:
            return np.array([], dtype=np.int16)
        return np.concatenate(chunks)


# ── Global Singleton ──────────────────────────────────────────────────────────
stt = WhisperTranscriber(
    model_size=settings.whisper_model,
    device=settings.whisper_device,
    compute_type=settings.whisper_compute_type,
    silence_threshold=settings.stt_silence_threshold,
)
