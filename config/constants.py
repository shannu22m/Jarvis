"""
JARVIS — App-Wide Constants

Immutable values: identity, paths, event names, audio params.
Nothing here is loaded from .env — use config/settings.py for that.

Usage::

    from config.constants import APP_NAME, EVT_WAKE_WORD_DETECTED
"""

from pathlib import Path

# ─── Application Identity ─────────────────────────────────────────────────────
APP_NAME: str = "JARVIS"
APP_FULL_NAME: str = "Just A Rather Very Intelligent System"
APP_VERSION: str = "0.2.0"
APP_AUTHOR: str = "Shanmukha"
USER_DISPLAY_NAME: str = "Shanmukha"

# ─── Directory Layout ─────────────────────────────────────────────────────────
BASE_DIR: Path = Path(__file__).resolve().parent.parent  # Project root

# Runtime data (created on startup)
DATA_DIR: Path = BASE_DIR / "data"
LOGS_DIR: Path = DATA_DIR / "logs"
DB_DIR: Path = DATA_DIR / "database"
CHROMA_DIR: Path = DATA_DIR / "memory"
UPLOADS_DIR: Path = DATA_DIR / "uploads"
CACHE_DIR: Path = DATA_DIR / "cache"
TEMP_DIR: Path = DATA_DIR / "temp"
CONVERSATIONS_DIR: Path = DATA_DIR / "conversations"

# Static assets
ASSETS_DIR: Path = BASE_DIR / "assets"
ICONS_DIR: Path = ASSETS_DIR / "icons"
SOUNDS_DIR: Path = ASSETS_DIR / "sounds"
FONTS_DIR: Path = ASSETS_DIR / "fonts"

# AI model weights
MODELS_DIR: Path = BASE_DIR / "models"
WAKEWORD_MODELS_DIR: Path = MODELS_DIR / "wakeword"
WHISPER_MODELS_DIR: Path = MODELS_DIR / "whisper"
EMBEDDINGS_MODELS_DIR: Path = MODELS_DIR / "embeddings"
PIPER_MODELS_DIR: Path = MODELS_DIR / "piper"

# ─── Event Names (typed strings) ─────────────────────────────────────────────
# Wake Word
EVT_WAKE_WORD_DETECTED: str = "wake_word.detected"
EVT_WAKE_WORD_LISTENING: str = "wake_word.listening"   # Detector became active
EVT_WAKE_WORD_PAUSED: str = "wake_word.paused"
EVT_WAKE_WORD_RESUMED: str = "wake_word.resumed"

# STT
EVT_STT_STARTED: str = "stt.started"
EVT_STT_RESULT: str = "stt.result"
EVT_STT_FAILED: str = "stt.failed"

# TTS
EVT_TTS_START: str = "tts.start"
EVT_TTS_DONE: str = "tts.done"
EVT_VOICE_INTERRUPT: str = "voice.interrupt"

# Conversation
EVT_CONVERSATION_QUERY: str = "conversation.query"
EVT_CONVERSATION_RESPONSE: str = "conversation.response"

# Agents & Permissions
EVT_AGENT_STARTED: str = "agent.started"
EVT_AGENT_COMPLETED: str = "agent.completed"
EVT_CONFIRMATION_REQUIRED: str = "security.confirmation_required"
EVT_TASK_REMINDER: str = "task.reminder_due"

# System
EVT_STATE_CHANGED: str = "system.state_changed"
EVT_JARVIS_READY: str = "system.ready"
EVT_JARVIS_SHUTDOWN: str = "system.shutdown"
EVT_MODULE_ERROR: str = "system.module_error"

# ─── Audio Defaults ───────────────────────────────────────────────────────────
AUDIO_SAMPLE_RATE: int = 16000       # Hz — required by Whisper & OpenWakeWord
AUDIO_CHANNELS: int = 1              # Mono
AUDIO_DTYPE: str = "int16"
AUDIO_CHUNK_SIZE: int = 1280         # 80 ms at 16 kHz

# ─── Wake Word Defaults ───────────────────────────────────────────────────────
DEFAULT_WAKE_WORD: str = "hey_jarvis"
DEFAULT_WAKE_WORD_THRESHOLD: float = 0.5
WAKE_WORD_COOLDOWN_SECONDS: float = 2.0   # Silence after detection

# ─── VAD Defaults ─────────────────────────────────────────────────────────────
VAD_SPEECH_THRESHOLD: float = 0.5        # Silero VAD speech confidence gate
VAD_ENABLED: bool = True                  # Set False to bypass VAD entirely

# ─── TTS Defaults ────────────────────────────────────────────────────────────
DEFAULT_TTS_VOICE: str = "en_US-lessac-medium"
DEFAULT_EDGE_TTS_VOICE: str = "en-US-JennyNeural"
GREETING_MESSAGE: str = "Hey Shanmukha."

# ─── Windows Registry (auto-start) ───────────────────────────────────────────
REGISTRY_RUN_KEY: str = r"Software\Microsoft\Windows\CurrentVersion\Run"
REGISTRY_APP_KEY: str = APP_NAME
