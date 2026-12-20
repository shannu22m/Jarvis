"""
JARVIS — Database Session & Engine Manager
══════════════════════════════════════════

Provides thread-safe synchronous and asynchronous SQLAlchemy sessions for SQLite.
Configures SQLite WAL (Write-Ahead Logging) mode and foreign keys for high
performance and data integrity.
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path
from typing import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from config.constants import DB_DIR
from config.settings import settings
from core.logger import get_logger
from database.models import AppSetting, Base, User

log = get_logger(__name__)

# Ensure sqlite database path (uses settings so tests can isolate DB paths)
_db_file = settings.resolved_sqlite_path
_sqlite_url = f"sqlite:///{_db_file.as_posix()}"

# Sync Engine
engine = create_engine(
    _sqlite_url,
    echo=False,
    connect_args={"check_same_thread": False},
)


# SQLite PRAGMA hook: Enable WAL mode, busy timeout, and Foreign Key constraints
@event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.close()


# Sync Session Factory
SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
)


@contextmanager
def get_db_session() -> Generator[Session, None, None]:
    """Context manager for thread-safe database sessions."""
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception as exc:
        session.rollback()
        log.error(f"Database session rollback due to exception: {exc}")
        raise
    finally:
        session.close()


def get_db() -> Generator[Session, None, None]:
    """FastAPI-compatible dependency generator."""
    with get_db_session() as session:
        yield session


def init_db() -> None:
    """
    Initialize SQLite schema and seed baseline configuration.
    Safe to run repeatedly; uses CREATE TABLE IF NOT EXISTS.
    """
    DB_DIR.mkdir(parents=True, exist_ok=True)
    log.info(f"Initializing database at: {_db_file}")

    # Create all tables
    Base.metadata.create_all(bind=engine)

    # Seed baseline records
    with get_db_session() as session:
        # 1. Default User
        admin = session.query(User).filter_by(username="admin").first()
        if not admin:
            admin = User(
                username="admin",
                full_name=settings.user_name,
                email="user@local.jarvis",
                preferences_json=(
                    f'{{"wake_word": "{settings.wake_word_model}", '
                    f'"tts_engine": "{settings.tts_engine}", '
                    f'"tts_voice": "{settings.tts_voice}", '
                    f'"theme": "iron_man_cyan"}}'
                ),
            )
            session.add(admin)
            log.info(f"Created default system user profile: 'admin' ({settings.user_name})")

        # 2. Baseline App Settings
        default_settings = [
            ("system", "assistant_name", "JARVIS", "string", "Assigned name of the assistant"),
            ("system", "user_name", settings.user_name, "string", "Primary user display name"),
            ("system", "wake_phrase", "Hey Jarvis", "string", "Spoken trigger phrase"),
            ("system", "greeting_message", settings.greeting_message, "string", "Greeting spoken on wake"),
            ("audio", "sample_rate", str(settings.mic_sample_rate), "int", "Audio recording sample rate"),
            ("audio", "vad_enabled", "true", "bool", "Silero voice activity filter enabled"),
            ("ai", "llm_backend", settings.llm_backend, "string", "Current default LLM provider"),
            ("ai", "ollama_model", settings.ollama_model, "string", "Default Ollama model"),
            ("voice", "tts_engine", settings.tts_engine, "string", "Active TTS engine"),
            ("security", "require_action_confirmation", str(settings.require_action_confirmation).lower(), "bool", "Require approval for sensitive actions"),
        ]

        for category, key, value, val_type, desc in default_settings:
            existing = session.query(AppSetting).filter_by(key=key).first()
            if not existing:
                session.add(
                    AppSetting(
                        category=category,
                        key=key,
                        value=value,
                        value_type=val_type,
                        description=desc,
                    )
                )

    log.success("Database initialized successfully with all 9 schemas.")
