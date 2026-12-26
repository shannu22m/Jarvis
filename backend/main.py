"""
JARVIS — FastAPI Local Backend Server (Authenticated & Hardened)
════════════════════════════════════════════════════════════════

Security controls:
  - Bound to localhost (`127.0.0.1`) by default
  - Bearer token authentication required on ALL `/api/v1/*` endpoints
    (only `GET /` and `GET /health` are unauthenticated liveness probes)
  - Constant-time token verification (`secrets`/`hmac.compare_digest`)
  - Restricted localhost-only CORS origins (no wildcards)
  - Request body size limit middleware
  - Pydantic input validation and safe error responses (no stack traces)
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

import psutil
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from config.constants import APP_VERSION
from config.settings import settings
from core.logger import get_logger
from core.state_manager import state_manager
from core.timezone_utils import to_local
from database.models import (
    Activity,
    AppSetting,
    Conversation,
    Finance,
    HealthLog,
    Memory,
    Reminder,
    Task,
)
from database.session import get_db_session
from security.auth import verify_api_token

log = get_logger(__name__)

# ── FastAPI App ───────────────────────────────────────────────────────────────
app = FastAPI(
    title="JARVIS Internal API",
    description="Local-only authenticated API for JARVIS Personal Operating System",
    version=APP_VERSION,
    docs_url="/docs",
    redoc_url="/redoc",
)

# Restrict CORS strictly to configured localhost origins
_cors_origins = [
    o.strip() for o in (settings.allowed_cors_origins or "").split(",") if o.strip()
] or ["http://127.0.0.1:8000", "http://localhost:8000"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)


# ── Request Body Size Guard ───────────────────────────────────────────────────
@app.middleware("http")
async def limit_request_body_size(request: Request, call_next):
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > settings.max_request_body_bytes:
                return JSONResponse(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    content={"detail": "Request payload exceeds allowed size limit."},
                )
        except ValueError:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"detail": "Invalid Content-Length header."},
            )
    return await call_next(request)


# ── Global Safe Exception Handler ─────────────────────────────────────────────
@app.exception_handler(Exception)
async def safe_exception_handler(_request: Request, exc: Exception):
    log.error(f"Unhandled API error: {type(exc).__name__}")
    return JSONResponse(
        status_code=500,
        content={"detail": "An internal server error occurred."},
    )


# ── Bearer Auth Dependency ────────────────────────────────────────────────────
def require_api_auth(authorization: Optional[str] = Header(default=None)) -> None:
    """Require valid `Authorization: Bearer <token>` on all private endpoints."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Bearer authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = authorization[7:].strip()
    if not verify_api_token(token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unauthorized API token.",
            headers={"WWW-Authenticate": "Bearer"},
        )


# ── Pydantic Request/Response Schemas ─────────────────────────────────────────
class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=8000)
    session_id: Optional[str] = Field(default=None, max_length=64)
    user_id: int = Field(default=1, ge=1)


class ChatResponse(BaseModel):
    response: str
    intent: str
    session_id: str


class TaskCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=250)
    description: Optional[str] = Field(default=None, max_length=2000)
    priority: str = Field(default="medium", pattern="^(low|medium|high|urgent)$")
    due_date: Optional[datetime] = None
    category: Optional[str] = Field(default=None, max_length=100)


class ReminderCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=250)
    message: Optional[str] = Field(default=None, max_length=1000)
    remind_at: datetime
    recurrence: str = Field(default="none", pattern="^(none|daily|weekly|monthly)$")


class FinanceCreate(BaseModel):
    transaction_type: str = Field(..., pattern="^(income|expense)$")
    category: str = Field(..., min_length=1, max_length=100)
    amount: float = Field(..., gt=0, le=1_000_000_000)
    currency: str = Field(default="INR", min_length=1, max_length=10)
    description: Optional[str] = Field(default=None, max_length=500)


class HealthLogCreate(BaseModel):
    log_type: str = Field(..., min_length=1, max_length=80)
    metric_name: str = Field(..., min_length=1, max_length=120)
    metric_value: str = Field(..., min_length=1, max_length=200)
    unit: Optional[str] = Field(default=None, max_length=32)
    notes: Optional[str] = Field(default=None, max_length=1000)


class MemoryCreate(BaseModel):
    key: str = Field(..., min_length=1, max_length=200)
    content: str = Field(..., min_length=1, max_length=4000)
    memory_type: str = Field(default="long_term", pattern="^(preference|fact|episodic|long_term|short_term)$")
    importance: float = Field(default=0.5, ge=0.0, le=1.0)


class MemoryUpdate(BaseModel):
    content: str = Field(..., min_length=1, max_length=4000)
    importance: Optional[float] = Field(default=None, ge=0.0, le=1.0)


class SettingUpdate(BaseModel):
    value: str = Field(..., max_length=500)


# Protected settings cannot be weakened over the API
_PROTECTED_SETTING_KEYS = frozenset({
    "mandatory_confirmation",
    "require_action_confirmation",
})


# ── Public Liveness Probes ────────────────────────────────────────────────────
@app.get("/", tags=["System"])
async def root():
    return {"name": "JARVIS API", "version": APP_VERSION, "status": "running"}


@app.get("/health", tags=["System"])
async def health():
    return {"status": "ok"}


# ── Authenticated System Routes ───────────────────────────────────────────────
@app.get("/api/v1/auth/verify", tags=["System"], dependencies=[Depends(require_api_auth)])
async def verify_auth():
    return {"authenticated": True}


@app.get("/api/v1/status", tags=["System"], dependencies=[Depends(require_api_auth)])
async def system_status():
    """Return system health, resource usage, Ollama, and JARVIS state."""
    from ai.llm.client import llm

    cpu = psutil.cpu_percent(interval=0.05)
    mem = psutil.virtual_memory()
    battery = psutil.sensors_battery()
    disk = psutil.disk_usage("/")
    ollama_models = llm.list_models()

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
        "ollama_available": len(ollama_models) > 0,
        "ollama_models": ollama_models,
        "timezone": settings.user_timezone,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


# ── Chat / Conversation Routes ────────────────────────────────────────────────
@app.post("/api/v1/chat", response_model=ChatResponse, tags=["Conversation"], dependencies=[Depends(require_api_auth)])
async def chat(request: ChatRequest):
    from ai.agents.master import MasterAgent

    agent = MasterAgent(user_id=request.user_id)
    if request.session_id:
        agent._session_id = request.session_id
    intent = agent._classify_intent(request.message)
    response = agent.process(request.message)
    return ChatResponse(
        response=response,
        intent=intent,
        session_id=agent.session_id,
    )


@app.get("/api/v1/conversations", tags=["Conversation"], dependencies=[Depends(require_api_auth)])
async def get_conversations(
    session_id: Optional[str] = Query(default=None, max_length=64),
    limit: int = Query(default=50, ge=1, le=200),
):
    with get_db_session() as session:
        q = session.query(Conversation).order_by(Conversation.created_at.desc())
        if session_id:
            q = q.filter(Conversation.session_id == session_id)
        rows = q.limit(limit).all()
        return [r.to_dict() for r in rows]


# ── Task Routes ───────────────────────────────────────────────────────────────
@app.get("/api/v1/tasks", tags=["Tasks"], dependencies=[Depends(require_api_auth)])
async def list_tasks(
    task_status: Optional[str] = Query(default=None, alias="status", max_length=32),
    limit: int = Query(default=50, ge=1, le=200),
):
    with get_db_session() as session:
        q = session.query(Task).order_by(Task.created_at.desc())
        if task_status:
            q = q.filter(Task.status == task_status)
        rows = q.limit(limit).all()
        return [r.to_dict() for r in rows]


@app.post("/api/v1/tasks", tags=["Tasks"], dependencies=[Depends(require_api_auth)])
async def create_task(task: TaskCreate):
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


@app.put("/api/v1/tasks/{task_id}/complete", tags=["Tasks"], dependencies=[Depends(require_api_auth)])
async def complete_task(task_id: int):
    with get_db_session() as session:
        task = session.query(Task).filter_by(id=task_id).first()
        if not task:
            raise HTTPException(status_code=404, detail="Task not found")
        task.status = "completed"
        task.completed_at = datetime.now(timezone.utc)
        return task.to_dict()


@app.delete("/api/v1/tasks/{task_id}", tags=["Tasks"], dependencies=[Depends(require_api_auth)])
async def delete_task(task_id: int):
    with get_db_session() as session:
        task = session.query(Task).filter_by(id=task_id).first()
        if not task:
            raise HTTPException(status_code=404, detail="Task not found")
        task.status = "cancelled"
        return {"message": "Task cancelled"}


# ── Reminder Routes ───────────────────────────────────────────────────────────
@app.get("/api/v1/reminders", tags=["Reminders"], dependencies=[Depends(require_api_auth)])
async def list_reminders():
    with get_db_session() as session:
        rows = (
            session.query(Reminder)
            .filter_by(is_dismissed=False)
            .order_by(Reminder.remind_at.asc())
            .all()
        )
        result = []
        for r in rows:
            item = r.to_dict()
            if r.remind_at:
                item["remind_at_local"] = to_local(r.remind_at).isoformat()
            result.append(item)
        return result


@app.post("/api/v1/reminders", tags=["Reminders"], dependencies=[Depends(require_api_auth)])
async def create_reminder(reminder: ReminderCreate):
    from core.timezone_utils import ensure_utc

    remind_utc = ensure_utc(reminder.remind_at, assume_local=True)
    with get_db_session() as session:
        new_rem = Reminder(
            title=reminder.title,
            message=reminder.message,
            remind_at=remind_utc,
            recurrence=reminder.recurrence,
        )
        session.add(new_rem)
        session.flush()
        return new_rem.to_dict()


@app.delete("/api/v1/reminders/{reminder_id}", tags=["Reminders"], dependencies=[Depends(require_api_auth)])
async def cancel_reminder(reminder_id: int):
    with get_db_session() as session:
        rem = session.query(Reminder).filter_by(id=reminder_id).first()
        if not rem:
            raise HTTPException(status_code=404, detail="Reminder not found")
        rem.is_dismissed = True
        return {"message": "Reminder cancelled"}


# ── Finance Routes ────────────────────────────────────────────────────────────
@app.get("/api/v1/finances", tags=["Finance"], dependencies=[Depends(require_api_auth)])
async def list_finances(
    transaction_type: Optional[str] = Query(default=None, pattern="^(income|expense)$"),
    limit: int = Query(default=100, ge=1, le=500),
):
    with get_db_session() as session:
        q = session.query(Finance).order_by(Finance.transaction_date.desc())
        if transaction_type:
            q = q.filter(Finance.transaction_type == transaction_type)
        rows = q.limit(limit).all()
        return [r.to_dict() for r in rows]


@app.post("/api/v1/finances", tags=["Finance"], dependencies=[Depends(require_api_auth)])
async def create_finance_entry(entry: FinanceCreate):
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


@app.get("/api/v1/finances/summary", tags=["Finance"], dependencies=[Depends(require_api_auth)])
async def finance_summary():
    with get_db_session() as session:
        expenses = session.query(Finance).filter_by(transaction_type="expense").all()
        income = session.query(Finance).filter_by(transaction_type="income").all()
        exp_by_cat: dict[str, float] = {}
        for e in expenses:
            exp_by_cat[e.category] = exp_by_cat.get(e.category, 0.0) + e.amount
        return {
            "total_expenses": sum(e.amount for e in expenses),
            "total_income": sum(i.amount for i in income),
            "net_balance": sum(i.amount for i in income) - sum(e.amount for e in expenses),
            "expenses_by_category": exp_by_cat,
        }


# ── Health Routes ─────────────────────────────────────────────────────────────
@app.get("/api/v1/health-logs", tags=["Health"], dependencies=[Depends(require_api_auth)])
async def list_health_logs(
    log_type: Optional[str] = Query(default=None, max_length=80),
    limit: int = Query(default=50, ge=1, le=200),
):
    with get_db_session() as session:
        q = session.query(HealthLog).order_by(HealthLog.recorded_at.desc())
        if log_type:
            q = q.filter(HealthLog.log_type == log_type)
        rows = q.limit(limit).all()
        return [r.to_dict() for r in rows]


@app.post("/api/v1/health-logs", tags=["Health"], dependencies=[Depends(require_api_auth)])
async def create_health_log(entry: HealthLogCreate):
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
@app.get("/api/v1/memories", tags=["Memory"], dependencies=[Depends(require_api_auth)])
async def list_memories(
    memory_type: Optional[str] = Query(default=None, max_length=40),
    limit: int = Query(default=50, ge=1, le=200),
):
    with get_db_session() as session:
        q = session.query(Memory).filter_by(is_active=True).order_by(Memory.importance_score.desc())
        if memory_type:
            q = q.filter(Memory.memory_type == memory_type)
        rows = q.limit(limit).all()
        return [r.to_dict() for r in rows]


@app.post("/api/v1/memories", tags=["Memory"], dependencies=[Depends(require_api_auth)])
async def create_memory(entry: MemoryCreate):
    from ai.memory.store import memory_store

    doc_id = memory_store.remember(
        key=entry.key,
        content=entry.content,
        memory_type=entry.memory_type,
        importance=entry.importance,
    )
    return {"doc_id": doc_id, "key": entry.key, "status": "stored"}


@app.put("/api/v1/memories/{memory_id}", tags=["Memory"], dependencies=[Depends(require_api_auth)])
async def update_memory(memory_id: int, entry: MemoryUpdate):
    from ai.memory.store import memory_store

    ok = memory_store.update_memory(memory_id, entry.content, importance=entry.importance)
    if not ok:
        raise HTTPException(status_code=404, detail="Memory not found")
    return {"updated": True, "id": memory_id}


@app.delete("/api/v1/memories/{memory_id}", tags=["Memory"], dependencies=[Depends(require_api_auth)])
async def delete_memory(memory_id: int):
    from ai.memory.store import memory_store

    ok = memory_store.delete_memory(memory_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Memory not found")
    return {"deleted": True, "id": memory_id}


@app.post("/api/v1/memories/search", tags=["Memory"], dependencies=[Depends(require_api_auth)])
async def search_memories(
    query: str = Query(..., min_length=1, max_length=500),
    top_k: int = Query(default=5, ge=1, le=25),
):
    from ai.memory.store import memory_store

    results = memory_store.recall(query, top_k=top_k)
    return {"results": results}


@app.get("/api/v1/memories/stats", tags=["Memory"], dependencies=[Depends(require_api_auth)])
async def memory_stats():
    from ai.memory.store import memory_store

    return memory_store.get_stats()


# ── Activity / Audit Routes ───────────────────────────────────────────────────
@app.get("/api/v1/activities", tags=["Monitoring"], dependencies=[Depends(require_api_auth)])
async def list_activities(limit: int = Query(default=100, ge=1, le=500)):
    with get_db_session() as session:
        rows = (
            session.query(Activity)
            .order_by(Activity.created_at.desc())
            .limit(limit)
            .all()
        )
        return [r.to_dict() for r in rows]


# ── Settings Routes ───────────────────────────────────────────────────────────
@app.get("/api/v1/settings", tags=["Settings"], dependencies=[Depends(require_api_auth)])
async def list_settings():
    with get_db_session() as session:
        rows = session.query(AppSetting).all()
        return [r.to_dict() for r in rows]


@app.put("/api/v1/settings/{key}", tags=["Settings"], dependencies=[Depends(require_api_auth)])
async def update_setting(key: str, payload: SettingUpdate):
    if key.lower() in _PROTECTED_SETTING_KEYS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Security confirmation requirements cannot be modified.",
        )
    with get_db_session() as session:
        setting = session.query(AppSetting).filter_by(key=key).first()
        if not setting:
            raise HTTPException(status_code=404, detail=f"Setting '{key}' not found")
        setting.value = payload.value
        setting.updated_at = datetime.now(timezone.utc)
        return setting.to_dict()
