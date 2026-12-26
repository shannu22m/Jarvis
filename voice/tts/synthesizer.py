"""
JARVIS — Offline-First Text-to-Speech Synthesizer
═════════════════════════════════════════════════

Engine priority:
  1. Piper TTS (local neural ONNX voice — fast, high quality, 100% offline)
  2. pyttsx3 (Windows SAPI5 / local offline fallback — always works offline)
  3. Edge TTS (optional — only used if explicitly configured via TTS_ENGINE=edge-tts)

Features:
  - Synchronous speak() and non-blocking speak_async()
  - Real stop() voice interruption support
  - Clean WAV playback via sounddevice (no pygame required)
  - Emits EVT_TTS_START / EVT_TTS_DONE / EVT_VOICE_INTERRUPT
"""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import tempfile
import threading
import wave
from pathlib import Path
from typing import Optional

import numpy as np

from config.constants import (
    BASE_DIR,
    EVT_TTS_DONE,
    EVT_TTS_START,
    EVT_VOICE_INTERRUPT,
)
from config.settings import settings
from core.event_bus import event_bus
from core.logger import get_logger

log = get_logger(__name__)


def _safe_delete(path: str | Path) -> None:
    try:
        p = Path(path)
        if p.exists():
            p.unlink()
    except OSError:
        pass


def _resolve_piper_model(model_path: str) -> Optional[Path]:
    """Locate a Piper ONNX voice model if present locally."""
    if not model_path:
        return None
    p = Path(model_path)
    if not p.is_absolute():
        p = BASE_DIR / p
    return p if p.exists() else None


def _resolve_piper_binary(explicit_path: str) -> Optional[str]:
    """Locate the Piper CLI executable if installed."""
    if explicit_path and Path(explicit_path).exists():
        return explicit_path
    found = shutil.which("piper")
    if found:
        return found
    venv_candidate = BASE_DIR / ".venv" / "Scripts" / "piper.exe"
    if venv_candidate.exists():
        return str(venv_candidate)
    return None


class JarvisTTSSynthesizer:
    """Offline-first TTS synthesizer with interruption support."""

    def __init__(
        self,
        engine: str = "piper",
        voice: str = "en_US-lessac-medium",
        piper_model_path: str = "models/piper/en_US-lessac-medium.onnx",
        piper_executable: str = "",
        rate: int = 175,
    ) -> None:
        self.engine = engine.lower()
        self.voice = voice
        self.piper_model_path = piper_model_path
        self.piper_executable = piper_executable
        self.rate = rate

        self._stop_event = threading.Event()
        self._speaking = False
        self._lock = threading.Lock()
        self._active_pyttsx3 = None
        self._piper_voice = None
        self._piper_checked = False

    # ── Public API ────────────────────────────────────────────────────────────

    @property
    def is_speaking(self) -> bool:
        return self._speaking

    def speak(self, text: str) -> None:
        """Synthesize and play *text* synchronously (interruptible via stop())."""
        clean = (text or "").strip()
        if not clean:
            return

        with self._lock:
            self._stop_event.clear()
            self._speaking = True

        log.info(f"TTS ▶ [{self.engine}] '{clean[:120]}'")
        event_bus.emit(EVT_TTS_START, {"text": clean, "engine": self.engine})

        try:
            if self.engine == "piper":
                try:
                    self._speak_piper(clean)
                except Exception as exc:
                    log.warning(f"Piper TTS unavailable ({exc}) — falling back to pyttsx3")
                    self._speak_pyttsx3(clean)
            elif self.engine == "edge-tts":
                try:
                    self._speak_edge(clean)
                except Exception as exc:
                    log.warning(f"Edge TTS failed ({exc}) — falling back to pyttsx3")
                    self._speak_pyttsx3(clean)
            else:
                self._speak_pyttsx3(clean)
        finally:
            with self._lock:
                self._speaking = False
                self._active_pyttsx3 = None
            event_bus.emit(EVT_TTS_DONE, {"text": clean})

    def speak_async(self, text: str) -> threading.Thread:
        """Speak in a background daemon thread. Returns the thread."""
        t = threading.Thread(target=self.speak, args=(text,), daemon=True, name="TTS")
        t.start()
        return t

    def stop(self) -> None:
        """Interrupt active TTS playback immediately."""
        self._stop_event.set()
        try:
            import sounddevice as sd  # type: ignore
            sd.stop()
        except Exception:
            pass
        engine = self._active_pyttsx3
        if engine is not None:
            try:
                engine.stop()
            except Exception:
                pass
        event_bus.emit(EVT_VOICE_INTERRUPT, {})

    def available_engines(self) -> dict[str, bool]:
        """Report which local TTS backends are currently usable."""
        piper_ok = False
        if _resolve_piper_model(self.piper_model_path) is not None:
            if _resolve_piper_binary(self.piper_executable) is not None:
                piper_ok = True
            else:
                try:
                    import piper  # type: ignore  # noqa: F401
                    piper_ok = True
                except ImportError:
                    piper_ok = False

        pyttsx3_ok = False
        try:
            import pyttsx3  # type: ignore  # noqa: F401
            pyttsx3_ok = True
        except ImportError:
            pyttsx3_ok = False

        return {"piper": piper_ok, "pyttsx3": pyttsx3_ok}

    # ── Piper TTS (Local Neural ONNX) ─────────────────────────────────────────

    def _speak_piper(self, text: str) -> None:
        model_file = _resolve_piper_model(self.piper_model_path)
        if model_file is None:
            raise FileNotFoundError(
                f"Piper voice model not found at '{self.piper_model_path}'"
            )

        wav_path = self._make_tmp_file(".wav")
        try:
            # Prefer Python piper-tts library if available
            used_lib = self._synthesize_piper_python(text, model_file, wav_path)
            if not used_lib:
                self._synthesize_piper_cli(text, model_file, wav_path)

            if not self._stop_event.is_set():
                self._play_wav(wav_path)
        finally:
            _safe_delete(wav_path)

    def _synthesize_piper_python(self, text: str, model_file: Path, out_wav: str) -> bool:
        try:
            from piper import PiperVoice  # type: ignore
        except ImportError:
            return False

        if self._piper_voice is None:
            self._piper_voice = PiperVoice.load(str(model_file))

        with wave.open(out_wav, "wb") as wf:
            self._piper_voice.synthesize_wav(text, wf)
        return True

    def _synthesize_piper_cli(self, text: str, model_file: Path, out_wav: str) -> None:
        piper_bin = _resolve_piper_binary(self.piper_executable)
        if not piper_bin:
            raise RuntimeError("Neither piper-tts Python package nor piper binary found")

        proc = subprocess.run(
            [piper_bin, "--model", str(model_file), "--output_file", out_wav],
            input=text.encode("utf-8"),
            capture_output=True,
            timeout=30,
            check=False,
        )
        if proc.returncode != 0:
            stderr = proc.stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"Piper CLI failed (rc={proc.returncode}): {stderr}")

    def _play_wav(self, wav_path: str) -> None:
        """Play a WAV file via sounddevice with interruptible wait."""
        import sounddevice as sd  # type: ignore

        with wave.open(wav_path, "rb") as wf:
            sample_rate = wf.getframerate()
            channels = wf.getnchannels()
            raw = wf.readframes(wf.getnframes())

        audio = np.frombuffer(raw, dtype=np.int16)
        if channels > 1:
            audio = audio.reshape(-1, channels)

        out_dev = getattr(settings, "audio_output_device", None)
        sd.play(audio, samplerate=sample_rate, device=out_dev)
        duration = len(audio) / float(sample_rate)
        end_event = self._stop_event
        # Wait in small slices so stop() interrupts promptly
        elapsed = 0.0
        while elapsed < duration + 0.05:
            if end_event.is_set():
                sd.stop()
                return
            end_event.wait(timeout=0.05)
            elapsed += 0.05
        sd.wait()

    # ── Fallback: pyttsx3 (Windows SAPI5 / Offline) ───────────────────────────

    def _speak_pyttsx3(self, text: str) -> None:
        if self._stop_event.is_set():
            return
        try:
            import pyttsx3  # type: ignore

            engine = pyttsx3.init()
            self._active_pyttsx3 = engine
            engine.setProperty("rate", self.rate)
            engine.say(text)
            engine.runAndWait()
            engine.stop()
        except Exception as exc:
            log.error(f"pyttsx3 offline TTS failed: {exc}")

    # ── Optional: Edge TTS (only when explicitly configured) ──────────────────

    def _speak_edge(self, text: str) -> None:
        import edge_tts  # type: ignore
        import pygame  # type: ignore

        tmp_path = self._make_tmp_file(".mp3")
        try:
            async def _gen():
                comm = edge_tts.Communicate(text, settings.edge_tts_voice)
                await comm.save(tmp_path)

            asyncio.run(_gen())
            if self._stop_event.is_set():
                return
            if not pygame.mixer.get_init():
                pygame.mixer.init()
            pygame.mixer.music.load(tmp_path)
            pygame.mixer.music.play()
            while pygame.mixer.music.get_busy() and not self._stop_event.is_set():
                self._stop_event.wait(timeout=0.05)
            if self._stop_event.is_set():
                pygame.mixer.music.stop()
            pygame.mixer.music.unload()
        finally:
            _safe_delete(tmp_path)

    @staticmethod
    def _make_tmp_file(suffix: str) -> str:
        fd, path = tempfile.mkstemp(suffix=suffix, prefix="jarvis_tts_")
        os.close(fd)
        return path


# Backwards-compatible alias for any existing imports
EdgeTTSSynthesizer = JarvisTTSSynthesizer

# ── Global Singleton ──────────────────────────────────────────────────────────
tts = JarvisTTSSynthesizer(
    engine=settings.tts_engine,
    voice=settings.tts_voice,
    piper_model_path=settings.piper_model_path,
    piper_executable=settings.piper_executable,
    rate=settings.tts_rate,
)
