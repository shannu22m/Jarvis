# JARVIS — Database & Memory Design

## Structured Store: SQLite (WAL Mode)
Location: `data/database/jarvis.db` (configured via `SQLITE_PATH`).
Engine configuration (`database/session.py`):
- `PRAGMA journal_mode=WAL`
- `PRAGMA synchronous=NORMAL`
- `PRAGMA foreign_keys=ON`
- `PRAGMA busy_timeout=5000`

Tables defined in `database/models.py`:
1. `users` — Local user profile (seeded with `username='admin'`, `full_name=USER_NAME`).
2. `settings` — Runtime settings persisted by category/key.
3. `conversations` — Session turns with `role`, `content`, `intent`, and `handled_by_agent`.
4. `memories` — Structured long-term memory records (`memory_type`, `key`, `content`, `importance_score`, `is_active`).
5. `tasks` — Pending/completed tasks with priority, category, and due dates.
6. `reminders` — Scheduled reminders (stored in UTC, displayed in local TZ) polled by APScheduler (QTimer fallback).
7. `finances` — Local income/expense entries (no banking automation).
8. `health_logs` — Sensitive local health/vital/medication logs.
9. `activities` — Audit log of system and permission decisions (PII-redacted).

## Vector Store: ChromaDB (Local)
Location: `data/memory/` (configured via `CHROMA_PERSIST_DIR`).
Embeddings: `all-MiniLM-L6-v2` (offline via `sentence-transformers`, cached under `models/embeddings/`).
Collections:
- `jarvis_memories` — Semantic retrieval for user preferences, facts, and long-term knowledge.
- `jarvis_conversations` — Semantic conversation recall.
- `jarvis_documents` — Chunked local document RAG index (800-char chunks, 120-char overlap).
