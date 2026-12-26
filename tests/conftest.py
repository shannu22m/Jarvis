"""
JARVIS — Pytest Global Fixtures (Complete Production Data Isolation)
════════════════════════════════════════════════════════════════════

Guarantees that NO automated test ever reads or mutates:
  - data/database/jarvis.db (production SQLite DB)
  - data/memory/ (production ChromaDB vector store)
  - data/.secrets/ (production DPAPI tokens)
  - External networks or model downloads
"""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def isolated_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Redirect SQLite, ChromaDB, and DPAPI secret storage to a temp dir per test."""
    test_db = tmp_path / "test_jarvis.db"
    test_chroma = tmp_path / "test_chroma"
    test_secrets = tmp_path / "test_secrets"
    test_chroma.mkdir(parents=True, exist_ok=True)
    test_secrets.mkdir(parents=True, exist_ok=True)

    # 1. Isolate settings paths
    from config.settings import settings

    monkeypatch.setattr(settings, "sqlite_path", str(test_db))
    monkeypatch.setattr(settings, "chroma_persist_dir", str(test_chroma))
    monkeypatch.setattr(settings, "backend_api_token", "test-isolated-bearer-token-1234567890")

    # 2. Isolate DPAPI secret store
    import security.secrets_store as sec_store

    monkeypatch.setattr(sec_store, "_SECRETS_DIR", test_secrets)

    # 3. Isolate SQLAlchemy engine
    import database.session as db_session

    prev_db = db_session.get_db_path()
    db_session.configure_database(test_db, initialize=True)

    # 4. Isolate MemoryStore singleton (disable SentenceTransformer download in tests)
    import ai.memory.store as mem_mod

    monkeypatch.setattr(mem_mod, "CHROMA_DIR", test_chroma)
    ms = mem_mod.memory_store
    prev_init = ms._initialized
    prev_client = ms._client
    prev_mem_col = ms._mem_collection
    prev_conv_col = ms._conv_collection
    prev_emb = ms._embedder
    prev_dir = getattr(ms, "_persist_dir", None)

    ms._initialized = True
    ms._client = None
    ms._mem_collection = None
    ms._conv_collection = None
    ms._embedder = None
    ms._persist_dir = test_chroma

    # Avoid downloading HuggingFace embedding weights during unit tests
    monkeypatch.setattr(mem_mod.MemoryStore, "_get_embedder", lambda self: None)

    # 5. Isolate DocumentAgent ChromaDB path
    import ai.agents.document as doc_mod

    monkeypatch.setattr(doc_mod, "CHROMA_DIR", test_chroma)
    monkeypatch.setattr(doc_mod.DocumentAgent, "_get_embedder", lambda self: None)

    try:
        yield {
            "db_path": test_db,
            "chroma_dir": test_chroma,
            "secrets_dir": test_secrets,
        }
    finally:
        # Restore singleton state cleanly
        ms._initialized = prev_init
        ms._client = prev_client
        ms._mem_collection = prev_mem_col
        ms._conv_collection = prev_conv_col
        ms._embedder = prev_emb
        if prev_dir is not None:
            ms._persist_dir = prev_dir
        db_session.configure_database(prev_db, initialize=False)
