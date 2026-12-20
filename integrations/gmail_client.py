"""
JARVIS — Official Free Gmail API Client (OAuth2)
════════════════════════════════════════════════

Optional integration using Google's official free Gmail API v1.
Requires user-supplied OAuth2 client secrets at GMAIL_CREDENTIALS_PATH.
Never hardcodes credentials or stores secrets in source code.

Install optional dependencies:
    pip install google-api-python-client google-auth-oauthlib
"""

from __future__ import annotations

import base64
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from config.settings import settings
from core.logger import get_logger

log = get_logger(__name__)

_SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/gmail.send",
]


class GmailClient:
    """Official Gmail API v1 wrapper with OAuth2 authentication."""

    def __init__(self, credentials_path: str | None = None) -> None:
        self._creds_path = credentials_path or settings.gmail_credentials_path
        self._service = None

    @property
    def is_configured(self) -> bool:
        return Path(self._creds_path).exists()

    def _get_service(self):
        if self._service is not None:
            return self._service

        creds_file = Path(self._creds_path)
        if not creds_file.exists():
            raise FileNotFoundError(
                f"Gmail OAuth credentials not found at '{creds_file}'. "
                "Download credentials.json from Google Cloud Console and configure "
                "GMAIL_CREDENTIALS_PATH in .env."
            )

        from google.auth.transport.requests import Request  # type: ignore
        from google.oauth2.credentials import Credentials  # type: ignore
        from google_auth_oauthlib.flow import InstalledAppFlow  # type: ignore
        from googleapiclient.discovery import build  # type: ignore

        token_path = creds_file.parent / "gmail_token.json"
        creds = None
        if token_path.exists():
            creds = Credentials.from_authorized_user_file(str(token_path), _SCOPES)
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                flow = InstalledAppFlow.from_client_secrets_file(str(creds_file), _SCOPES)
                creds = flow.run_local_server(port=0)
            token_path.write_text(creds.to_json(), encoding="utf-8")

        self._service = build("gmail", "v1", credentials=creds)
        log.success("Gmail API connected via OAuth2")
        return self._service

    def list_recent_emails(self, max_results: int = 5) -> list[dict[str, Any]]:
        """Return subject, sender, and snippet for recent inbox messages."""
        service = self._get_service()
        resp = (
            service.users()
            .messages()
            .list(userId="me", maxResults=max_results, labelIds=["INBOX"])
            .execute()
        )
        items = []
        for msg_ref in resp.get("messages", []):
            detail = (
                service.users()
                .messages()
                .get(
                    userId="me",
                    id=msg_ref["id"],
                    format="metadata",
                    metadataHeaders=["From", "Subject", "Date"],
                )
                .execute()
            )
            headers = {h["name"]: h["value"] for h in detail.get("payload", {}).get("headers", [])}
            items.append({
                "id": msg_ref["id"],
                "from": headers.get("From", ""),
                "subject": headers.get("Subject", "(no subject)"),
                "date": headers.get("Date", ""),
                "snippet": detail.get("snippet", ""),
            })
        return items

    def create_draft(self, to: str, subject: str, body: str) -> dict[str, Any]:
        """Create an email draft without sending it."""
        service = self._get_service()
        msg = EmailMessage()
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(body)
        encoded = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")
        return (
            service.users()
            .drafts()
            .create(userId="me", body={"message": {"raw": encoded}})
            .execute()
        )

    def send_email(self, to: str, subject: str, body: str) -> dict[str, Any]:
        """Send an email (callers MUST obtain explicit user approval first)."""
        service = self._get_service()
        msg = EmailMessage()
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(body)
        encoded = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")
        return (
            service.users()
            .messages()
            .send(userId="me", body={"raw": encoded})
            .execute()
        )


gmail_client = GmailClient()
