"""
JARVIS — Google Calendar Integration
══════════════════════════════════════

Reads and creates events in Google Calendar using the free
Google Calendar API v3 with OAuth2 service-account credentials.

Requires:
  - pip install google-api-python-client google-auth
  - A credentials.json from Google Cloud Console
  - GOOGLE_CALENDAR_CREDENTIALS_PATH set in .env
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from config.settings import settings
from core.logger import get_logger

log = get_logger(__name__)

_SCOPES = ["https://www.googleapis.com/auth/calendar.readonly",
           "https://www.googleapis.com/auth/calendar.events"]


class GoogleCalendarClient:
    """Google Calendar API v3 wrapper with OAuth2 auth."""

    def __init__(self) -> None:
        self._service = None
        self._creds_path = settings.google_calendar_credentials_path

    def _get_service(self):
        if self._service is not None:
            return self._service

        creds_file = Path(self._creds_path)
        if not creds_file.exists():
            raise FileNotFoundError(
                f"Google Calendar credentials not found at: {creds_file}\n"
                "Download from Google Cloud Console and save to config/google_credentials.json"
            )

        try:
            from google.oauth2.credentials import Credentials  # type: ignore
            from google_auth_oauthlib.flow import InstalledAppFlow  # type: ignore
            from google.auth.transport.requests import Request  # type: ignore
            from googleapiclient.discovery import build  # type: ignore

            token_path = creds_file.parent / "token.json"
            creds = None

            if token_path.exists():
                creds = Credentials.from_authorized_user_file(str(token_path), _SCOPES)

            if not creds or not creds.valid:
                if creds and creds.expired and creds.refresh_token:
                    creds.refresh(Request())
                else:
                    flow = InstalledAppFlow.from_client_secrets_file(str(creds_file), _SCOPES)
                    creds = flow.run_local_server(port=0)
                token_path.write_text(creds.to_json())

            self._service = build("calendar", "v3", credentials=creds)
            log.success("Google Calendar connected")
            return self._service
        except ImportError:
            raise RuntimeError("Install google-api-python-client: pip install google-api-python-client google-auth-oauthlib")

    def get_upcoming_events(self, max_results: int = 10) -> list[dict[str, Any]]:
        """Fetch upcoming calendar events."""
        try:
            service = self._get_service()
            now = datetime.now(timezone.utc).isoformat()
            result = service.events().list(
                calendarId="primary",
                timeMin=now,
                maxResults=max_results,
                singleEvents=True,
                orderBy="startTime",
            ).execute()
            events = result.get("items", [])
            return [
                {
                    "summary": e.get("summary", "Untitled"),
                    "start": e.get("start", {}).get("dateTime") or e.get("start", {}).get("date"),
                    "end": e.get("end", {}).get("dateTime") or e.get("end", {}).get("date"),
                    "location": e.get("location"),
                    "description": e.get("description", ""),
                }
                for e in events
            ]
        except Exception as exc:
            log.warning(f"Google Calendar fetch failed: {exc}")
            return []

    def create_event(
        self,
        title: str,
        start_dt: datetime,
        end_dt: Optional[datetime] = None,
        description: str = "",
        location: str = "",
    ) -> dict[str, Any]:
        """Create a new calendar event."""
        try:
            service = self._get_service()
            if end_dt is None:
                end_dt = start_dt + timedelta(hours=1)

            event_body = {
                "summary": title,
                "description": description,
                "location": location,
                "start": {"dateTime": start_dt.isoformat(), "timeZone": "UTC"},
                "end": {"dateTime": end_dt.isoformat(), "timeZone": "UTC"},
            }
            created = service.events().insert(calendarId="primary", body=event_body).execute()
            log.info(f"Calendar event created: '{title}' at {start_dt}")
            return created
        except Exception as exc:
            log.error(f"Event creation failed: {exc}")
            return {"error": str(exc)}

    def format_upcoming(self) -> str:
        """Return a human-readable string of upcoming events."""
        events = self.get_upcoming_events(max_results=5)
        if not events:
            return "No upcoming Google Calendar events found, or calendar is not connected."

        lines = ["Here are your upcoming calendar events:"]
        for e in events:
            start = e.get("start", "Unknown time")
            try:
                dt = datetime.fromisoformat(start)
                start = dt.strftime("%a %b %d at %I:%M %p")
            except Exception:
                pass
            lines.append(f"  📅 {start} — {e['summary']}")
        return "\n".join(lines)


# ── Singleton ─────────────────────────────────────────────────────────────────
google_calendar = GoogleCalendarClient()
