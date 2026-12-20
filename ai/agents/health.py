"""
JARVIS — Health Agent
═════════════════════

Tracks health metrics, medications, appointments, and wellness goals.

Capabilities:
  - Log vitals (heart rate, weight, blood pressure, etc.)
  - Track medication schedules
  - Log symptoms and daily health notes
  - Show health history and trends
  - Set health reminders
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Optional

from ai.llm.client import llm
from core.logger import get_logger
from database.models import HealthLog, Reminder
from database.session import get_db_session

log = get_logger(__name__)

_HEALTH_SYSTEM = """You are the JARVIS Health Agent. Help track health, medications, and wellness.
Always remind users that you are not a medical professional and important health decisions should involve a doctor.
Be supportive and encouraging about healthy lifestyle choices."""


def _load_health_prompt() -> str:
    try:
        from pathlib import Path
        p = Path(__file__).resolve().parent.parent.parent / "prompts" / "health.txt"
        return p.read_text(encoding="utf-8").strip()
    except Exception:
        return _HEALTH_SYSTEM


_SYSTEM = _load_health_prompt()


class HealthAgent:
    """Health and wellness tracker with NLP logging."""

    def __init__(self, user_id: int = 1) -> None:
        self.user_id = user_id

    def process(
        self,
        user_input: str,
        history: Optional[list[dict]] = None,
        memory_context: str = "",
    ) -> str:
        """Route health requests."""
        text_lower = user_input.lower()

        if any(w in text_lower for w in ["weight", "weigh", "kg", "pounds"]):
            return self._log_vital("weight", user_input)
        elif any(w in text_lower for w in ["heart rate", "pulse", "bpm"]):
            return self._log_vital("heart_rate", user_input)
        elif any(w in text_lower for w in ["blood pressure", "bp", "systolic"]):
            return self._log_vital("blood_pressure", user_input)
        elif any(w in text_lower for w in ["sleep", "slept", "hours of sleep"]):
            return self._log_vital("sleep", user_input)
        elif any(w in text_lower for w in ["water", "drank", "hydration"]):
            return self._log_vital("water_intake", user_input)
        elif any(w in text_lower for w in ["medicine", "medication", "pill", "tablet", "dose", "drug", "vitamin"]):
            return self._log_medication(user_input)
        elif any(w in text_lower for w in ["symptom", "feel", "pain", "headache", "fever", "sick", "nausea"]):
            return self._log_symptom(user_input)
        elif any(w in text_lower for w in ["workout", "exercise", "gym", "run", "walk", "yoga"]):
            return self._log_workout(user_input)
        elif any(w in text_lower for w in ["summary", "history", "how have i been", "health report"]):
            return self._health_summary()
        else:
            system = _SYSTEM
            if memory_context:
                system += f"\n\nUSER HEALTH CONTEXT:\n{memory_context}"
            return llm.chat(prompt=user_input, system=system, history=history)

    def _log_vital(self, metric_name: str, text: str) -> str:
        """Log a vital sign metric."""
        value = self._extract_number(text)
        unit_map = {
            "weight": "kg",
            "heart_rate": "bpm",
            "blood_pressure": "mmHg",
            "sleep": "hours",
            "water_intake": "liters",
        }
        unit = unit_map.get(metric_name, "")
        display_name = metric_name.replace("_", " ").title()

        if value is None:
            return f"What is your {display_name}? Please include the number."

        try:
            with get_db_session() as session:
                log_entry = HealthLog(
                    user_id=self.user_id,
                    log_type="vitals",
                    metric_name=metric_name,
                    metric_value=str(value),
                    unit=unit,
                    notes=text[:200],
                    recorded_at=datetime.now(timezone.utc),
                )
                session.add(log_entry)
            log.info(f"Health vital logged: {metric_name} = {value} {unit}")
            return f"Logged your {display_name}: {value} {unit}. Keep it up! 💪"
        except Exception as exc:
            log.error(f"Health log failed: {exc}")
            return f"I couldn't log your {display_name}. Please try again."

    def _log_medication(self, text: str) -> str:
        """Log medication intake."""
        # Extract medicine name heuristically
        med_match = re.search(
            r"(took|took my|took a|had|taken|taking|started)\s+([a-zA-Z\s]+?)(?:\s+\d|$|\.)",
            text,
            re.IGNORECASE,
        )
        medicine = med_match.group(2).strip() if med_match else "medication"

        try:
            with get_db_session() as session:
                entry = HealthLog(
                    user_id=self.user_id,
                    log_type="medicine",
                    metric_name="medication",
                    metric_value=medicine,
                    unit="dose",
                    notes=text[:200],
                    recorded_at=datetime.now(timezone.utc),
                )
                session.add(entry)
            log.info(f"Medication logged: {medicine}")
            return f"Medication logged: {medicine}. Stay on track with your health! 💊"
        except Exception as exc:
            log.error(f"Medication log failed: {exc}")
            return "I couldn't log that medication. Please try again."

    def _log_symptom(self, text: str) -> str:
        """Log a symptom."""
        try:
            with get_db_session() as session:
                entry = HealthLog(
                    user_id=self.user_id,
                    log_type="symptom",
                    metric_name="symptom",
                    metric_value=text[:100],
                    notes=text[:200],
                    recorded_at=datetime.now(timezone.utc),
                )
                session.add(entry)
            log.info(f"Symptom logged: {text[:50]}")
            response = f"Symptom logged. I hope you feel better soon. "
            if any(w in text.lower() for w in ["severe", "chest pain", "can't breathe", "difficulty breathing"]):
                response += "⚠️ These symptoms sound serious — please consult a doctor or call emergency services if needed."
            else:
                response += "If symptoms persist, consider seeing a healthcare professional."
            return response
        except Exception as exc:
            log.error(f"Symptom log failed: {exc}")
            return "Symptom logged. Take care of yourself!"

    def _log_workout(self, text: str) -> str:
        """Log a workout session."""
        duration_match = re.search(r"(\d+)\s*(?:min|minute|hour|hr)", text, re.IGNORECASE)
        duration = duration_match.group(0) if duration_match else "session"

        workout_types = {
            "run|running|jog": "Running",
            "walk|walking": "Walking",
            "gym|weight|lift|bench|squat": "Weight Training",
            "yoga|meditation": "Yoga",
            "swim|swimming": "Swimming",
            "cycle|cycling|bike": "Cycling",
        }
        workout_type = "Workout"
        for pattern, name in workout_types.items():
            if re.search(pattern, text.lower()):
                workout_type = name
                break

        try:
            with get_db_session() as session:
                entry = HealthLog(
                    user_id=self.user_id,
                    log_type="workout",
                    metric_name="exercise",
                    metric_value=workout_type,
                    unit=duration,
                    notes=text[:200],
                    recorded_at=datetime.now(timezone.utc),
                )
                session.add(entry)
            log.info(f"Workout logged: {workout_type} ({duration})")
            return f"Workout logged: {workout_type} for {duration}. Excellent work! 🏃‍♂️"
        except Exception as exc:
            log.error(f"Workout log failed: {exc}")
            return "Workout logged! Keep up the great work!"

    def _health_summary(self) -> str:
        """Generate a health summary from recent logs."""
        try:
            with get_db_session() as session:
                logs = (
                    session.query(HealthLog)
                    .filter_by(user_id=self.user_id)
                    .order_by(HealthLog.recorded_at.desc())
                    .limit(20)
                    .all()
                )
                if not logs:
                    return "No health data logged yet. Start tracking your vitals, medications, and workouts!"

                # Group by type
                grouped: dict[str, list] = {}
                for entry in logs:
                    grouped.setdefault(entry.log_type, []).append(entry)

                lines = ["📊 Your Health Summary:"]
                for log_type, entries in grouped.items():
                    lines.append(f"\n{log_type.upper()}:")
                    for e in entries[:3]:
                        date_str = e.recorded_at.strftime("%b %d")
                        lines.append(f"  • {date_str}: {e.metric_name} = {e.metric_value} {e.unit or ''}")

                return "\n".join(lines)
        except Exception as exc:
            log.error(f"Health summary failed: {exc}")
            return "I couldn't load your health summary right now."

    @staticmethod
    def _extract_number(text: str) -> Optional[float]:
        """Extract the first number from text."""
        match = re.search(r"(\d+(?:\.\d+)?)", text)
        return float(match.group(1)) if match else None
