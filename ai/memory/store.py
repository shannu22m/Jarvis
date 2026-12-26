"""
JARVIS — Long-Term Memory System (ChromaDB + SQLite)
════════════════════════════════════════════════════

Dual-store memory architecture:
  1. ChromaDB → vector-based semantic similarity search
  2. SQLite   → structured metadata, recall counts, importance scores, fallback

Supports:
  - Short-term conversation history & semantic search
  - Long-term memories with duplicate detection (key + content update)
  - Editing, deleting (with confirmation option), exporting JSON
  - Configurable retention pruning
  - Complete test-directory isolation via `_persist_dir`
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import or_

from config.constants import CHROMA_DIR, EMBEDDINGS_MODELS_DIR
from config.settings import settings
from core.logger import get_logger
from database.models import Conversation, Memory
from database.session import get_db_session

log = get_logger(__name__)

_COLLECTION_MEMORIES = "jarvis_memories"
_COLLECTION_CONVERSATIONS = "jarvis_conversations"
_DEFAULT_TOP_K = 5


class MemoryStore:
    """Dual-layer memory using ChromaDB (vectors) + SQLite (metadata/fallback)."""

    def __init__(self, persist_dir: Optional[Path] = None) -> None:
        self._client = None
        self._mem_collection = None
        self._conv_collection = None
        self._embedder = None
        self._initialized = False
        self._persist_dir: Optional[Path] = persist_dir

    def _active_dir(self) -> Path:
        return self._persist_dir or CHROMA_DIR

    def _ensure_initialized(self) -> None:
        if self._initialized:
            return
        try:
            import chromadb  # type: ignore
            from chromadb.config import Settings as ChromaSettings  # type: ignore

            target_dir = self._active_dir()
            target_dir.mkdir(parents=True, exist_ok=True)
            self._client = chromadb.PersistentClient(
                path=str(target_dir),
                settings=ChromaSettings(anonymized_telemetry=False),
            )
            self._mem_collection = self._client.get_or_create_collection(
                name=_COLLECTION_MEMORIES,
                metadata={"hnsw:space": "cosine"},
            )
            self._conv_collection = self._client.get_or_create_collection(
                name=_COLLECTION_CONVERSATIONS,
                metadata={"hnsw:space": "cosine"},
            )
            self._initialized = True
            log.success(f"MemoryStore initialized — ChromaDB at {target_dir}")
        except ImportError:
            log.warning("ChromaDB not installed — memory will use SQLite-only mode")
            self._initialized = True
        except Exception as exc:
            log.warning(f"ChromaDB init failed ({exc}) — using SQLite-only mode")
            self._initialized = True

    def _get_embedder(self):
        if self._embedder is not None:
            return self._embedder
        try:
            from sentence_transformers import SentenceTransformer  # type: ignore

            EMBEDDINGS_MODELS_DIR.mkdir(parents=True, exist_ok=True)
            self._embedder = SentenceTransformer(
                settings.embedding_model,
                cache_folder=str(EMBEDDINGS_MODELS_DIR),
            )
            log.success(f"Embedding model loaded: {settings.embedding_model}")
            return self._embedder
        except Exception as exc:
            log.warning(f"Embedding model unavailable: {exc}")
            return None

    def _embed(self, text: str) -> Optional[list[float]]:
        embedder = self._get_embedder()
        if embedder is None:
            return None
        return embedder.encode(text).tolist()

    # ── Core Memory CRUD ──────────────────────────────────────────────────────

    def remember(
        self,
        key: str,
        content: str,
        memory_type: str = "long_term",
        importance: float = 0.5,
        user_id: Optional[int] = None,
    ) -> str:
        """Store or deduplicate-update a memory in SQLite and ChromaDB."""
        self._ensure_initialized()
        clean_key = (key or "").strip()
        clean_content = (content or "").strip()
        if not clean_key or not clean_content:
            raise ValueError("Memory key and content must be non-empty.")

        doc_id = str(uuid.uuid4())
        with get_db_session() as session:
            existing = (
                session.query(Memory)
                .filter_by(key=clean_key, user_id=user_id, is_active=True)
                .first()
            )
            if not existing:
                # Duplicate content detection across keys
                existing = (
                    session.query(Memory)
                    .filter_by(content=clean_content, user_id=user_id, is_active=True)
                    .first()
                )
            if existing:
                existing.content = clean_content
                existing.importance_score = max(existing.importance_score, importance)
                existing.memory_type = memory_type
                existing.updated_at = datetime.now(timezone.utc)
                doc_id = existing.chroma_doc_id or doc_id
                existing.chroma_doc_id = doc_id
                log.debug(f"Memory updated (deduplicated): '{clean_key}'")
            else:
                mem = Memory(
                    user_id=user_id,
                    memory_type=memory_type,
                    key=clean_key,
                    content=clean_content,
                    importance_score=importance,
                    chroma_doc_id=doc_id,
                )
                session.add(mem)
                log.debug(f"Memory stored: '{clean_key}' [{memory_type}]")

        if self._mem_collection is not None:
            embedding = self._embed(f"{clean_key}: {clean_content}")
            metadata = {
                "key": clean_key,
                "memory_type": memory_type,
                "importance": importance,
                "user_id": str(user_id or 0),
            }
            try:
                self._mem_collection.upsert(
                    ids=[doc_id],
                    documents=[f"{clean_key}: {clean_content}"],
                    metadatas=[metadata],
                    embeddings=[embedding] if embedding else None,
                )
            except Exception as exc:
                log.warning(f"ChromaDB upsert failed: {exc}")

        return doc_id

    def update_memory(
        self,
        memory_id: int,
        content: str,
        importance: Optional[float] = None,
    ) -> bool:
        """Edit an existing active memory by SQLite ID."""
        self._ensure_initialized()
        clean_content = (content or "").strip()
        if not clean_content:
            return False
        doc_id = None
        key = ""
        mtype = "long_term"
        uid = 0
        imp = 0.5
        with get_db_session() as session:
            row = session.query(Memory).filter_by(id=memory_id, is_active=True).first()
            if not row:
                return False
            row.content = clean_content
            if importance is not None:
                row.importance_score = max(0.0, min(1.0, float(importance)))
            row.updated_at = datetime.now(timezone.utc)
            doc_id = row.chroma_doc_id
            key = row.key
            mtype = row.memory_type
            uid = row.user_id or 0
            imp = row.importance_score

        if doc_id and self._mem_collection is not None:
            try:
                emb = self._embed(f"{key}: {clean_content}")
                self._mem_collection.upsert(
                    ids=[doc_id],
                    documents=[f"{key}: {clean_content}"],
                    metadatas=[{"key": key, "memory_type": mtype, "importance": imp, "user_id": str(uid)}],
                    embeddings=[emb] if emb else None,
                )
            except Exception as exc:
                log.debug(f"ChromaDB update skipped: {exc}")
        return True

    def delete_memory(self, memory_id: int) -> bool:
        """Soft-delete a memory record and remove its vector from ChromaDB."""
        self._ensure_initialized()
        doc_id = None
        with get_db_session() as session:
            row = session.query(Memory).filter_by(id=memory_id, is_active=True).first()
            if not row:
                return False
            row.is_active = False
            doc_id = row.chroma_doc_id

        if doc_id and self._mem_collection is not None:
            try:
                self._mem_collection.delete(ids=[doc_id])
            except Exception as exc:
                log.debug(f"ChromaDB delete skipped: {exc}")
        return True

    def export_memories(self, output_path: Optional[Path] = None, user_id: Optional[int] = None) -> list[dict[str, Any]]:
        """Export active memories as structured dicts (and optionally write JSON)."""
        with get_db_session() as session:
            q = session.query(Memory).filter_by(is_active=True)
            if user_id is not None:
                q = q.filter(Memory.user_id == user_id)
            rows = q.order_by(Memory.importance_score.desc()).all()
            payload = [r.to_dict() for r in rows]

        if output_path is not None:
            dest = Path(output_path)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
        return payload

    def prune_expired_memories(self, retention_days: Optional[int] = None) -> int:
        """Soft-delete short-term/low-importance memories older than retention_days."""
        days = retention_days if retention_days is not None else settings.memory_retention_days
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        removed = 0
        with get_db_session() as session:
            rows = (
                session.query(Memory)
                .filter(
                    Memory.is_active == True,  # noqa: E712
                    Memory.memory_type == "short_term",
                    Memory.created_at < cutoff,
                )
                .all()
            )
            for row in rows:
                row.is_active = False
                removed += 1
        return removed

    # ── Recall ────────────────────────────────────────────────────────────────

    def recall(
        self,
        query: str,
        top_k: int = _DEFAULT_TOP_K,
        memory_type: Optional[str] = None,
        user_id: Optional[int] = None,
    ) -> list[dict[str, Any]]:
        self._ensure_initialized()
        if self._mem_collection is not None:
            try:
                if self._mem_collection.count() > 0:
                    return self._recall_chroma(query, top_k, memory_type, user_id)
            except Exception:
                pass
        return self._recall_sqlite(query, top_k, memory_type, user_id)

    def _recall_chroma(
        self,
        query: str,
        top_k: int,
        memory_type: Optional[str],
        user_id: Optional[int],
    ) -> list[dict[str, Any]]:
        embedding = self._embed(query)
        where_filter: dict[str, Any] = {}
        if memory_type:
            where_filter["memory_type"] = memory_type
        if user_id is not None:
            where_filter["user_id"] = str(user_id)

        try:
            count = self._mem_collection.count()
            kwargs: dict[str, Any] = {
                "n_results": min(top_k, max(count, 1)),
                "include": ["documents", "metadatas", "distances"],
            }
            if embedding:
                kwargs["query_embeddings"] = [embedding]
            else:
                kwargs["query_texts"] = [query]
            if where_filter:
                kwargs["where"] = where_filter

            results = self._mem_collection.query(**kwargs)
            memories = []
            for i, doc in enumerate(results["documents"][0]):
                meta = results["metadatas"][0][i]
                memories.append({
                    "content": doc,
                    "key": meta.get("key", ""),
                    "memory_type": meta.get("memory_type", ""),
                    "importance": meta.get("importance", 0.5),
                    "distance": results["distances"][0][i],
                })
            self._update_recall_counts([m["key"] for m in memories])
            return memories
        except Exception as exc:
            log.warning(f"ChromaDB recall failed ({exc}), falling back to SQLite")
            return self._recall_sqlite(query, top_k, memory_type, user_id)

    def _recall_sqlite(
        self,
        query: str,
        top_k: int,
        memory_type: Optional[str],
        user_id: Optional[int],
    ) -> list[dict[str, Any]]:
        """Tokenized keyword fallback search in SQLite."""
        tokens = [t for t in (query or "").lower().split() if len(t) >= 2]
        with get_db_session() as session:
            q = session.query(Memory).filter(Memory.is_active == True)  # noqa: E712
            if tokens:
                clauses = []
                for tok in tokens[:8]:
                    clauses.append(Memory.content.ilike(f"%{tok}%"))
                    clauses.append(Memory.key.ilike(f"%{tok}%"))
                q = q.filter(or_(*clauses))
            if memory_type:
                q = q.filter(Memory.memory_type == memory_type)
            if user_id is not None:
                q = q.filter(or_(Memory.user_id == user_id, Memory.user_id == None))  # noqa: E711
            rows = q.order_by(Memory.importance_score.desc()).limit(top_k).all()
            return [
                {
                    "id": r.id,
                    "content": r.content,
                    "key": r.key,
                    "memory_type": r.memory_type,
                    "importance": r.importance_score,
                }
                for r in rows
            ]

    def _update_recall_counts(self, keys: list[str]) -> None:
        if not keys:
            return
        try:
            with get_db_session() as session:
                for key in keys:
                    mem = session.query(Memory).filter_by(key=key, is_active=True).first()
                    if mem:
                        mem.recall_count += 1
                        mem.last_recalled_at = datetime.now(timezone.utc)
        except Exception as exc:
            log.debug(f"Recall count update skipped: {exc}")

    # ── Conversation Memory ───────────────────────────────────────────────────

    def add_conversation_turn(
        self,
        session_id: str,
        role: str,
        content: str,
        user_id: Optional[int] = None,
        intent: Optional[str] = None,
        agent: Optional[str] = None,
    ) -> None:
        self._ensure_initialized()
        with get_db_session() as session:
            conv = Conversation(
                user_id=user_id,
                session_id=session_id,
                role=role,
                content=content,
                intent=intent,
                handled_by_agent=agent,
            )
            session.add(conv)

        if self._conv_collection is not None:
            doc_id = str(uuid.uuid4())
            embedding = self._embed(content)
            try:
                self._conv_collection.add(
                    ids=[doc_id],
                    documents=[content],
                    metadatas=[{
                        "session_id": session_id,
                        "role": role,
                        "user_id": str(user_id or 0),
                        "intent": intent or "",
                        "agent": agent or "",
                    }],
                    embeddings=[embedding] if embedding else None,
                )
            except Exception as exc:
                log.debug(f"Conv ChromaDB add failed: {exc}")

    def get_conversation_history(self, session_id: str, limit: int = 20) -> list[dict[str, str]]:
        with get_db_session() as session:
            rows = (
                session.query(Conversation)
                .filter_by(session_id=session_id)
                .order_by(Conversation.created_at.asc())
                .limit(limit)
                .all()
            )
            return [{"role": r.role, "content": r.content} for r in rows]

    def search_conversations(
        self,
        query: str,
        top_k: int = 5,
        user_id: Optional[int] = None,
    ) -> list[dict[str, Any]]:
        self._ensure_initialized()
        if self._conv_collection is None:
            return []
        embedding = self._embed(query)
        try:
            count = self._conv_collection.count()
            if count == 0:
                return []
            kwargs: dict[str, Any] = {
                "n_results": min(top_k, count),
                "include": ["documents", "metadatas"],
            }
            if embedding:
                kwargs["query_embeddings"] = [embedding]
            else:
                kwargs["query_texts"] = [query]
            if user_id is not None:
                kwargs["where"] = {"user_id": str(user_id)}
            results = self._conv_collection.query(**kwargs)
            return [
                {
                    "content": doc,
                    "session_id": meta.get("session_id", ""),
                    "role": meta.get("role", ""),
                    "agent": meta.get("agent", ""),
                }
                for doc, meta in zip(results["documents"][0], results["metadatas"][0])
            ]
        except Exception as exc:
            log.warning(f"Conversation search error: {exc}")
            return []

    def compress_memories(self, user_id: Optional[int] = None) -> int:
        with get_db_session() as session:
            query = session.query(Memory).filter(
                Memory.importance_score < 0.2,
                Memory.recall_count == 0,
                Memory.is_active == True,  # noqa: E712
            )
            if user_id is not None:
                query = query.filter(Memory.user_id == user_id)
            rows = query.all()
            for row in rows:
                row.is_active = False
                if row.chroma_doc_id and self._mem_collection:
                    try:
                        self._mem_collection.delete(ids=[row.chroma_doc_id])
                    except Exception:
                        pass
            return len(rows)

    def get_stats(self) -> dict[str, Any]:
        with get_db_session() as session:
            total = session.query(Memory).filter(Memory.is_active == True).count()  # noqa: E712
            by_type = {}
            for mem_type in ["preference", "fact", "episodic", "long_term", "short_term"]:
                by_type[mem_type] = session.query(Memory).filter(
                    Memory.memory_type == mem_type, Memory.is_active == True  # noqa: E712
                ).count()
            conv_count = session.query(Conversation).count()

        chroma_count = 0
        if self._mem_collection is not None:
            try:
                chroma_count = self._mem_collection.count()
            except Exception:
                pass

        return {
            "total_memories": total,
            "by_type": by_type,
            "total_conversations": conv_count,
            "chroma_vectors": chroma_count,
        }


# ── Global Singleton ──────────────────────────────────────────────────────────
memory_store = MemoryStore()
