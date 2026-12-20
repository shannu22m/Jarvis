"""
JARVIS — Communication Agent
════════════════════════════

Handles Gmail, Google Calendar, and WhatsApp Web drafting/sending workflows.
Security rule: ALWAYS requires explicit user confirmation via PermissionManager
before sending any email or message. Provides clear manual fallbacks when
OAuth credentials or optional libraries are not configured.
"""

from __future__ import annotations

import re
import urllib.parse
import webbrowser
from typing import Optional

from ai.llm.client import llm
from core.logger import get_logger
from integrations.gmail_client import gmail_client
from integrations.google_calendar import GoogleCalendarClient
from security.permissions import permission_manager

log = get_logger(__name__)

_COMM_SYSTEM = (
    "You are the JARVIS Communication Agent. Draft clear, polite, concise emails "
    "and messages. Never claim a message was sent unless confirmed."
)


class CommunicationAgent:
    """Orchestrates email, calendar, and messaging workflows safely."""

    def __init__(self) -> None:
        self._calendar = GoogleCalendarClient()

    def process(self, user_input: str, memory_context: str = "") -> str:
        text_lower = user_input.lower()

        if "calendar" in text_lower:
            return self._handle_calendar(user_input)
        if "whatsapp" in text_lower:
            return self._handle_whatsapp(user_input)
        if any(w in text_lower for w in ("inbox", "read email", "check email", "my emails", "summarize email")):
            return self._summarize_inbox()
        if any(w in text_lower for w in ("send email", "email to", "send an email")):
            return self._send_email_flow(user_input)
        if any(w in text_lower for w in ("draft email", "draft an email", "write an email", "reply to")):
            return self._draft_email(user_input, memory_context)

        system = _COMM_SYSTEM + (f"\n\nCONTEXT:\n{memory_context}" if memory_context else "")
        return llm.chat(prompt=user_input, system=system)

    # ── Gmail ─────────────────────────────────────────────────────────────────

    def _summarize_inbox(self) -> str:
        if not gmail_client.is_configured:
            return (
                "Gmail OAuth credentials are not configured yet. "
                "Place your free Google Cloud OAuth file at config/gmail_credentials.json "
                "and install google-api-python-client + google-auth-oauthlib to read your inbox."
            )
        try:
            emails = gmail_client.list_recent_emails(max_results=5)
            if not emails:
                return "Your inbox has no recent messages."
            summary_lines = [
                f"- From {e['from']}: {e['subject']} — {e['snippet'][:80]}"
                for e in emails
            ]
            joined = "\n".join(summary_lines)
            return llm.chat(
                prompt=f"Summarize these recent emails concisely for voice output:\n{joined}",
                system=_COMM_SYSTEM,
            )
        except Exception as exc:
            log.error(f"Gmail inbox error: {exc}")
            return f"Could not access Gmail inbox: {exc}"

    def _draft_email(self, user_input: str, memory_context: str = "") -> str:
        system = _COMM_SYSTEM + (f"\n\nCONTEXT:\n{memory_context}" if memory_context else "")
        draft = llm.chat(
            prompt=f"Draft this email (include Subject and Body):\n{user_input}",
            system=system,
        )
        return f"Here is your email draft (not sent):\n\n{draft}"

    def _send_email_flow(self, user_input: str) -> str:
        match = re.search(
            r"to\s+([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})\s*(?:subject\s*[:\-]?\s*(.+?))?\s*(?:saying|body|message)\s*[:\-]?\s*(.+)$",
            user_input,
            re.IGNORECASE,
        )
        if not match:
            draft = self._draft_email(user_input)
            return (
                "Please provide the recipient email address and message clearly before sending.\n"
                + draft
            )

        to_addr = match.group(1).strip()
        subject = (match.group(2) or "Message from Shanmukha").strip()
        body = match.group(3).strip()

        if not gmail_client.is_configured:
            return (
                f"Draft prepared for {to_addr} (Subject: {subject}): \"{body}\"\n"
                "Gmail is not configured yet, so nothing was sent. "
                "Add config/gmail_credentials.json to enable official Gmail OAuth sending."
            )

        approved = permission_manager.require_approval(
            action="Send Email",
            description=f"Send email to {to_addr}\nSubject: {subject}\n\n{body}",
            category="send_email",
        )
        if not approved:
            return f"Email to {to_addr} was cancelled (not approved)."

        try:
            gmail_client.send_email(to=to_addr, subject=subject, body=body)
            return f"Email sent to {to_addr}."
        except Exception as exc:
            log.error(f"Gmail send failed: {exc}")
            return f"Failed to send email: {exc}"

    # ── WhatsApp Web (manual-assisted / approval-gated) ───────────────────────

    def _handle_whatsapp(self, user_input: str) -> str:
        match = re.search(
            r"(?:message|send|text)\s+(?:to\s+)?([+\dA-Za-z][A-Za-z0-9\s]{0,30}?)\s+(?:saying|:)\s*['\"]?(.+?)['\"]?$",
            user_input,
            re.IGNORECASE,
        )
        if not match:
            return (
                "WhatsApp draft ready — please specify recipient and message. "
                "Example: 'Send WhatsApp message to Mom saying I will be late'."
            )

        recipient = match.group(1).strip()
        message = match.group(2).strip()

        approved = permission_manager.require_approval(
            action="Open WhatsApp Draft",
            description=f"Prepare WhatsApp message for {recipient}:\n\"{message}\"",
            category="send_message",
        )
        if not approved:
            return f"WhatsApp message draft for {recipient} was cancelled."

        # Safe official web deep-link fallback when phone digits are provided
        digits = re.sub(r"\D", "", recipient)
        if len(digits) >= 10:
            url = f"https://wa.me/{digits}?text={urllib.parse.quote(message)}"
            webbrowser.open(url)
            return (
                f"Opened WhatsApp Web draft for {recipient}. "
                "Please review and press Send yourself."
            )
        return (
            f"Draft prepared for {recipient}: \"{message}\". "
            "Open WhatsApp Web to paste and send (no auto-send performed)."
        )

    # ── Google Calendar ───────────────────────────────────────────────────────

    def _handle_calendar(self, user_input: str) -> str:
        try:
            events = self._calendar.get_upcoming_events(max_results=5)
            if not events:
                return (
                    "No upcoming Google Calendar events found "
                    "(or Google Calendar credentials are not configured yet)."
                )
            lines = [f"- {ev.get('summary', 'Event')} ({ev.get('start', '')})" for ev in events]
            return "Upcoming calendar events:\n" + "\n".join(lines)
        except Exception as exc:
            log.debug(f"Calendar unavailable: {exc}")
            return (
                "Google Calendar is not configured yet. "
                "Save your free OAuth credentials to config/google_credentials.json to enable it."
            )
