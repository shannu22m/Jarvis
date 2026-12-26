"""
JARVIS — Database Session, Migration, Backup & Engine Manager
═════════════════════════════════════════════════════════════

Provides thread-safe SQLAlchemy sessions for SQLite (WAL mode + foreign keys),
supports runtime DB path switching for isolated tests, safe schema checks,
and online SQLite backup/restore utilities.
"""

from __future__ import annotations

import shutil
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from config.constants import DATA_DIR
from config.settings import settings
from core.logger import get_logger
from database.models import AppSetting, Base, User

log = get_logger(__name__)

_db_file: Path = settings.resolved_sqlite_path
engine: Engine
SessionLocal: sessionmaker


def _attach_sqlite_pragmas(eng: Engine) -> None:
    @event.listens_for(eng, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.close()


def _build_engine(db_path: Path) -> Engine:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    eng = create_engine(
        f"sqlite:///{db_path.as_posix()}",
        echo=False,
        connect_args={"check_same_thread": False},
    )
    _attach_sqlite_pragmas(eng)
    return eng


# Initialize default engine
engine = _build_engine(_db_file)
SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
)


def get_db_path() -> Path:
    """Return the active SQLite database file path."""
    return _db_file


def configure_database(db_path: Path | str, initialize: bool = True) -> Path:
    """
    Rebind the global SQLAlchemy engine to a different SQLite file (used by
    pytest fixtures for complete isolation from production data).
    """
    global _db_file, engine, SessionLocal
    try:
        engine.dispose()
    except Exception:
        pass

    _db_file = Path(db_path)
    engine = _build_engine(_db_file)
    SessionLocal = sessionmaker(
        bind=engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )
    if initialize:
        init_db()
    return _db_file


@contextmanager
def get_db_session() -> Generator[Session, None, None]:
    """Context manager for thread-safe database sessions."""
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception as exc:
        session.rollback()
        log.error(f"Database session rollback: {type(exc).__name__}: {exc}")
        raise
    finally:
        session.close()


def get_db() -> Generator[Session, None, None]:
    """FastAPI-compatible dependency generator."""
    with get_db_session() as session:
        yield session


def init_db() -> None:
    """
    Initialize SQLite schema and seed baseline configuration idempotently.
    Safe to run repeatedly (`CREATE TABLE IF NOT EXISTS`).
    """
    _db_file.parent.mkdir(parents=True, exist_ok=True)
    log.info(f"Initializing database at: {_db_file}")

    Base.metadata.create_all(bind=engine)

    with get_db_session() as session:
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
                    f'"timezone": "{settings.user_timezone}", '
                    f'"theme": "iron_man_cyan"}}'
                ),
            )
            session.add(admin)
            log.info(f"Created default system user profile: 'admin' ({settings.user_name})")

        default_settings = [
            ("system", "assistant_name", "JARVIS", "string", "Assigned name of the assistant"),
            ("system", "user_name", settings.user_name, "string", "Primary user display name"),
            ("system", "user_timezone", settings.user_timezone, "string", "Local timezone for reminders and display"),
            ("system", "wake_phrase", "Hey Jarvis", "string", "Spoken trigger phrase"),
            ("system", "greeting_message", settings.greeting_message, "string", "Greeting spoken on wake"),
            ("audio", "sample_rate", str(settings.mic_sample_rate), "int", "Audio recording sample rate"),
            ("audio", "vad_enabled", "true", "bool", "Silero voice activity filter enabled"),
            ("ai", "llm_backend", settings.llm_backend, "string", "Current default LLM provider"),
            ("ai", "ollama_model", settings.ollama_model, "string", "Default Ollama model"),
            ("voice", "tts_engine", settings.tts_engine, "string", "Active TTS engine"),
            ("security", "mandatory_confirmation", "true", "bool", "Sensitive action confirmations are always enforced"),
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


def backup_database(backup_dir: Path | None = None) -> Path:
    """Create a consistent WAL-safe snapshot backup of the active SQLite DB."""
    if not _db_file.exists():
        raise FileNotFoundError(f"Database file does not exist: {_db_file}")

    target_dir = backup_dir or (DATA_DIR / "backups")
    target_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    backup_path = target_dir / f"{_db_file.stem}_{stamp}.db"

    src = sqlite3.connect(str(_db_file))
    dst = sqlite3.connect(str(backup_path))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()

    log.info(f"Database backup created: {backup_path}")
    return backup_path


def restore_database(backup_file: Path, target_path: Path | None = None) -> Path:
    """Validate and restore a SQLite backup file cleanly."""
    src_path = Path(backup_file)
    if not src_path.exists():
        raise FileNotFoundError(f"Backup file not found: {src_path}")

    # Integrity check before replacing target
    conn = sqlite3.connect(str(src_path))
    try:
        check = conn.execute("PRAGMA integrity_check").fetchone()
        if not check or check[0] != "ok":
            raise ValueError(f"Backup integrity check failed: {check}")
    finally:
        conn.close()

    dest = Path(target_path) if target_path else _db_file
    if dest == _db_file:
        try:
            engine.dispose()
        except Exception:
            pass

    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(str(src_path), str(dest))
    if dest == _db_file:
        configure_database(dest, initialize=False)
    log.info(f"Database restored from {src_path} to {dest}")
    return dest
