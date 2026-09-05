"""
JARVIS — Edge-TTS Synthesizer

Converts text to speech using Microsoft Edge TTS (free, cloud-based).
Audio is saved to a temp MP3 file and played via pygame.mixer.

Requires: internet connection (Edge TTS is a cloud API).
Fallback:  if Edge TTS fails, falls back to pyttsx3 (offline).

Usage::

    from voice.tts.synthesizer import tts
    tts.speak("Hello, how can I assist you?")        # blocking
    tts.speak_async("Processing your request...")    # non-blocking thread
"""

import asyncio
import os
import tempfile
import threading

from config.constants import DEFAULT_TTS_VOICE
from config.settings import settings
from core.logger import get_logger

log = get_logger(__name__)

# ── Pygame mixer is initialised lazily on first speak() call ─────────────────
_pygame_ready = False
_pygame_lock = threading.Lock()


def _ensure_pygame() -> bool:
    """Initialise pygame.mixer once. Returns True on success."""
    global _pygame_ready
    if _pygame_ready:
        return True
    with _pygame_lock:
        if _pygame_ready:
            return True
        try:
            import pygame  # type: ignore

            pygame.mixer.init()
            _pygame_ready = True
            log.debug("pygame.mixer initialised")
            return True
        except Exception as exc:
            log.warning(f"pygame unavailable ({exc}) — TTS playback disabled")
            return False


class EdgeTTSSynthesizer:
    """
    Text-to-speech using edge-tts + pygame playback.

    - speak()       → synchronous (blocks until playback finishes)
    - speak_async() → fires a daemon thread and returns immediately
    """

    def __init__(self, voice: str = DEFAULT_TTS_VOICE) -> None:
        self.voice = voice

    # ── Public API ────────────────────────────────────────────────────────────

    def speak(self, text: str) -> None:
        """Generate and play speech synchronously."""
        log.info(f"TTS ▶  '{text}'")

        from core.event_bus import event_bus
        from config.constants import EVT_TTS_START, EVT_TTS_DONE

        event_bus.emit(EVT_TTS_START, {"text": text})
        try:
            self._speak_edge(text)
        except Exception as exc:
            log.warning(f"Edge TTS failed ({exc}), falling back to pyttsx3")
            self._speak_pyttsx3(text)
        finally:
            event_bus.emit(EVT_TTS_DONE, {"text": text})

    def speak_async(self, text: str) -> threading.Thread:
        """Speak in a background daemon thread. Returns the thread."""
        t = threading.Thread(
            target=self.speak,
            args=(text,),
            daemon=True,
            name="TTS",
        )
        t.start()
        return t

    # ── Edge TTS ──────────────────────────────────────────────────────────────

    def _speak_edge(self, text: str) -> None:
        """Generate MP3 via Edge TTS and play with pygame."""
        try:
            import edge_tts  # type: ignore
        except ImportError:
            raise RuntimeError("edge-tts not installed: pip install edge-tts")

        tmp_path = self._make_tmp_mp3()
        try:
            # Generate audio (async → sync bridge)
            asyncio.run(self._edge_generate(text, tmp_path))
            # Play
            self._play_mp3(tmp_path)
        finally:
            _safe_delete(tmp_path)

    async def _edge_generate(self, text: str, out_path: str) -> None:
        import edge_tts  # type: ignore

        communicate = edge_tts.Communicate(text, self.voice)
        await communicate.save(out_path)
        log.debug(f"TTS audio saved → {out_path}")

    # ── Pygame Playback ───────────────────────────────────────────────────────

    def _play_mp3(self, path: str) -> None:
        if not _ensure_pygame():
            log.warning("Skipping playback — pygame not available")
            return

        import pygame  # type: ignore

        pygame.mixer.music.load(path)
        pygame.mixer.music.play()
        while pygame.mixer.music.get_busy():
            pygame.time.Clock().tick(15)
        pygame.mixer.music.unload()

    # ── Fallback: pyttsx3 (offline) ───────────────────────────────────────────

    def _speak_pyttsx3(self, text: str) -> None:
        try:
            import pyttsx3  # type: ignore

            engine = pyttsx3.init()
            engine.setProperty("rate", 175)
            engine.say(text)
            engine.runAndWait()
            engine.stop()
        except Exception as exc:
            log.error(f"pyttsx3 fallback also failed: {exc}")

    # ── Helpers ───────────────────────────────────────────────────────────────

    @staticmethod
    def _make_tmp_mp3() -> str:
        fd, path = tempfile.mkstemp(suffix=".mp3", prefix="jarvis_tts_")
        os.close(fd)
        return path


def _safe_delete(path: str) -> None:
    try:
        if os.path.exists(path):
            os.unlink(path)
    except OSError:
        pass


# ── Global singleton ──────────────────────────────────────────────────────────
tts = EdgeTTSSynthesizer(voice=settings.tts_voice)
