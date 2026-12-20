"""
JARVIS — Long-Term Memory System (ChromaDB + SQLite)
════════════════════════════════════════════════════

Implements a dual-store memory architecture:
  1. ChromaDB → vector-based semantic similarity search
  2. SQLite   → structured metadata, recall counts, importance scores

Memory Types:
  - preference   → User likes/dislikes, habits, personal preferences
  - fact         → Objective personal facts (name, age, job, etc.)
  - episodic     → Conversation events and past interactions
  - long_term    → Synthesized important knowledge
  - short_term   → Transient context (cleared at session end)

Usage::

    from ai.memory.store import memory_store

    # Store a memory
    memory_store.remember("user_name", "Tony Stark", memory_type="fact", importance=0.9)

    # Retrieve by semantic search
    results = memory_store.recall("what is my name")

    # Get conversation history
    history = memory_store.get_conversation_history(session_id="abc123")
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from config.constants import CHROMA_DIR
from config.settings import settings
from core.logger import get_logger
from database.models import Conversation, Memory
from database.session import get_db_session

log = get_logger(__name__)

# ── Constants ─────────────────────────────────────────────────────────────────
_COLLECTION_MEMORIES = "jarvis_memories"
_COLLECTION_CONVERSATIONS = "jarvis_conversations"
_DEFAULT_TOP_K = 5


class MemoryStore:
    """
    Dual-layer long-term memory using ChromaDB (vectors) + SQLite (metadata).

    - Stores, retrieves, ranks, and compresses memories.
    - Backed by sentence-transformers for offline embedding.
    """

    def __init__(self) -> None:
        self._client = None
        self._mem_collection = None
        self._conv_collection = None
        self._embedder = None
        self._initialized = False

    # ── Initialization ────────────────────────────────────────────────────────

    def _ensure_initialized(self) -> None:
        if self._initialized:
            return

        try:
            import chromadb  # type: ignore
            from chromadb.config import Settings as ChromaSettings  # type: ignore

            CHROMA_DIR.mkdir(parents=True, exist_ok=True)
            self._client = chromadb.PersistentClient(
                path=str(CHROMA_DIR),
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
            log.success(f"MemoryStore initialized — ChromaDB at {CHROMA_DIR}")

        except ImportError:
            log.warning("ChromaDB not installed — memory will use SQLite-only mode")
            self._initialized = True  # Proceed without vector store

    def _get_embedder(self):
        if self._embedder is not None:
            return self._embedder
        try:
            from sentence_transformers import SentenceTransformer  # type: ignore
            from config.constants import EMBEDDINGS_MODELS_DIR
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

    # ── Core Memory Operations ─────────────────────────────────────────────────

    def remember(
        self,
        key: str,
        content: str,
        memory_type: str = "long_term",
        importance: float = 0.5,
        user_id: Optional[int] = None,
    ) -> str:
        """
        Store a new memory in both ChromaDB (semantic) and SQLite (structured).

        Returns:
            The document ID of the stored memory.
        """
        self._ensure_initialized()
        doc_id = str(uuid.uuid4())

        # 1. Store in SQLite
        with get_db_session() as session:
            # Check if key already exists and update
            existing = (
                session.query(Memory)
                .filter_by(key=key, user_id=user_id, is_active=True)
                .first()
            )
            if existing:
                existing.content = content
                existing.importance_score = importance
                existing.updated_at = datetime.now(timezone.utc)
                doc_id = existing.chroma_doc_id or doc_id
                log.debug(f"Memory updated: '{key}'")
            else:
                mem = Memory(
                    user_id=user_id,
                    memory_type=memory_type,
                    key=key,
                    content=content,
                    importance_score=importance,
                    chroma_doc_id=doc_id,
                )
                session.add(mem)
                log.debug(f"Memory stored: '{key}' [{memory_type}]")

        # 2. Store in ChromaDB if available
        if self._mem_collection is not None:
            embedding = self._embed(f"{key}: {content}")
            metadata = {
                "key": key,
                "memory_type": memory_type,
                "importance": importance,
                "user_id": str(user_id or 0),
            }
            try:
                self._mem_collection.upsert(
                    ids=[doc_id],
                    documents=[f"{key}: {content}"],
                    metadatas=[metadata],
                    embeddings=[embedding] if embedding else None,
                )
            except Exception as exc:
                log.warning(f"ChromaDB upsert failed: {exc}")

        return doc_id

    def recall(
        self,
        query: str,
        top_k: int = _DEFAULT_TOP_K,
        memory_type: Optional[str] = None,
        user_id: Optional[int] = None,
    ) -> list[dict[str, Any]]:
        """
        Retrieve the most semantically relevant memories for a query.

        Returns:
            List of memory dicts with content, key, type, and importance.
        """
        self._ensure_initialized()

        if self._mem_collection is not None:
            return self._recall_chroma(query, top_k, memory_type, user_id)

        # Fallback: SQLite keyword search
        return self._recall_sqlite(query, top_k, memory_type, user_id)

    def _recall_chroma(
        self,
        query: str,
        top_k: int,
        memory_type: Optional[str],
        user_id: Optional[int],
    ) -> list[dict[str, Any]]:
        """Vector similarity search via ChromaDB."""
        embedding = self._embed(query)
        where_filter: dict = {}

        if memory_type:
            where_filter["memory_type"] = memory_type
        if user_id is not None:
            where_filter["user_id"] = str(user_id)

        try:
            kwargs: dict = {
                "n_results": top_k,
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
            log.warning(f"ChromaDB recall failed: {exc}, falling back to SQLite")
            return self._recall_sqlite(query, top_k, memory_type, user_id)

    def _recall_sqlite(
        self,
        query: str,
        top_k: int,
        memory_type: Optional[str],
        user_id: Optional[int],
    ) -> list[dict[str, Any]]:
        """Keyword fallback search in SQLite."""
        with get_db_session() as session:
            q = session.query(Memory).filter(
                Memory.is_active == True,
                Memory.content.contains(query),
            )
            if memory_type:
                q = q.filter(Memory.memory_type == memory_type)
            if user_id is not None:
                q = q.filter(Memory.user_id == user_id)
            rows = q.order_by(Memory.importance_score.desc()).limit(top_k).all()
            return [{"content": r.content, "key": r.key, "memory_type": r.memory_type, "importance": r.importance_score} for r in rows]

    def _update_recall_counts(self, keys: list[str]) -> None:
        """Increment recall counter in SQLite for retrieved memories."""
        if not keys:
            return
        try:
            with get_db_session() as session:
                for key in keys:
                    mem = session.query(Memory).filter_by(key=key).first()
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
        """Persist a conversation turn to SQLite and ChromaDB."""
        # SQLite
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

        # ChromaDB (for semantic conversation search)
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

    def get_conversation_history(
        self,
        session_id: str,
        limit: int = 20,
    ) -> list[dict[str, str]]:
        """Return recent conversation history as list of {role, content} dicts."""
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
        """Semantic search through past conversation content."""
        self._ensure_initialized()
        if self._conv_collection is None:
            return []

        embedding = self._embed(query)
        try:
            kwargs: dict = {
                "n_results": top_k,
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
                for doc, meta in zip(
                    results["documents"][0], results["metadatas"][0]
                )
            ]
        except Exception as exc:
            log.warning(f"Conversation search error: {exc}")
            return []

    def compress_memories(self, user_id: Optional[int] = None) -> int:
        """
        Remove low-importance, rarely-recalled memories to free space.
        Returns number of records deleted.
        """
        with get_db_session() as session:
            query = session.query(Memory).filter(
                Memory.importance_score < 0.2,
                Memory.recall_count == 0,
                Memory.is_active == True,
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

            count = len(rows)
            if count:
                log.info(f"Memory compression: removed {count} low-importance memories")
            return count

    def get_stats(self) -> dict[str, Any]:
        """Return memory system statistics."""
        with get_db_session() as session:
            total = session.query(Memory).filter(Memory.is_active == True).count()
            by_type = {}
            for mem_type in ["preference", "fact", "episodic", "long_term", "short_term"]:
                by_type[mem_type] = session.query(Memory).filter(
                    Memory.memory_type == mem_type, Memory.is_active == True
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
