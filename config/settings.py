"""
JARVIS — Central Pydantic Settings

Loaded once at import time from the .env file (falls back to safe local
defaults if .env is missing so the app runs out-of-the-box).

Hardware profile detected for this workstation:
  Intel Core i7-1360P (16 threads), 15.7 GB RAM, Intel Iris Xe (CPU inference)
  Recommended local models: llama3.2:3b (fast) or qwen3:4b (balanced)
"""

from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class JarvisSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",          # Ignore unknown keys in .env
    )

    # ── Application ───────────────────────────────────────────────────────────
    jarvis_env: Literal["development", "production", "testing"] = "development"
    jarvis_debug: bool = True
    user_name: str = "Shanmukha"
    greeting_message: str = "Hey Shanmukha."
    user_timezone: str = "Asia/Kolkata"

    # ── Local LLM Backend (Ollama — 100% Free & Offline) ──────────────────────
    llm_backend: Literal["ollama"] = "ollama"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2:3b"
    ollama_fast_model: str = "llama3.2:3b"
    ollama_reasoning_model: str = "qwen3:4b"
    ollama_timeout: int = 120
    ollama_keep_alive: str = "5m"

    # ── Speech Recognition (Faster-Whisper — Offline) ─────────────────────────
    whisper_model: Literal["tiny", "base", "small", "medium", "large"] = "base"
    whisper_device: Literal["cpu", "cuda"] = "cpu"
    whisper_compute_type: Literal["int8", "float16", "float32"] = "int8"
    stt_silence_threshold: float = Field(default=0.015, ge=0.001, le=0.5)
    stt_silence_timeout: float = Field(default=1.8, ge=0.3, le=10.0)
    stt_max_record_seconds: float = Field(default=30.0, ge=3.0, le=120.0)
    conversation_mode: bool = True
    conversation_followup_timeout: float = Field(default=6.0, ge=1.0, le=30.0)

    # ── Text-to-Speech (Piper local primary, pyttsx3 offline fallback) ────────
    tts_engine: Literal["piper", "pyttsx3", "edge-tts"] = "piper"
    tts_voice: str = "en_US-lessac-medium"
    edge_tts_voice: str = "en-US-JennyNeural"
    piper_model_path: str = "models/piper/en_US-lessac-medium.onnx"
    piper_executable: str = ""  # Empty = auto-detect on PATH / .venv
    tts_rate: int = Field(default=175, ge=80, le=320)

    # ── Wake Word & Audio Devices ─────────────────────────────────────────────
    wake_word_model: str = "hey_jarvis"
    wake_word_threshold: float = Field(default=0.5, ge=0.0, le=1.0)
    mic_sample_rate: int = 16000
    mic_chunk_size: int = 1280
    audio_input_device: int | None = None
    audio_output_device: int | None = None

    # ── Database (SQLite local) ───────────────────────────────────────────────
    db_type: Literal["sqlite"] = "sqlite"
    sqlite_path: str = "data/database/jarvis.db"

    # ── Vector DB (ChromaDB local) ────────────────────────────────────────────
    chroma_persist_dir: str = "data/memory"
    embedding_model: str = "all-MiniLM-L6-v2"
    memory_retention_days: int = Field(default=180, ge=7, le=3650)

    # ── Optional Free Official Integrations (OAuth / Personal Tokens via .env)
    github_token: str = ""
    openweather_api_key: str = ""
    google_calendar_credentials_path: str = "config/google_credentials.json"
    gmail_credentials_path: str = "config/gmail_credentials.json"
    gmail_readonly_only: bool = True
    calendar_readonly_only: bool = True
    default_city: str = "Hyderabad"

    # ── FastAPI Backend (localhost only) ──────────────────────────────────────
    backend_host: str = "127.0.0.1"
    backend_port: int = 8000
    backend_api_token: str = ""
    max_request_body_bytes: int = 2_000_000
    allowed_cors_origins: str = "http://127.0.0.1:8000,http://localhost:8000"

    # ── Security & Permissions ────────────────────────────────────────────────
    # Set a strong random key in .env; a DPAPI-protected local key is auto-generated otherwise.
    # NOTE: Sensitive action confirmations are mandatory and cannot be globally bypassed.
    secret_key: str = ""
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 1440
    require_action_confirmation: bool = True

    # ── Derived properties ────────────────────────────────────────────────────
    @property
    def is_debug(self) -> bool:
        return self.jarvis_debug

    @property
    def is_production(self) -> bool:
        return self.jarvis_env == "production"

    @property
    def resolved_sqlite_path(self) -> Path:
        from config.constants import BASE_DIR
        p = Path(self.sqlite_path)
        return p if p.is_absolute() else (BASE_DIR / p)

    @property
    def database_url(self) -> str:
        return f"sqlite:///{self.resolved_sqlite_path.as_posix()}"

    @field_validator("wake_word_threshold")
    @classmethod
    def _validate_threshold(cls, v: float) -> float:
        if not 0.0 <= v <= 1.0:
            raise ValueError("wake_word_threshold must be between 0.0 and 1.0")
        return v


# ── Singleton ─────────────────────────────────────────────────────────────────
settings = JarvisSettings()
