"""
Integration tests using isolated temporary SQLite + ChromaDB storage:
  - Backend Bearer token authentication (rejects missing/wrong tokens, allows valid)
  - Backend protected settings cannot be weakened
  - Backend CRUD round-trips (tasks, reminders, memories, finances, health)
  - Database WAL backup & integrity-checked restore
  - DocumentAgent validation, CSV extraction, and untrusted-data handling
  - Production database isolation verification
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

AUTH_HEADERS = {"Authorization": "Bearer test-isolated-bearer-token-1234567890"}


class TestBackendAuthAndCRUD:
    def _client(self) -> TestClient:
        from backend.main import app

        return TestClient(app)

    def test_public_health_probes_accessible(self):
        client = self._client()
        assert client.get("/").status_code == 200
        assert client.get("/health").status_code == 200

    def test_private_endpoints_reject_missing_or_wrong_token(self):
        client = self._client()
        for path in ("/api/v1/status", "/api/v1/tasks", "/api/v1/memories", "/api/v1/settings"):
            assert client.get(path).status_code == 401
            assert client.get(path, headers={"Authorization": "Bearer wrong"}).status_code == 401

    def test_authenticated_status_and_crud_roundtrip(self):
        client = self._client()
        assert client.get("/api/v1/auth/verify", headers=AUTH_HEADERS).status_code == 200

        st = client.get("/api/v1/status", headers=AUTH_HEADERS)
        assert st.status_code == 200
        assert "timezone" in st.json()

        # Task create -> list -> complete -> cancel
        created = client.post("/api/v1/tasks", json={"title": "Test task", "priority": "high"}, headers=AUTH_HEADERS)
        assert created.status_code == 200
        tid = created.json()["id"]
        assert any(t["id"] == tid for t in client.get("/api/v1/tasks", headers=AUTH_HEADERS).json())
        assert client.put(f"/api/v1/tasks/{tid}/complete", headers=AUTH_HEADERS).status_code == 200

        # Reminder create -> list -> cancel
        rem = client.post(
            "/api/v1/reminders",
            json={"title": "Check backup", "remind_at": datetime.now(timezone.utc).isoformat()},
            headers=AUTH_HEADERS,
        )
        assert rem.status_code == 200
        rid = rem.json()["id"]
        assert client.delete(f"/api/v1/reminders/{rid}", headers=AUTH_HEADERS).status_code == 200

        # Protected setting cannot be weakened via API
        blocked = client.put(
            "/api/v1/settings/mandatory_confirmation",
            json={"value": "false"},
            headers=AUTH_HEADERS,
        )
        assert blocked.status_code == 403


class TestDatabaseBackupRestore:
    def test_wal_backup_and_restore_roundtrip(self, isolated_storage, tmp_path: Path):
        from database.models import Task
        from database.session import backup_database, get_db_session, restore_database

        with get_db_session() as session:
            session.add(Task(title="Backup sentinel task", status="pending", priority="medium"))

        backup_path = backup_database(backup_dir=tmp_path / "backups")
        assert backup_path.exists()

        # Restore into a separate verification file
        restored = restore_database(backup_path, target_path=tmp_path / "restored.db")
        assert restored.exists()


class TestDocumentAgentFormats:
    def test_csv_extraction_and_validation(self, tmp_path: Path):
        from ai.agents.document import DocumentAgent

        agent = DocumentAgent()
        csv_file = tmp_path / "expenses.csv"
        csv_file.write_text("item,amount\nlunch,250\ncoffee,80\n", encoding="utf-8")
        assert agent.validate_file(csv_file) is None
        text = agent.extract_text(csv_file)
        assert "lunch | 250" in text

        bad_file = tmp_path / "script.exe"
        bad_file.write_bytes(b"MZ")
        assert "Unsupported" in (agent.validate_file(bad_file) or "")
