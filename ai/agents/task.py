"""
JARVIS — Task & Reminder Agent (Timezone-Aware IST/Local → UTC)
═══════════════════════════════════════════════════════════════

Fixes the confirmed UTC-vs-IST bug:
  - Parses user-provided times in the user's local timezone (Windows detected,
    defaulting to Asia/Kolkata / IST +05:30).
  - Stores timestamps consistently in UTC in SQLite.
  - Converts stored UTC timestamps back to local time for display and speech.
  - Supports recurring reminders (daily, weekly:<weekday>, monthly),
    cancellation ("cancel my next reminder"), today's reminders, overdue
    listing, and duplicate prevention.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone, tzinfo
from typing import Optional

from ai.llm.client import llm
from core.logger import get_logger
from core.timezone_utils import (
    ensure_utc,
    format_local,
    get_local_timezone,
    local_day_bounds_utc,
    now_local,
    now_utc,
    to_local,
)
from database.models import Reminder, Task
from database.session import get_db_session

log = get_logger(__name__)

_TASK_SYSTEM = (
    "You are the JARVIS Task Agent. Manage tasks, reminders, and schedules accurately. "
    "Never invent tasks or reminders that are not stored in the database."
)

_WEEKDAYS = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
}


def compute_next_occurrence(current_utc: datetime, recurrence: str) -> Optional[datetime]:
    """Return the next UTC fire time for a recurring reminder, or None."""
    rec = (recurrence or "none").strip().lower()
    if rec in ("", "none"):
        return None
    local_dt = to_local(current_utc)
    if rec == "daily":
        next_local = local_dt + timedelta(days=1)
    elif rec == "weekly" or rec.startswith("weekly:"):
        next_local = local_dt + timedelta(days=7)
    elif rec == "monthly":
        month = local_dt.month + 1
        year = local_dt.year
        if month > 12:
            month = 1
            year += 1
        day = min(local_dt.day, 28)
        next_local = local_dt.replace(year=year, month=month, day=day)
    else:
        return None
    return next_local.astimezone(timezone.utc)


def _extract_time_of_day(text_lower: str, default_hour: int = 9, explicit_evening: bool = False) -> tuple[Optional[int], int, bool]:
    """
    Extract (hour_24, minute, found). Returns (None, 0, False) if no time found,
    or raises ValueError on invalid times like 25:99.
    """
    match = re.search(
        r"\b(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b",
        text_lower,
    )
    # Prefer explicit "at HH..." pattern over random numbers in text
    at_match = re.search(
        r"\bat\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b",
        text_lower,
    )
    m = at_match or (match if match and (match.group(3) or match.group(2)) else None)
    if not m:
        return None, 0, False

    raw_hour = int(m.group(1))
    minute = int(m.group(2) or 0)
    ampm = (m.group(3) or "").lower()

    if minute < 0 or minute > 59:
        raise ValueError(f"Invalid minute value: {minute}")

    if ampm:
        if raw_hour < 1 or raw_hour > 12:
            raise ValueError(f"Invalid 12-hour value: {raw_hour}")
        if ampm == "pm" and raw_hour < 12:
            hour = raw_hour + 12
        elif ampm == "am" and raw_hour == 12:
            hour = 0
        else:
            hour = raw_hour
    else:
        if raw_hour < 0 or raw_hour > 23:
            raise ValueError(f"Invalid hour value: {raw_hour}")
        hour = raw_hour
        if explicit_evening and 1 <= hour <= 11:
            hour += 12

    return hour, minute, True


def _clean_reminder_title(text: str) -> str:
    """Strip command boilerplate and time expressions to derive a clean title."""
    title = re.sub(
        r"\b(remind\s+me\s+(?:to\s+)?|set\s+(?:a\s+)?reminder\s+(?:to\s+|for\s+)?|please\s+)\b",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    title = re.sub(
        r"\bevery\s+(?:day|morning|night|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
        " ",
        title,
        flags=re.IGNORECASE,
    )
    title = re.sub(r"\bin\s+\d+\s*(?:minute|min|hour|hr|day)s?\b", " ", title, flags=re.IGNORECASE)
    title = re.sub(r"\b(?:tomorrow|tonight|today)\b", " ", title, flags=re.IGNORECASE)
    title = re.sub(r"\bat\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?\b", " ", title, flags=re.IGNORECASE)
    title = re.sub(r"\s+", " ", title).strip(" .,-:")
    return title or "Reminder"


class TaskAgent:
    """Manages task and reminder CRUD with local-timezone NLP parsing."""

    def __init__(self, user_id: int = 1) -> None:
        self.user_id = user_id

    def process(
        self,
        user_input: str,
        history: Optional[list[dict]] = None,
        memory_context: str = "",
    ) -> str:
        text_lower = (user_input or "").lower().strip()

        if any(w in text_lower for w in ("cancel", "delete", "remove", "dismiss")) and "reminder" in text_lower:
            return self._cancel_reminder(user_input)
        if any(p in text_lower for p in ("show today's reminders", "todays reminders", "today's reminders", "show reminders", "my reminders", "list reminders", "upcoming reminders")):
            return self.list_todays_reminders() if "today" in text_lower else self.list_upcoming_reminders()
        if any(w in text_lower for w in ("remind", "reminder", "alert", "notify")):
            return self._handle_reminder(user_input)
        if any(w in text_lower for w in ("list task", "show task", "my tasks", "pending", "what do i")):
            return self._list_tasks()
        if any(w in text_lower for w in ("complete", "done", "finished", "mark", "check off")):
            return self._complete_task_via_llm(user_input)
        if any(w in text_lower for w in ("agenda", "schedule", "today", "upcoming")):
            return self._daily_agenda()
        if any(w in text_lower for w in ("add task", "create task", "new task", "todo", "to-do", "to do")):
            return self._handle_task_creation(user_input)

        system = _TASK_SYSTEM + (f"\n\nCONTEXT:\n{memory_context}" if memory_context else "")
        return llm.chat(prompt=user_input, system=system, history=history)

    # ── Reminder Parsing & CRUD ───────────────────────────────────────────────

    @classmethod
    def _parse_time_and_recurrence(
        cls,
        text: str,
        reference_local: Optional[datetime] = None,
        tz: Optional[tzinfo] = None,
    ) -> tuple[Optional[datetime], str]:
        """
        Parse natural language time in local TZ and return (utc_datetime, recurrence).
        Raises ValueError on explicitly invalid date/time values.
        """
        local_tz = tz or get_local_timezone()
        base_local = reference_local.astimezone(local_tz) if reference_local else now_local(local_tz)
        text_lower = text.lower()

        # 1. Relative offset: "in X minutes/hours/days"
        in_match = re.search(r"\bin\s+(\d+)\s*(minute|min|hour|hr|day)s?\b", text_lower)
        if in_match:
            amount = int(in_match.group(1))
            if amount <= 0 or amount > 10000:
                raise ValueError(f"Invalid relative duration: {amount}")
            unit = in_match.group(2)
            if unit in ("minute", "min"):
                delta = timedelta(minutes=amount)
            elif unit in ("hour", "hr"):
                delta = timedelta(hours=amount)
            else:
                delta = timedelta(days=amount)
            return (base_local + delta).astimezone(timezone.utc), "none"

        # 2. Recurring: "every <weekday> [at HH:MM am/pm]" or "every day [at ...]"
        every_day = re.search(r"\bevery\s+day\b|\bdaily\b", text_lower)
        if every_day:
            hour, minute, found = _extract_time_of_day(text_lower)
            h = hour if found and hour is not None else 9
            target = base_local.replace(hour=h, minute=minute, second=0, microsecond=0)
            if target <= base_local:
                target += timedelta(days=1)
            return target.astimezone(timezone.utc), "daily"

        for day_name, weekday_idx in _WEEKDAYS.items():
            if re.search(rf"\bevery\s+{day_name}\b", text_lower):
                hour, minute, found = _extract_time_of_day(text_lower)
                h = hour if found and hour is not None else 9
                days_ahead = (weekday_idx - base_local.weekday()) % 7
                target = (base_local + timedelta(days=days_ahead)).replace(
                    hour=h, minute=minute, second=0, microsecond=0
                )
                if target <= base_local:
                    target += timedelta(days=7)
                return target.astimezone(timezone.utc), f"weekly:{day_name}"

        # 3. "tomorrow [at HH:MM am/pm]"
        if "tomorrow" in text_lower:
            hour, minute, found = _extract_time_of_day(text_lower)
            h = hour if found and hour is not None else 9
            target = (base_local + timedelta(days=1)).replace(
                hour=h, minute=minute, second=0, microsecond=0
            )
            return target.astimezone(timezone.utc), "none"

        # 4. "tonight [at HH:MM]" (e.g. "tonight at 9" -> 21:00 local)
        if "tonight" in text_lower:
            hour, minute, found = _extract_time_of_day(text_lower, explicit_evening=True)
            h = hour if found and hour is not None else 21
            target = base_local.replace(hour=h, minute=minute, second=0, microsecond=0)
            if target <= base_local:
                target += timedelta(days=1)
            return target.astimezone(timezone.utc), "none"

        # 5. "at HH:MM am/pm" (today in local TZ, or tomorrow if already passed)
        hour, minute, found = _extract_time_of_day(text_lower)
        if found and hour is not None:
            target = base_local.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if target <= base_local:
                target += timedelta(days=1)
            return target.astimezone(timezone.utc), "none"

        return None, "none"

    @classmethod
    def _parse_time(
        cls,
        text: str,
        reference_local: Optional[datetime] = None,
        tz: Optional[tzinfo] = None,
    ) -> Optional[datetime]:
        """Backwards-compatible wrapper returning UTC datetime or None."""
        dt, _rec = cls._parse_time_and_recurrence(text, reference_local=reference_local, tz=tz)
        return dt

    def _handle_reminder(
        self,
        text: str,
        reference_local: Optional[datetime] = None,
    ) -> str:
        try:
            remind_utc, recurrence = self._parse_time_and_recurrence(text, reference_local=reference_local)
        except ValueError as exc:
            return f"That time doesn't look valid ({exc}). Please try something like 'Remind me at 9 AM'."

        title = _clean_reminder_title(text)
        if not remind_utc:
            return f"I'd be happy to set a reminder for \"{title}\". When should I remind you?"

        try:
            with get_db_session() as session:
                # Duplicate prevention: check same title + exact UTC minute
                existing = (
                    session.query(Reminder)
                    .filter(
                        Reminder.user_id == self.user_id,
                        Reminder.title == title,
                        Reminder.is_dismissed == False,  # noqa: E712
                        Reminder.is_triggered == False,  # noqa: E712
                    )
                    .all()
                )
                for r in existing:
                    if r.remind_at and abs((ensure_utc(r.remind_at) - remind_utc).total_seconds()) < 60:
                        local_str = format_local(r.remind_at)
                        return f"You already have a reminder for \"{title}\" at {local_str}."

                reminder = Reminder(
                    user_id=self.user_id,
                    title=title,
                    message=text,
                    remind_at=remind_utc,
                    recurrence=recurrence,
                )
                session.add(reminder)

            local_str = format_local(remind_utc)
            rec_label = f" (repeats {recurrence})" if recurrence != "none" else ""
            log.info(f"Reminder created: '{title}' at {remind_utc.isoformat()} ({local_str}){rec_label}")
            return f"Done! I've set a reminder: \"{title}\" for {local_str}{rec_label}."
        except Exception as exc:
            log.error(f"Reminder creation failed: {type(exc).__name__}")
            return "I encountered an error creating that reminder. Please try again."

    def list_todays_reminders(self, reference_utc: Optional[datetime] = None) -> str:
        """Return today's active reminders formatted in local timezone."""
        start_utc, end_utc = local_day_bounds_utc(reference_utc=reference_utc)
        now = reference_utc or now_utc()
        try:
            with get_db_session() as session:
                rows = (
                    session.query(Reminder)
                    .filter(
                        Reminder.user_id == self.user_id,
                        Reminder.is_dismissed == False,  # noqa: E712
                    )
                    .order_by(Reminder.remind_at.asc())
                    .all()
                )
                todays = [
                    r for r in rows
                    if r.remind_at and start_utc <= ensure_utc(r.remind_at) < end_utc
                ]
                if not todays:
                    return "You have no reminders scheduled for today."

                lines = [f"Here are your reminders for today ({len(todays)}):"]
                for r in todays:
                    dt_utc = ensure_utc(r.remind_at)
                    status = " [overdue]" if (dt_utc < now and not r.is_triggered) else (" [done]" if r.is_triggered else "")
                    rec = f" ({r.recurrence})" if r.recurrence and r.recurrence != "none" else ""
                    lines.append(f"- {format_local(dt_utc, '%I:%M %p')} — {r.title}{rec}{status}")
                return "\n".join(lines)
        except Exception as exc:
            log.error(f"List today's reminders failed: {type(exc).__name__}")
            return "I couldn't load today's reminders."

    def list_upcoming_reminders(self) -> str:
        try:
            with get_db_session() as session:
                rows = (
                    session.query(Reminder)
                    .filter(
                        Reminder.user_id == self.user_id,
                        Reminder.is_dismissed == False,  # noqa: E712
                        Reminder.is_triggered == False,  # noqa: E712
                    )
                    .order_by(Reminder.remind_at.asc())
                    .limit(15)
                    .all()
                )
                if not rows:
                    return "You have no upcoming reminders."
                lines = [f"Here are your upcoming reminders ({len(rows)}):"]
                for r in rows:
                    rec = f" ({r.recurrence})" if r.recurrence and r.recurrence != "none" else ""
                    lines.append(f"- {format_local(r.remind_at, '%I:%M %p on %b %d')} — {r.title}{rec}")
                return "\n".join(lines)
        except Exception as exc:
            log.error(f"List upcoming reminders failed: {type(exc).__name__}")
            return "I couldn't load your reminders."

    def _cancel_reminder(self, text: str) -> str:
        text_lower = text.lower()
        try:
            with get_db_session() as session:
                active = (
                    session.query(Reminder)
                    .filter(
                        Reminder.user_id == self.user_id,
                        Reminder.is_dismissed == False,  # noqa: E712
                        Reminder.is_triggered == False,  # noqa: E712
                    )
                    .order_by(Reminder.remind_at.asc())
                    .all()
                )
                if not active:
                    return "You have no active reminders to cancel."

                if "next" in text_lower:
                    target = active[0]
                else:
                    # Match by title keywords
                    keywords = [
                        w for w in re.findall(r"[a-z0-9]+", text_lower)
                        if w not in ("cancel", "delete", "remove", "dismiss", "my", "the", "reminder", "reminders", "please")
                    ]
                    target = None
                    for r in active:
                        if keywords and any(k in r.title.lower() for k in keywords):
                            target = r
                            break
                    if target is None:
                        target = active[0]

                target.is_dismissed = True
                when = format_local(target.remind_at, "%I:%M %p on %b %d")
                return f"Cancelled reminder: \"{target.title}\" ({when})."
        except Exception as exc:
            log.error(f"Cancel reminder failed: {type(exc).__name__}")
            return "I couldn't cancel that reminder."

    # ── Tasks ─────────────────────────────────────────────────────────────────

    def _handle_task_creation(self, text: str) -> str:
        extracted = llm.chat(
            prompt=f"Extract just the task title from this request (reply with ONLY the task title, nothing else): '{text}'",
            system="You extract task titles from natural language. Reply with only the task title text.",
        )
        title = (extracted or "").strip().strip('"').strip("'")
        if not title or len(title) > 200 or "ollama" in title.lower():
            title = re.sub(
                r"\b(add|create|new|task|todo|to-do|to do|please)\b",
                "",
                text,
                flags=re.IGNORECASE,
            ).strip() or text[:200]

        priority = "medium"
        lower = text.lower()
        if any(w in lower for w in ("urgent", "asap", "immediately", "critical")):
            priority = "urgent"
        elif any(w in lower for w in ("important", "high priority")):
            priority = "high"
        elif any(w in lower for w in ("low priority", "whenever", "sometime")):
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
            log.error(f"Task creation failed: {type(exc).__name__}")
            return "I couldn't create that task. Please try again."

    def _list_tasks(self) -> str:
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
                    due = f" (due {format_local(t.due_date, '%b %d')})" if t.due_date else ""
                    lines.append(f"{i}. [{t.priority.upper()}] {t.title}{due}")
                return "\n".join(lines)
        except Exception as exc:
            log.error(f"Task list failed: {type(exc).__name__}")
            return "I couldn't retrieve your tasks. Please try again."

    def _daily_agenda(self) -> str:
        start_utc, end_utc = local_day_bounds_utc()
        now = now_utc()
        lines = ["Here's your agenda:"]
        try:
            with get_db_session() as session:
                all_rem = (
                    session.query(Reminder)
                    .filter(
                        Reminder.user_id == self.user_id,
                        Reminder.is_dismissed == False,  # noqa: E712
                    )
                    .order_by(Reminder.remind_at.asc())
                    .all()
                )
                todays_rem = [
                    r for r in all_rem
                    if r.remind_at and start_utc <= ensure_utc(r.remind_at) < end_utc
                ]
                if todays_rem:
                    lines.append("\nREMINDERS:")
                    for r in todays_rem:
                        lines.append(f"  - {format_local(r.remind_at, '%I:%M %p')} — {r.title}")

                tasks = (
                    session.query(Task)
                    .filter(
                        Task.user_id == self.user_id,
                        Task.status == "pending",
                        Task.due_date != None,  # noqa: E711
                    )
                    .order_by(Task.due_date.asc())
                    .limit(10)
                    .all()
                )
                due_tasks = [t for t in tasks if t.due_date and ensure_utc(t.due_date) <= end_utc]
                if due_tasks:
                    lines.append("\nDUE TASKS:")
                    for t in due_tasks:
                        lbl = "overdue" if ensure_utc(t.due_date) < now else "today"
                        lines.append(f"  - {t.title} [{lbl}]")

            if len(lines) == 1:
                return "Your agenda is clear today!"
            return "\n".join(lines)
        except Exception as exc:
            log.error(f"Agenda failed: {type(exc).__name__}")
            return "I couldn't load your agenda right now."

    def _complete_task_via_llm(self, text: str) -> str:
        extracted = llm.chat(
            prompt=f"What task is the user trying to mark as complete from: '{text}'? Reply with just the task name or keywords.",
            system="Extract task reference from user input. Reply with only the task name.",
        )
        query = (extracted or "").strip()
        if not query or "ollama" in query.lower():
            query = re.sub(
                r"\b(mark|task|complete|completed|done|finished|check off|as|the|my)\b",
                "",
                text,
                flags=re.IGNORECASE,
            ).strip()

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
                    task.completed_at = now_utc()
                    log.info(f"Task completed: '{task.title}'")
                    return f"Marked \"{task.title}\" as complete."
                return f"I couldn't find a pending task matching \"{query}\"."
        except Exception as exc:
            log.error(f"Task completion failed: {type(exc).__name__}")
            return "I couldn't update that task. Please try again."
