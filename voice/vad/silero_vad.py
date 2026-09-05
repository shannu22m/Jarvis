"""
JARVIS — Silero Voice Activity Detector (VAD)

Wraps Silero VAD to pre-filter audio frames before they reach OpenWakeWord.
Running VAD upstream removes silent / non-speech frames, which dramatically
reduces OpenWakeWord's false-positive rate.

Model: Silero VAD ONNX — uses the silero_vad.onnx bundled inside the
openwakeword package (downloaded automatically by download_wakeword_model.py).
This requires NO additional torch/torchaudio install and works fully offline.

Fallback path: If ONNX model not found → all frames pass through (no crash).

Usage::

    from voice.vad.silero_vad import SileroVAD

    vad = SileroVAD()
    vad.load()          # loads ONNX model (once per process)

    if vad.is_speech(audio_chunk):
        # pass chunk to OpenWakeWord
        ...

Design notes
────────────
- Uses onnxruntime (already a hard dep of openwakeword) — no new packages.
- Thread-safe: model loaded once; is_speech() is called from a single
  detector thread only.
- If the model file is missing or onnxruntime fails, is_speech() returns True
  so all frames reach OpenWakeWord (safe pass-through, no crash).
"""

from __future__ import annotations

import numpy as np

from config.constants import AUDIO_SAMPLE_RATE, VAD_SPEECH_THRESHOLD
from core.logger import get_logger

log = get_logger(__name__)

# Silero VAD expects exactly 512 samples at 16 kHz (32 ms per sub-frame).
# Our chunks are 1 280 samples (80 ms) — split into sub-frames.
_SILERO_CHUNK = 512

# Hidden state shapes for the Silero VAD ONNX model
_H_SHAPE = (2, 1, 64)
_C_SHAPE = (2, 1, 64)


def _find_silero_onnx() -> str | None:
    """
    Locate the silero_vad.onnx model file.
    OpenWakeWord downloads it automatically alongside hey_jarvis.
    """
    try:
        import openwakeword
        from pathlib import Path

        oww_dir = Path(openwakeword.__file__).parent / "resources" / "models"
        candidate = oww_dir / "silero_vad.onnx"
        if candidate.exists():
            return str(candidate)
    except Exception:
        pass
    return None


class SileroVAD:
    """
    Silero VAD wrapper backed by ONNX Runtime.

    Uses the silero_vad.onnx that OpenWakeWord automatically downloads,
    so no separate torch install is required.

    Attributes:
        threshold:  Speech confidence threshold (0.0-1.0). Default 0.5.
        available:  True once the model has been loaded successfully.
    """

    def __init__(self, threshold: float = VAD_SPEECH_THRESHOLD) -> None:
        self.threshold = threshold
        self.available: bool = False

        self._session = None   # onnxruntime.InferenceSession
        self._h = None         # hidden state (numpy)
        self._c = None         # cell state (numpy)

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def load(self) -> None:
        """
        Load the Silero VAD ONNX model.
        Safe to call multiple times — loads only once.
        Falls back to pass-through mode if the model file is not found.
        """
        if self.available:
            return

        model_path = _find_silero_onnx()
        if model_path is None:
            log.warning(
                "silero_vad.onnx not found in openwakeword resources. "
                "Run 'python scripts/download_wakeword_model.py' to download it. "
                "Silero VAD disabled — all audio frames will pass through."
            )
            return

        log.info(f"Loading Silero VAD ONNX model from: {model_path}")
        try:
            import onnxruntime as ort  # type: ignore

            opts = ort.SessionOptions()
            opts.inter_op_num_threads = 1
            opts.intra_op_num_threads = 1
            opts.log_severity_level = 3   # suppress onnxruntime INFO logs

            self._session = ort.InferenceSession(
                model_path,
                sess_options=opts,
                providers=["CPUExecutionProvider"],
            )
            self._reset_states()
            self.available = True
            log.success(
                f"Silero VAD loaded (ONNX, threshold={self.threshold:.2f})"
            )
        except ImportError:
            log.warning(
                "onnxruntime not installed. "
                "Run: pip install onnxruntime  — VAD disabled (pass-through mode)."
            )
        except Exception as exc:
            log.warning(
                f"Silero VAD failed to load ({exc}). "
                "Falling back to pass-through mode (no VAD)."
            )

    # ── Public API ────────────────────────────────────────────────────────────

    def is_speech(self, chunk: np.ndarray) -> bool:
        """
        Return True if the audio chunk contains human speech.

        Args:
            chunk: int16 numpy array, 16 kHz mono, any length.
                   Split into 512-sample sub-frames internally.

        Returns:
            True  — send this chunk to OpenWakeWord.
            False — silent / non-speech; caller should skip the chunk.
        """
        if not self.available or self._session is None:
            return True   # pass-through: VAD unavailable

        try:
            # Normalise to float32 in [-1, 1]
            audio_f32 = chunk.astype(np.float32) / 32768.0

            for start in range(0, len(audio_f32), _SILERO_CHUNK):
                sub = audio_f32[start: start + _SILERO_CHUNK]
                if len(sub) < _SILERO_CHUNK:
                    sub = np.pad(sub, (0, _SILERO_CHUNK - len(sub)))

                # ONNX model input: (1, 512) float32
                x = sub[np.newaxis, :]   # shape (1, 512)

                ort_inputs = {
                    "input": x,
                    "h": self._h,
                    "c": self._c,
                    "sr": np.array(AUDIO_SAMPLE_RATE, dtype=np.int64),
                }
                out, self._h, self._c = self._session.run(None, ort_inputs)
                score: float = float(out[0][0])

                if score >= self.threshold:
                    return True

            return False

        except Exception as exc:
            log.debug(f"VAD prediction error (passing frame through): {exc}")
            return True   # fail open — don't drop audio on errors

    def reset(self) -> None:
        """Reset Silero's hidden states (call after wake word cooldown)."""
        if self.available:
            self._reset_states()

    # ── Internal ──────────────────────────────────────────────────────────────

    def _reset_states(self) -> None:
        self._h = np.zeros(_H_SHAPE, dtype=np.float32)
        self._c = np.zeros(_C_SHAPE, dtype=np.float32)

    # ── Properties ────────────────────────────────────────────────────────────

    @property
    def is_loaded(self) -> bool:
        return self.available

    def __repr__(self) -> str:
        return (
            f"<SileroVAD threshold={self.threshold} "
            f"available={self.available}>"
        )
