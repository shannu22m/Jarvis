"""
JARVIS — Task Agent
══════════════════

Handles creation, retrieval, and management of tasks and reminders
via natural language commands.

Capabilities:
  - Create tasks with priority and due dates
  - Create reminders with time parsing
  - List pending tasks and upcoming reminders
  - Mark tasks complete
  - Generate daily agenda
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Optional

from ai.llm.client import llm
from core.logger import get_logger
from database.models import Reminder, Task
from database.session import get_db_session

log = get_logger(__name__)

_TASK_SYSTEM = """You are the JARVIS Task Agent. Your job is to manage tasks, reminders, and schedules.
When the user wants to create a task or reminder, extract the key information and confirm it clearly.
Always be helpful and proactive about scheduling and priorities."""


class TaskAgent:
    """Manages task and reminder CRUD with NLP parsing."""

    def __init__(self, user_id: int = 1) -> None:
        self.user_id = user_id

    def process(
        self,
        user_input: str,
        history: Optional[list[dict]] = None,
        memory_context: str = "",
    ) -> str:
        """Process a task/reminder related request."""
        text_lower = user_input.lower()

        # Detect intent
        if any(w in text_lower for w in ["remind", "reminder", "alert", "notify"]):
            return self._handle_reminder(user_input)
        elif any(w in text_lower for w in ["list task", "show task", "my tasks", "pending", "what do i"]):
            return self._list_tasks()
        elif any(w in text_lower for w in ["complete", "done", "finished", "mark", "check off"]):
            return self._complete_task_via_llm(user_input)
        elif any(w in text_lower for w in ["agenda", "schedule", "today", "upcoming"]):
            return self._daily_agenda()
        elif any(w in text_lower for w in ["add task", "create task", "new task", "todo", "to-do", "to do"]):
            return self._handle_task_creation(user_input)
        else:
            # General task conversation
            return llm.chat(
                prompt=user_input,
                system=_TASK_SYSTEM,
                history=history,
            )

    def _handle_reminder(self, text: str) -> str:
        """Parse and create a reminder from natural language."""
        # Try to extract time info
        remind_at = self._parse_time(text)

        # Extract title (simple heuristic: strip common words)
        title = re.sub(
            r"\b(remind|me|to|at|on|in|reminder|set|a|an|please)\b",
            "",
            text,
            flags=re.IGNORECASE,
        ).strip()
        title = re.sub(r"\s+", " ", title).strip()
        if not title:
            title = "Reminder"

        # Trim trailing time-like fragments
        title = re.sub(r"\d{1,2}(:\d{2})?\s*(am|pm|am|noon|tonight|tomorrow)?$", "", title, flags=re.IGNORECASE).strip()

        if not remind_at:
            return f"I'd be happy to set a reminder for: \"{title}\". When should I remind you?"

        try:
            with get_db_session() as session:
                reminder = Reminder(
                    user_id=self.user_id,
                    title=title or "Reminder",
                    message=text,
                    remind_at=remind_at,
                    recurrence="none",
                )
                session.add(reminder)

            time_str = remind_at.strftime("%I:%M %p on %B %d")
            log.info(f"Reminder created: '{title}' at {remind_at}")
            return f"Done! I've set a reminder: \"{title}\" for {time_str}."
        except Exception as exc:
            log.error(f"Reminder creation failed: {exc}")
            return "I encountered an error creating that reminder. Please try again."

    def _handle_task_creation(self, text: str) -> str:
        """Create a task from natural language."""
        # Use LLM to extract task title
        extracted = llm.chat(
            prompt=f"Extract just the task title from this request (reply with ONLY the task title, nothing else): '{text}'",
            system="You extract task titles from natural language. Reply with only the task title text.",
        )
        title = extracted.strip().strip('"').strip("'")
        if not title or len(title) > 200:
            title = text[:200]

        priority = "medium"
        if any(w in text.lower() for w in ["urgent", "asap", "immediately", "critical"]):
            priority = "urgent"
        elif any(w in text.lower() for w in ["important", "high priority"]):
            priority = "high"
        elif any(w in text.lower() for w in ["low priority", "whenever", "sometime"]):
            priority = "low"

        try:
            with get_db_session() as session:
                task = Task(
                    user_id=self.user_id,
                    title=title,
                    description=text,
                    status="pending",
                    priority=priority,
                )
                session.add(task)
            log.info(f"Task created: '{title}' [{priority}]")
            return f"Task added: \"{title}\" with {priority} priority."
        except Exception as exc:
            log.error(f"Task creation failed: {exc}")
            return "I couldn't create that task. Please try again."

    def _list_tasks(self) -> str:
        """List all pending tasks."""
        try:
            with get_db_session() as session:
                tasks = (
                    session.query(Task)
                    .filter_by(user_id=self.user_id, status="pending")
                    .order_by(Task.created_at.desc())
                    .limit(10)
                    .all()
                )
                if not tasks:
                    return "You have no pending tasks. Your plate is clear!"

                lines = [f"Here are your {len(tasks)} pending tasks:"]
                for i, t in enumerate(tasks, 1):
                    due = f" (due {t.due_date.strftime('%b %d')})" if t.due_date else ""
                    lines.append(f"{i}. [{t.priority.upper()}] {t.title}{due}")
                return "\n".join(lines)
        except Exception as exc:
            log.error(f"Task list failed: {exc}")
            return "I couldn't retrieve your tasks. Please try again."

    def _daily_agenda(self) -> str:
        """Generate today's agenda from tasks and reminders."""
        now = datetime.now(timezone.utc)
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        today_end = today_start + timedelta(days=1)

        lines = ["Here's your agenda:"]
        try:
            with get_db_session() as session:
                # Today's reminders
                reminders = (
                    session.query(Reminder)
                    .filter(
                        Reminder.user_id == self.user_id,
                        Reminder.remind_at >= today_start,
                        Reminder.remind_at < today_end,
                        Reminder.is_dismissed == False,
                    )
                    .order_by(Reminder.remind_at.asc())
                    .all()
                )
                if reminders:
                    lines.append("\nREMINDERS:")
                    for r in reminders:
                        time_str = r.remind_at.strftime("%I:%M %p")
                        lines.append(f"  🔔 {time_str} — {r.title}")

                # Overdue / due today tasks
                tasks = (
                    session.query(Task)
                    .filter(
                        Task.user_id == self.user_id,
                        Task.status == "pending",
                        Task.due_date <= today_end,
                    )
                    .order_by(Task.due_date.asc())
                    .limit(5)
                    .all()
                )
                if tasks:
                    lines.append("\nDUE TASKS:")
                    for t in tasks:
                        due_label = "overdue" if t.due_date and t.due_date < now else "today"
                        lines.append(f"  ✅ {t.title} [{due_label}]")

            if len(lines) == 1:
                return "Your agenda is clear today! Enjoy the free time."
            return "\n".join(lines)
        except Exception as exc:
            log.error(f"Agenda failed: {exc}")
            return "I couldn't load your agenda right now."

    def _complete_task_via_llm(self, text: str) -> str:
        """Mark a task complete by title matching."""
        # Extract task reference
        extracted = llm.chat(
            prompt=f"What task is the user trying to mark as complete from: '{text}'? Reply with just the task name or keywords.",
            system="Extract task reference from user input. Reply with only the task name.",
        )
        query = extracted.strip()

        try:
            with get_db_session() as session:
                task = (
                    session.query(Task)
                    .filter(
                        Task.user_id == self.user_id,
                        Task.status == "pending",
                        Task.title.contains(query),
                    )
                    .first()
                )
                if task:
                    task.status = "completed"
                    task.completed_at = datetime.now(timezone.utc)
                    log.info(f"Task completed: '{task.title}'")
                    return f"Great job! I've marked \"{task.title}\" as complete. ✅"
                return f"I couldn't find a pending task matching \"{query}\". Please check your task list."
        except Exception as exc:
            log.error(f"Task completion failed: {exc}")
            return "I couldn't update that task. Please try again."

    @staticmethod
    def _parse_time(text: str) -> Optional[datetime]:
        """Simple time parser from natural language text."""
        now = datetime.now(timezone.utc)
        text_lower = text.lower()

        # "in X minutes/hours"
        in_match = re.search(r"in\s+(\d+)\s+(minute|hour|day)s?", text_lower)
        if in_match:
            amount = int(in_match.group(1))
            unit = in_match.group(2)
            delta = {"minute": timedelta(minutes=amount), "hour": timedelta(hours=amount), "day": timedelta(days=amount)}.get(unit, timedelta())
            return now + delta

        # "at HH:MM am/pm"
        at_match = re.search(r"at\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", text_lower)
        if at_match:
            hour = int(at_match.group(1))
            minute = int(at_match.group(2) or 0)
            ampm = at_match.group(3) or ""
            if ampm == "pm" and hour < 12:
                hour += 12
            elif ampm == "am" and hour == 12:
                hour = 0
            dt = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if dt < now:
                dt += timedelta(days=1)
            return dt

        # "tomorrow"
        if "tomorrow" in text_lower:
            return (now + timedelta(days=1)).replace(hour=9, minute=0, second=0)

        # "tonight"
        if "tonight" in text_lower:
            return now.replace(hour=21, minute=0, second=0, microsecond=0)

        return None
