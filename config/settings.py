"""
JARVIS — Central Pydantic Settings

Loaded once at import time from the .env file (falls back to defaults
if .env is missing so the app works out-of-the-box in development).

Usage::

    from config.settings import settings
    print(settings.llm_backend)
    print(settings.wake_word_threshold)
"""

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

    # ── LLM Backend ───────────────────────────────────────────────────────────
    llm_backend: Literal["ollama", "gemini"] = "ollama"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-1.5-flash"

    # ── Speech Recognition ────────────────────────────────────────────────────
    whisper_model: Literal["tiny", "base", "small", "medium", "large"] = "base"
    whisper_device: Literal["cpu", "cuda"] = "cpu"

    # ── Text-to-Speech ────────────────────────────────────────────────────────
    tts_engine: Literal["edge-tts", "piper"] = "edge-tts"
    tts_voice: str = "en-US-JennyNeural"

    # ── Wake Word ─────────────────────────────────────────────────────────────
    wake_word_model: str = "hey_jarvis"
    wake_word_threshold: float = Field(default=0.5, ge=0.0, le=1.0)
    mic_sample_rate: int = 16000
    mic_chunk_size: int = 1280

    # ── Database ──────────────────────────────────────────────────────────────
    db_type: Literal["sqlite", "postgresql"] = "sqlite"
    sqlite_path: str = "data/database/jarvis.db"
    postgres_url: str = ""

    # ── Vector DB ─────────────────────────────────────────────────────────────
    chroma_persist_dir: str = "data/memory"
    embedding_model: str = "all-MiniLM-L6-v2"

    # ── External APIs ─────────────────────────────────────────────────────────
    github_token: str = ""
    openweather_api_key: str = ""
    google_calendar_credentials_path: str = "config/google_credentials.json"

    # ── FastAPI Backend ───────────────────────────────────────────────────────
    backend_host: str = "127.0.0.1"
    backend_port: int = 8000

    # ── Security ──────────────────────────────────────────────────────────────
    secret_key: str = "change_this_to_a_random_secret_in_production_xxxxx"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 1440

    # ── Derived properties ────────────────────────────────────────────────────
    @property
    def is_debug(self) -> bool:
        return self.jarvis_debug

    @property
    def is_production(self) -> bool:
        return self.jarvis_env == "production"

    @property
    def database_url(self) -> str:
        if self.db_type == "sqlite":
            return f"sqlite+aiosqlite:///{self.sqlite_path}"
        return self.postgres_url

    @field_validator("wake_word_threshold")
    @classmethod
    def _validate_threshold(cls, v: float) -> float:
        if not 0.0 <= v <= 1.0:
            raise ValueError("wake_word_threshold must be between 0.0 and 1.0")
        return v


# ── Singleton ─────────────────────────────────────────────────────────────────
settings = JarvisSettings()
