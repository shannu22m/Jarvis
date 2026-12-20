"""
JARVIS — Database Models (SQLAlchemy 2.0)
════════════════════════════════════════

Implements all 9 core schemas for the JARVIS Personal Operating System:
  1. User          - User identity, preferences, profiles
  2. Conversation  - Multi-turn dialogue history, token usage, agent routing
  3. Memory        - Semantic, episodic, and working memory records
  4. Task          - To-do items, priorities, deadlines, completion state
  5. Reminder      - Time-based & recurring alert triggers
  6. Finance       - Income, expense, budget & ledger records
  7. HealthLog     - Vitals, medication tracking, sleep & symptoms
  8. AppSetting    - Key-value configuration & feature flags
  9. Activity      - System-wide audit log & telemetry events
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    mapped_column,
    relationship,
)


def _utcnow() -> datetime:
    """Return timezone-aware current UTC time."""
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Base declarative class for all JARVIS SQLite ORM models."""
    pass


# ─── 1. User Model ─────────────────────────────────────────────────────────────

class User(Base):
    """Stores profile, credentials, and preferences for system owners."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    email: Mapped[Optional[str]] = mapped_column(String(120), unique=True, index=True, nullable=True)
    full_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    hashed_password: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    preferences_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    # Relationships
    conversations: Mapped[list["Conversation"]] = relationship("Conversation", back_populates="user", cascade="all, delete-orphan")
    memories: Mapped[list["Memory"]] = relationship("Memory", back_populates="user", cascade="all, delete-orphan")
    tasks: Mapped[list["Task"]] = relationship("Task", back_populates="user", cascade="all, delete-orphan")
    reminders: Mapped[list["Reminder"]] = relationship("Reminder", back_populates="user", cascade="all, delete-orphan")
    finances: Mapped[list["Finance"]] = relationship("Finance", back_populates="user", cascade="all, delete-orphan")
    health_logs: Mapped[list["HealthLog"]] = relationship("HealthLog", back_populates="user", cascade="all, delete-orphan")
    activities: Mapped[list["Activity"]] = relationship("Activity", back_populates="user", cascade="all, delete-orphan")

    @property
    def preferences(self) -> dict[str, Any]:
        """Parse serialized JSON preferences."""
        if not self.preferences_json:
            return {}
        try:
            return json.loads(self.preferences_json)
        except Exception:
            return {}

    @preferences.setter
    def preferences(self, val: dict[str, Any]) -> None:
        self.preferences_json = json.dumps(val or {})

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "username": self.username,
            "email": self.email,
            "full_name": self.full_name,
            "is_active": self.is_active,
            "preferences": self.preferences,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


# ─── 2. Conversation Model ─────────────────────────────────────────────────────

class Conversation(Base):
    """Tracks multi-turn interactions, classified intents, and routing."""

    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    session_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)  # "user", "assistant", "system"
    content: Mapped[str] = mapped_column(Text, nullable=False)
    tokens_used: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    intent: Mapped[Optional[str]] = mapped_column(String(64), index=True, nullable=True)
    handled_by_agent: Mapped[Optional[str]] = mapped_column(String(64), index=True, nullable=True)
    extra_metadata_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True, nullable=False)

    user: Mapped[Optional["User"]] = relationship("User", back_populates="conversations")

    @property
    def extra_metadata(self) -> dict[str, Any]:
        if not self.extra_metadata_json:
            return {}
        try:
            return json.loads(self.extra_metadata_json)
        except Exception:
            return {}

    @extra_metadata.setter
    def extra_metadata(self, val: dict[str, Any]) -> None:
        self.extra_metadata_json = json.dumps(val or {})

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "session_id": self.session_id,
            "role": self.role,
            "content": self.content,
            "tokens_used": self.tokens_used,
            "intent": self.intent,
            "handled_by_agent": self.handled_by_agent,
            "extra_metadata": self.extra_metadata,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


# ─── 3. Memory Model ───────────────────────────────────────────────────────────

class Memory(Base):
    """Structured long-term facts, preferences, and links to ChromaDB vectors."""

    __tablename__ = "memories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    memory_type: Mapped[str] = mapped_column(String(32), default="long_term", index=True, nullable=False)  # short_term, long_term, preference, fact
    key: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    importance_score: Mapped[float] = mapped_column(Float, default=0.5, nullable=False)
    recall_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_recalled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    chroma_doc_id: Mapped[Optional[str]] = mapped_column(String(64), index=True, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    user: Mapped[Optional["User"]] = relationship("User", back_populates="memories")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "memory_type": self.memory_type,
            "key": self.key,
            "content": self.content,
            "importance_score": self.importance_score,
            "recall_count": self.recall_count,
            "last_recalled_at": self.last_recalled_at.isoformat() if self.last_recalled_at else None,
            "chroma_doc_id": self.chroma_doc_id,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


# ─── 4. Task Model ─────────────────────────────────────────────────────────────

class Task(Base):
    """Action items, to-dos, priorities, and workflow statuses."""

    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True, nullable=False)  # pending, in_progress, completed, cancelled
    priority: Mapped[str] = mapped_column(String(16), default="medium", index=True, nullable=False)  # low, medium, high, urgent
    category: Mapped[Optional[str]] = mapped_column(String(64), index=True, nullable=True)
    due_date: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    user: Mapped[Optional["User"]] = relationship("User", back_populates="tasks")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "title": self.title,
            "description": self.description,
            "status": self.status,
            "priority": self.priority,
            "category": self.category,
            "due_date": self.due_date.isoformat() if self.due_date else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


# ─── 5. Reminder Model ─────────────────────────────────────────────────────────

class Reminder(Base):
    """Scheduled alerts and recurring notifications."""

    __tablename__ = "reminders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    remind_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)
    recurrence: Mapped[Optional[str]] = mapped_column(String(32), default="none", nullable=True)  # none, daily, weekly, monthly
    is_triggered: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    is_dismissed: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    user: Mapped[Optional["User"]] = relationship("User", back_populates="reminders")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "title": self.title,
            "message": self.message,
            "remind_at": self.remind_at.isoformat() if self.remind_at else None,
            "recurrence": self.recurrence,
            "is_triggered": self.is_triggered,
            "is_dismissed": self.is_dismissed,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


# ─── 6. Finance Model ──────────────────────────────────────────────────────────

class Finance(Base):
    """Personal ledger for expenses, incomes, budgets, and transactions."""

    __tablename__ = "finances"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    transaction_type: Mapped[str] = mapped_column(String(16), index=True, nullable=False)  # income, expense, transfer, investment
    category: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    currency: Mapped[str] = mapped_column(String(8), default="USD", nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    transaction_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, default=_utcnow, nullable=False)
    payment_method: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    tags: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    user: Mapped[Optional["User"]] = relationship("User", back_populates="finances")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "transaction_type": self.transaction_type,
            "category": self.category,
            "amount": self.amount,
            "currency": self.currency,
            "description": self.description,
            "transaction_date": self.transaction_date.isoformat() if self.transaction_date else None,
            "payment_method": self.payment_method,
            "tags": self.tags,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


# ─── 7. HealthLog Model ────────────────────────────────────────────────────────

class HealthLog(Base):
    """Tracks vital statistics, medicines, symptoms, sleep, and workouts."""

    __tablename__ = "health_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    log_type: Mapped[str] = mapped_column(String(32), index=True, nullable=False)  # medicine, vitals, symptom, workout, sleep, water
    metric_name: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    metric_value: Mapped[str] = mapped_column(String(64), nullable=False)
    unit: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    user: Mapped[Optional["User"]] = relationship("User", back_populates="health_logs")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "log_type": self.log_type,
            "metric_name": self.metric_name,
            "metric_value": self.metric_value,
            "unit": self.unit,
            "notes": self.notes,
            "recorded_at": self.recorded_at.isoformat() if self.recorded_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


# ─── 8. AppSetting Model ───────────────────────────────────────────────────────

class AppSetting(Base):
    """Dynamic key-value application settings persisted in SQLite."""

    __tablename__ = "settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    category: Mapped[str] = mapped_column(String(64), default="general", index=True, nullable=False)
    key: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    value_type: Mapped[str] = mapped_column(String(16), default="string", nullable=False)  # string, int, float, bool, json
    is_encrypted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    def get_typed_value(self) -> Any:
        """Parse raw stored string into typed Python object."""
        if self.value_type == "int":
            return int(self.value)
        elif self.value_type == "float":
            return float(self.value)
        elif self.value_type == "bool":
            return self.value.lower() in ("true", "1", "yes")
        elif self.value_type == "json":
            try:
                return json.loads(self.value)
            except Exception:
                return self.value
        return self.value

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "category": self.category,
            "key": self.key,
            "value": self.get_typed_value(),
            "raw_value": self.value,
            "value_type": self.value_type,
            "is_encrypted": self.is_encrypted,
            "description": self.description,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


# ─── 9. Activity Model ─────────────────────────────────────────────────────────

class Activity(Base):
    """System-wide telemetry, wake triggers, and agent actions audit log."""

    __tablename__ = "activities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    activity_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="success", index=True, nullable=False)  # success, failed, warning
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    details_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True, default="{}")
    duration_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True, nullable=False)

    user: Mapped[Optional["User"]] = relationship("User", back_populates="activities")

    @property
    def details(self) -> dict[str, Any]:
        if not self.details_json:
            return {}
        try:
            return json.loads(self.details_json)
        except Exception:
            return {}

    @details.setter
    def details(self, val: dict[str, Any]) -> None:
        self.details_json = json.dumps(val or {})

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "activity_type": self.activity_type,
            "status": self.status,
            "summary": self.summary,
            "details": self.details,
            "duration_ms": self.duration_ms,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
