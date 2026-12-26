"""
JARVIS — Official Free Gmail API Client (Desktop OAuth2, DPAPI Token Storage)
═════════════════════════════════════════════════════════════════════════════

IMPORTANT:
  - Uses ONLY a dedicated user-supplied Desktop OAuth client file at
    `GMAIL_CREDENTIALS_PATH` (default: `config/gmail_credentials.json`).
  - Does NOT touch personal browser sessions, saved cookies, or other accounts.
  - Defaults to minimum read-only scope (`gmail.readonly`) when
    `GMAIL_READONLY_ONLY=true`.
  - Stores tokens encrypted via Windows DPAPI (`security.secrets_store`).
  - Provides account identity display and disconnect/revoke functionality.
"""

from __future__ import annotations

import base64
import json
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Optional

from config.settings import settings
from core.logger import get_logger
from security.secrets_store import delete_secret, load_secret, store_secret

log = get_logger(__name__)

_SECRET_TOKEN_NAME = "gmail_oauth_token"
_SCOPES_READONLY = ["https://www.googleapis.com/auth/gmail.readonly"]
_SCOPES_FULL = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/gmail.send",
]


class GmailClient:
    """Official Gmail API v1 wrapper with separate DPAPI-encrypted OAuth2 tokens."""

    def __init__(self, credentials_path: Optional[str] = None) -> None:
        self._creds_path = credentials_path or settings.gmail_credentials_path
        self._service = None
        self._account_email: Optional[str] = None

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
        return _SCOPES_READONLY if settings.gmail_readonly_only else _SCOPES_FULL

    def get_status(self) -> dict[str, Any]:
        return {
            "credentials_present": self.is_configured,
            "connected": self.has_token,
            "readonly_only": settings.gmail_readonly_only,
            "account": self._account_email or ("(connected — click refresh)" if self.has_token else "Not connected"),
            "credentials_path": str(self.credentials_path),
        }

    def disconnect(self) -> bool:
        """Delete stored DPAPI OAuth token and clear active service."""
        self._service = None
        self._account_email = None
        deleted = delete_secret(_SECRET_TOKEN_NAME)
        legacy = self.credentials_path.parent / "gmail_token.json"
        if legacy.exists():
            legacy.unlink()
            deleted = True
        log.info("Gmail disconnected (local OAuth token removed)")
        return deleted

    def _get_service(self):
        if self._service is not None:
            return self._service

        if not self.is_configured:
            raise FileNotFoundError(
                f"Gmail Desktop OAuth credentials not found at '{self.credentials_path}'. "
                "Use a dedicated Gmail project account (do NOT use your personal mailbox)."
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

        self._service = build("gmail", "v1", credentials=creds)
        try:
            profile = self._service.users().getProfile(userId="me").execute()
            self._account_email = profile.get("emailAddress")
        except Exception:
            pass
        log.success("Gmail API connected via dedicated OAuth2 token")
        return self._service

    def get_account_identity(self) -> Optional[str]:
        if self._account_email:
            return self._account_email
        if not self.has_token:
            return None
        service = self._get_service()
        profile = service.users().getProfile(userId="me").execute()
        self._account_email = profile.get("emailAddress")
        return self._account_email

    def list_recent_emails(self, max_results: int = 5) -> list[dict[str, Any]]:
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
        if settings.gmail_readonly_only:
            raise PermissionError("Gmail is configured in read-only mode (GMAIL_READONLY_ONLY=true).")
        service = self._get_service()
        msg = EmailMessage()
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(body)
        encoded = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")
        return service.users().drafts().create(userId="me", body={"message": {"raw": encoded}}).execute()

    def send_email(self, to: str, subject: str, body: str) -> dict[str, Any]:
        """Callers MUST obtain explicit PermissionManager approval first."""
        if settings.gmail_readonly_only:
            raise PermissionError("Gmail is configured in read-only mode (GMAIL_READONLY_ONLY=true).")
        service = self._get_service()
        msg = EmailMessage()
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(body)
        encoded = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")
        return service.users().messages().send(userId="me", body={"raw": encoded}).execute()


gmail_client = GmailClient()
