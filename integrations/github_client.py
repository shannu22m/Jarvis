"""
JARVIS — GitHub Integration
═══════════════════════════

Provides GitHub API access for repository info, notifications,
issues, and pull requests. Requires a personal access token.
"""

from __future__ import annotations

from typing import Any, Optional

import requests

from config.settings import settings
from core.logger import get_logger

log = get_logger(__name__)

_BASE_URL = "https://api.github.com"


class GitHubClient:
    """GitHub REST API v3 client."""

    def __init__(self, token: Optional[str] = None) -> None:
        self.token = token or settings.github_token

    @property
    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"token {self.token}",
            "Accept": "application/vnd.github+json",
        }

    def _request(self, path: str) -> dict[str, Any]:
        if not self.token:
            return {"error": "GitHub token not configured. Add GITHUB_TOKEN to .env"}
        try:
            r = requests.get(f"{_BASE_URL}{path}", headers=self._headers, timeout=10)
            r.raise_for_status()
            return r.json()
        except requests.RequestException as exc:
            log.error(f"GitHub API error: {exc}")
            return {"error": str(exc)}

    def get_user(self) -> dict[str, Any]:
        """Get authenticated user profile."""
        return self._request("/user")

    def get_notifications(self, limit: int = 5) -> list[dict[str, Any]]:
        """Get unread GitHub notifications."""
        result = self._request("/notifications")
        if isinstance(result, list):
            return result[:limit]
        return []

    def get_repos(self, limit: int = 10) -> list[dict[str, Any]]:
        """List user repositories."""
        result = self._request("/user/repos?sort=updated&per_page=10")
        if isinstance(result, list):
            return [{"name": r["name"], "stars": r["stargazers_count"], "language": r.get("language")} for r in result[:limit]]
        return []

    def format_notifications(self) -> str:
        """Get human-readable GitHub notification summary."""
        notifs = self.get_notifications()
        if not notifs:
            return "No unread GitHub notifications."
        items = [f"- [{n['subject']['type']}] {n['subject']['title']}" for n in notifs[:5]]
        return f"You have {len(notifs)} GitHub notifications:\n" + "\n".join(items)


# ── Singleton ─────────────────────────────────────────────────────────────────
github_client = GitHubClient()
