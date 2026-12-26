"""
JARVIS — Official Free Google Calendar API Client (Separate DPAPI OAuth2)
═════════════════════════════════════════════════════════════════════════

Uses a dedicated Desktop OAuth2 client file at
`GOOGLE_CALENDAR_CREDENTIALS_PATH` (default: `config/google_credentials.json`).
Tokens are stored separately from Gmail and encrypted via Windows DPAPI.
Defaults to read-only scope (`calendar.readonly`) unless write access is
explicitly enabled (`CALENDAR_READONLY_ONLY=false`).
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from config.settings import settings
from core.logger import get_logger
from core.timezone_utils import ensure_utc, format_local
from security.permissions import permission_manager
from security.secrets_store import delete_secret, load_secret, store_secret

log = get_logger(__name__)

_SECRET_TOKEN_NAME = "calendar_oauth_token"
_SCOPES_READONLY = ["https://www.googleapis.com/auth/calendar.readonly"]
_SCOPES_FULL = [
    "https://www.googleapis.com/auth/calendar.readonly",
    "https://www.googleapis.com/auth/calendar.events",
]


class GoogleCalendarClient:
    """Google Calendar API v3 wrapper with separate DPAPI-encrypted OAuth2 auth."""

    def __init__(self, credentials_path: Optional[str] = None) -> None:
        self._service = None
        self._creds_path = credentials_path or settings.google_calendar_credentials_path
        self._account_id: Optional[str] = None

    @property
    def credentials_path(self) -> Path:
        return Path(self._creds_path)

    @property
    def is_configured(self) -> bool:
        return self.credentials_path.exists()

    @property
    def has_token(self) -> bool:
        return load_secret(_SECRET_TOKEN_NAME) is not None

    @property
    def scopes(self) -> list[str]:
        return _SCOPES_READONLY if settings.calendar_readonly_only else _SCOPES_FULL

    def get_status(self) -> dict[str, Any]:
        return {
            "credentials_present": self.is_configured,
            "connected": self.has_token,
            "readonly_only": settings.calendar_readonly_only,
            "account": self._account_id or ("(connected)" if self.has_token else "Not connected"),
            "credentials_path": str(self.credentials_path),
        }

    def disconnect(self) -> bool:
        """Delete stored DPAPI OAuth token and clear active service."""
        self._service = None
        self._account_id = None
        deleted = delete_secret(_SECRET_TOKEN_NAME)
        legacy = self.credentials_path.parent / "token.json"
        if legacy.exists():
            legacy.unlink()
            deleted = True
        log.info("Google Calendar disconnected (local OAuth token removed)")
        return deleted

    def _get_service(self):
        if self._service is not None:
            return self._service

        if not self.is_configured:
            raise FileNotFoundError(
                f"Google Calendar credentials not found at: {self.credentials_path}\n"
                "Place your dedicated Desktop OAuth2 client file at config/google_credentials.json."
            )

        from google.auth.transport.requests import Request  # type: ignore
        from google.oauth2.credentials import Credentials  # type: ignore
        from google_auth_oauthlib.flow import InstalledAppFlow  # type: ignore
        from googleapiclient.discovery import build  # type: ignore

        creds = None
        saved_json = load_secret(_SECRET_TOKEN_NAME)
        if saved_json:
            creds = Credentials.from_authorized_user_info(json.loads(saved_json), self.scopes)

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                flow = InstalledAppFlow.from_client_secrets_file(str(self.credentials_path), self.scopes)
                creds = flow.run_local_server(port=0, prompt="select_account")
            store_secret(_SECRET_TOKEN_NAME, creds.to_json())

        self._service = build("calendar", "v3", credentials=creds)
        try:
            cal = self._service.calendars().get(calendarId="primary").execute()
            self._account_id = cal.get("id")
        except Exception:
            pass
        log.success("Google Calendar connected via dedicated OAuth2 token")
        return self._service

    def get_upcoming_events(self, max_results: int = 10) -> list[dict[str, Any]]:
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
            log.warning(f"Google Calendar fetch failed: {type(exc).__name__}")
            return []

    def create_event(
        self,
        title: str,
        start_dt: datetime,
        end_dt: Optional[datetime] = None,
        description: str = "",
        location: str = "",
    ) -> dict[str, Any]:
        if settings.calendar_readonly_only:
            return {"error": "Google Calendar is in read-only mode (CALENDAR_READONLY_ONLY=true)."}

        start_utc = ensure_utc(start_dt, assume_local=True)
        end_utc = ensure_utc(end_dt, assume_local=True) if end_dt else (start_utc + timedelta(hours=1))

        approved = permission_manager.require_approval(
            action="Create Calendar Event",
            description=(
                f"Create event '{title}' at {format_local(start_utc)}"
                + (f" ({location})" if location else "")
            ),
            category="calendar_modify",
        )
        if not approved:
            return {"error": "Calendar event creation cancelled (user approval required)."}

        try:
            service = self._get_service()
            event_body = {
                "summary": title,
                "description": description,
                "location": location,
                "start": {"dateTime": start_utc.isoformat(), "timeZone": "UTC"},
                "end": {"dateTime": end_utc.isoformat(), "timeZone": "UTC"},
            }
            created = service.events().insert(calendarId="primary", body=event_body).execute()
            log.info(f"Calendar event created: '{title}' at {start_utc.isoformat()}")
            return created
        except Exception as exc:
            log.error(f"Event creation failed: {type(exc).__name__}")
            return {"error": "Failed to create calendar event."}

    def format_upcoming(self) -> str:
        events = self.get_upcoming_events(max_results=5)
        if not events:
            return "No upcoming Google Calendar events found, or calendar is not connected."
        lines = ["Here are your upcoming calendar events:"]
        for e in events:
            start = e.get("start", "Unknown time")
            try:
                dt = datetime.fromisoformat(start)
                start = format_local(dt, "%a %b %d at %I:%M %p")
            except Exception:
                pass
            lines.append(f"  - {start} — {e['summary']}")
        return "\n".join(lines)


# ── Singleton ─────────────────────────────────────────────────────────────────
google_calendar = GoogleCalendarClient()
