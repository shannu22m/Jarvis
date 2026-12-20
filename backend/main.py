"""
JARVIS — FastAPI Backend Server
════════════════════════════════

Internal REST API server providing:
  - Conversation API (text-mode)
  - Memory management APIs
  - Task & reminder APIs
  - Health & finance APIs
  - Dashboard data APIs
  - System status & monitoring

Runs on http://127.0.0.1:8000 internally.
Used by the dashboard UI and external integrations.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

import psutil
from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from config.settings import settings
from core.logger import get_logger
from core.state_manager import state_manager
from database.models import Activity, AppSetting, Conversation, Finance, HealthLog, Memory, Reminder, Task, User
from database.session import get_db_session

log = get_logger(__name__)

# ── FastAPI App ───────────────────────────────────────────────────────────────
app = FastAPI(
    title="JARVIS Internal API",
    description="AI-Powered Personal Operating System Backend API",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Pydantic Schemas ──────────────────────────────────────────────────────────

class ChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = None
    user_id: int = 1


class ChatResponse(BaseModel):
    response: str
    intent: str
    session_id: str


class TaskCreate(BaseModel):
    title: str
    description: Optional[str] = None
    priority: str = "medium"
    due_date: Optional[datetime] = None
    category: Optional[str] = None


class ReminderCreate(BaseModel):
    title: str
    message: Optional[str] = None
    remind_at: datetime
    recurrence: str = "none"


class FinanceCreate(BaseModel):
    transaction_type: str
    category: str
    amount: float
    currency: str = "INR"
    description: Optional[str] = None


class HealthLogCreate(BaseModel):
    log_type: str
    metric_name: str
    metric_value: str
    unit: Optional[str] = None
    notes: Optional[str] = None


class MemoryCreate(BaseModel):
    key: str
    content: str
    memory_type: str = "long_term"
    importance: float = 0.5


# ── System Routes ─────────────────────────────────────────────────────────────

@app.get("/", tags=["System"])
async def root():
    return {"name": "JARVIS API", "version": "1.0.0", "status": "running"}


@app.get("/api/v1/status", tags=["System"])
async def system_status():
    """Return system health, resource usage, and JARVIS state."""
    cpu = psutil.cpu_percent(interval=0.1)
    mem = psutil.virtual_memory()
    battery = psutil.sensors_battery()
    disk = psutil.disk_usage("/")

    return {
        "jarvis_state": state_manager.label,
        "cpu_percent": cpu,
        "ram_percent": mem.percent,
        "ram_used_gb": round(mem.used / 1e9, 2),
        "ram_total_gb": round(mem.total / 1e9, 2),
        "disk_percent": disk.percent,
        "battery_percent": battery.percent if battery else None,
        "battery_plugged": battery.power_plugged if battery else None,
        "llm_backend": settings.llm_backend,
        "llm_model": settings.ollama_model,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


# ── Chat / Conversation Routes ─────────────────────────────────────────────────

@app.post("/api/v1/chat", response_model=ChatResponse, tags=["Conversation"])
async def chat(request: ChatRequest):
    """Send a message to the JARVIS Master Agent and get a response."""
    try:
        from ai.agents.master import MasterAgent
        agent = MasterAgent(user_id=request.user_id)
        if request.session_id:
            agent._session_id = request.session_id

        response = agent.process(request.message)
        return ChatResponse(
            response=response,
            intent="GENERAL",
            session_id=agent.session_id,
        )
    except Exception as exc:
        log.error(f"Chat API error: {exc}")
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/v1/conversations", tags=["Conversation"])
async def get_conversations(session_id: Optional[str] = None, limit: int = 50):
    """Retrieve conversation history."""
    with get_db_session() as session:
        q = session.query(Conversation).order_by(Conversation.created_at.desc())
        if session_id:
            q = q.filter(Conversation.session_id == session_id)
        rows = q.limit(limit).all()
        return [r.to_dict() for r in rows]


# ── Task Routes ───────────────────────────────────────────────────────────────

@app.get("/api/v1/tasks", tags=["Tasks"])
async def list_tasks(status: Optional[str] = None, limit: int = 50):
    """List all tasks, optionally filtered by status."""
    with get_db_session() as session:
        q = session.query(Task).order_by(Task.created_at.desc())
        if status:
            q = q.filter(Task.status == status)
        rows = q.limit(limit).all()
        return [r.to_dict() for r in rows]


@app.post("/api/v1/tasks", tags=["Tasks"])
async def create_task(task: TaskCreate):
    """Create a new task."""
    with get_db_session() as session:
        new_task = Task(
            title=task.title,
            description=task.description,
            priority=task.priority,
            due_date=task.due_date,
            category=task.category,
            status="pending",
        )
        session.add(new_task)
        session.flush()
        return new_task.to_dict()


@app.put("/api/v1/tasks/{task_id}/complete", tags=["Tasks"])
async def complete_task(task_id: int):
    """Mark a task as completed."""
    with get_db_session() as session:
        task = session.query(Task).filter_by(id=task_id).first()
        if not task:
            raise HTTPException(status_code=404, detail="Task not found")
        task.status = "completed"
        task.completed_at = datetime.now(timezone.utc)
        return task.to_dict()


@app.delete("/api/v1/tasks/{task_id}", tags=["Tasks"])
async def delete_task(task_id: int):
    """Delete a task."""
    with get_db_session() as session:
        task = session.query(Task).filter_by(id=task_id).first()
        if not task:
            raise HTTPException(status_code=404, detail="Task not found")
        task.status = "cancelled"
        return {"message": "Task cancelled"}


# ── Reminder Routes ───────────────────────────────────────────────────────────

@app.get("/api/v1/reminders", tags=["Reminders"])
async def list_reminders():
    """List all pending reminders."""
    with get_db_session() as session:
        rows = (
            session.query(Reminder)
            .filter_by(is_dismissed=False)
            .order_by(Reminder.remind_at.asc())
            .all()
        )
        return [r.to_dict() for r in rows]


@app.post("/api/v1/reminders", tags=["Reminders"])
async def create_reminder(reminder: ReminderCreate):
    """Create a new reminder."""
    with get_db_session() as session:
        new_rem = Reminder(
            title=reminder.title,
            message=reminder.message,
            remind_at=reminder.remind_at,
            recurrence=reminder.recurrence,
        )
        session.add(new_rem)
        session.flush()
        return new_rem.to_dict()


# ── Finance Routes ────────────────────────────────────────────────────────────

@app.get("/api/v1/finances", tags=["Finance"])
async def list_finances(transaction_type: Optional[str] = None, limit: int = 100):
    """List financial transactions."""
    with get_db_session() as session:
        q = session.query(Finance).order_by(Finance.transaction_date.desc())
        if transaction_type:
            q = q.filter(Finance.transaction_type == transaction_type)
        rows = q.limit(limit).all()
        return [r.to_dict() for r in rows]


@app.post("/api/v1/finances", tags=["Finance"])
async def create_finance_entry(entry: FinanceCreate):
    """Log a new financial transaction."""
    with get_db_session() as session:
        fin = Finance(
            transaction_type=entry.transaction_type,
            category=entry.category,
            amount=entry.amount,
            currency=entry.currency,
            description=entry.description,
            transaction_date=datetime.now(timezone.utc),
        )
        session.add(fin)
        session.flush()
        return fin.to_dict()


@app.get("/api/v1/finances/summary", tags=["Finance"])
async def finance_summary():
    """Get spending summary by category."""
    with get_db_session() as session:
        expenses = session.query(Finance).filter_by(transaction_type="expense").all()
        income = session.query(Finance).filter_by(transaction_type="income").all()

        exp_by_cat: dict[str, float] = {}
        for e in expenses:
            exp_by_cat[e.category] = exp_by_cat.get(e.category, 0) + e.amount

        return {
            "total_expenses": sum(e.amount for e in expenses),
            "total_income": sum(i.amount for i in income),
            "net_balance": sum(i.amount for i in income) - sum(e.amount for e in expenses),
            "expenses_by_category": exp_by_cat,
        }


# ── Health Routes ─────────────────────────────────────────────────────────────

@app.get("/api/v1/health-logs", tags=["Health"])
async def list_health_logs(log_type: Optional[str] = None, limit: int = 50):
    """List health log entries."""
    with get_db_session() as session:
        q = session.query(HealthLog).order_by(HealthLog.recorded_at.desc())
        if log_type:
            q = q.filter(HealthLog.log_type == log_type)
        rows = q.limit(limit).all()
        return [r.to_dict() for r in rows]


@app.post("/api/v1/health-logs", tags=["Health"])
async def create_health_log(entry: HealthLogCreate):
    """Log a new health entry."""
    with get_db_session() as session:
        log_entry = HealthLog(
            log_type=entry.log_type,
            metric_name=entry.metric_name,
            metric_value=entry.metric_value,
            unit=entry.unit,
            notes=entry.notes,
            recorded_at=datetime.now(timezone.utc),
        )
        session.add(log_entry)
        session.flush()
        return log_entry.to_dict()


# ── Memory Routes ─────────────────────────────────────────────────────────────

@app.get("/api/v1/memories", tags=["Memory"])
async def list_memories(memory_type: Optional[str] = None, limit: int = 50):
    """List stored memories."""
    with get_db_session() as session:
        q = session.query(Memory).filter_by(is_active=True).order_by(Memory.importance_score.desc())
        if memory_type:
            q = q.filter(Memory.memory_type == memory_type)
        rows = q.limit(limit).all()
        return [r.to_dict() for r in rows]


@app.post("/api/v1/memories", tags=["Memory"])
async def create_memory(entry: MemoryCreate):
    """Store a new memory."""
    from ai.memory.store import memory_store
    doc_id = memory_store.remember(
        key=entry.key,
        content=entry.content,
        memory_type=entry.memory_type,
        importance=entry.importance,
    )
    return {"doc_id": doc_id, "key": entry.key, "status": "stored"}


@app.post("/api/v1/memories/search", tags=["Memory"])
async def search_memories(query: str, top_k: int = 5):
    """Semantic memory search."""
    from ai.memory.store import memory_store
    results = memory_store.recall(query, top_k=top_k)
    return {"results": results}


@app.get("/api/v1/memories/stats", tags=["Memory"])
async def memory_stats():
    """Memory system statistics."""
    from ai.memory.store import memory_store
    return memory_store.get_stats()


# ── Activity / Audit Routes ───────────────────────────────────────────────────

@app.get("/api/v1/activities", tags=["Monitoring"])
async def list_activities(limit: int = 100):
    """List recent system activities."""
    with get_db_session() as session:
        rows = (
            session.query(Activity)
            .order_by(Activity.created_at.desc())
            .limit(limit)
            .all()
        )
        return [r.to_dict() for r in rows]


# ── Settings Routes ───────────────────────────────────────────────────────────

@app.get("/api/v1/settings", tags=["Settings"])
async def list_settings():
    """List all application settings."""
    with get_db_session() as session:
        rows = session.query(AppSetting).all()
        return [r.to_dict() for r in rows]


@app.put("/api/v1/settings/{key}", tags=["Settings"])
async def update_setting(key: str, value: str):
    """Update a setting value."""
    with get_db_session() as session:
        setting = session.query(AppSetting).filter_by(key=key).first()
        if not setting:
            raise HTTPException(status_code=404, detail=f"Setting '{key}' not found")
        setting.value = value
        setting.updated_at = datetime.now(timezone.utc)
        return setting.to_dict()
