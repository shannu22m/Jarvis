"""
JARVIS — Conversation Engine
════════════════════════════

Connects the full voice pipeline cleanly:

  Wake Word → STT (Faster-Whisper) → Master Agent (LangGraph/Ollama) → TTS (Piper/pyttsx3)

Features:
  - Synchronous run_conversation_turn() so wake-word pause/resume has NO race condition
  - Optional multi-turn conversation mode (keeps listening for quick follow-ups)
  - Voice interruption support via interrupt()
  - Clean single-source event emission (MasterAgent owns query/response events)
"""

from __future__ import annotations

import threading
from typing import Optional

from config.settings import settings
from core.logger import get_logger
from core.state_manager import JarvisState, state_manager

log = get_logger(__name__)

_EXIT_PHRASES = frozenset({
    "stop listening",
    "never mind",
    "nevermind",
    "cancel",
    "goodbye",
    "bye jarvis",
    "go to sleep",
    "that's all",
    "thats all",
    "nothing else",
})


class ConversationEngine:
    """Orchestrates voice and text conversation turns."""

    def __init__(self, user_id: int = 1) -> None:
        self.user_id = user_id
        self._active = False
        self._lock = threading.Lock()

    @property
    def is_active(self) -> bool:
        return self._active

    def handle_wake_word_event(self, data: dict) -> None:
        """Spawn a background conversation turn (kept for backwards compatibility)."""
        if self._active:
            log.debug("Conversation already in progress — ignoring wake word")
            return
        threading.Thread(
            target=self.run_conversation_turn,
            daemon=True,
            name="ConversationPipeline",
        ).start()

    def run_conversation_turn(self, allow_followup: Optional[bool] = None) -> None:
        """
        Execute a full voice turn synchronously on the calling worker thread.

        If conversation mode is enabled, continues listening for a follow-up
        utterance until silence or an exit phrase is spoken.
        """
        with self._lock:
            if self._active:
                log.debug("Conversation already active — skipping duplicate turn")
                return
            self._active = True

        followup = settings.conversation_mode if allow_followup is None else allow_followup
        max_turns = 5 if followup else 1

        from ai.agents.master import master_agent
        from voice.stt.transcriber import stt
        from voice.tts.synthesizer import tts

        try:
            for turn in range(max_turns):
                state_manager.set_state(JarvisState.LISTENING)
                initial_wait = 6.0 if turn == 0 else settings.conversation_followup_timeout
                log.info(f"Conversation: listening (turn {turn + 1}/{max_turns})…")

                text = stt.listen_and_transcribe(initial_wait=initial_wait)
                if not text or len(text.strip()) < 2:
                    if turn == 0:
                        log.info("Conversation: no speech detected")
                    else:
                        log.debug("Conversation: follow-up window timed out — returning to idle")
                    break

                cleaned = text.strip()
                if cleaned.lower().strip(".!?") in _EXIT_PHRASES:
                    state_manager.set_state(JarvisState.SPEAKING)
                    tts.speak(f"Standing by, {settings.user_name}.")
                    break

                log.info(f"Conversation: transcribed → '{cleaned}'")

                state_manager.set_state(JarvisState.THINKING)
                response = master_agent.process(cleaned)
                if not response:
                    response = "I'm sorry, I didn't quite catch that. Could you repeat?"

                log.info(f"Conversation: response → '{response[:80]}'")

                state_manager.set_state(JarvisState.SPEAKING)
                tts.speak(response)

                if not followup:
                    break
        except Exception as exc:
            log.error(f"Conversation pipeline error: {exc}")
            try:
                tts.speak("I encountered an error. Please try again.")
            except Exception:
                pass
        finally:
            with self._lock:
                self._active = False
            state_manager.set_state(JarvisState.IDLE)

    def interrupt(self) -> None:
        """Interrupt active speech or recording immediately."""
        from voice.stt.transcriber import stt
        from voice.tts.synthesizer import tts

        stt.cancel()
        tts.stop()

    def process_text(self, text: str) -> str:
        """Process a text input directly (dashboard / FastAPI / tests)."""
        from ai.agents.master import master_agent

        state_manager.set_state(JarvisState.THINKING)
        try:
            return master_agent.process(text)
        except Exception as exc:
            log.error(f"Text processing error: {exc}")
            return "I encountered an error processing that request."
        finally:
            state_manager.set_state(JarvisState.IDLE)

    def speak_response(self, text: str) -> None:
        """Speak a response via TTS in a background daemon thread."""
        def _speak() -> None:
            from voice.tts.synthesizer import tts

            state_manager.set_state(JarvisState.SPEAKING)
            try:
                tts.speak(text)
            finally:
                state_manager.set_state(JarvisState.IDLE)

        threading.Thread(target=_speak, daemon=True, name="TTSSpeak").start()


# ── Global Singleton ──────────────────────────────────────────────────────────
conversation_engine = ConversationEngine(user_id=1)
