"""
JARVIS — Document Intelligence Agent (Local RAG + OCR)
══════════════════════════════════════════════════════

Supports:
  - PDF text extraction (PyMuPDF / fitz)
  - Word document extraction (python-docx)
  - Plain text & Markdown files
  - Image OCR (pytesseract / optional PaddleOCR fallback)
  - Local RAG chunking & semantic indexing via ChromaDB + Sentence Transformers
  - Document summarization, Q&A, semantic search, and comparison
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Optional

from ai.llm.client import llm
from config.constants import CHROMA_DIR, EMBEDDINGS_MODELS_DIR
from config.settings import settings
from core.logger import get_logger

log = get_logger(__name__)

_DOC_SYSTEM = (
    "You are the JARVIS Document Intelligence Agent. Analyze, summarize, compare, "
    "and answer questions strictly based on the provided document excerpts. "
    "Cite the document name when available."
)
_DOC_COLLECTION = "jarvis_documents"
_CHUNK_SIZE = 800
_CHUNK_OVERLAP = 120


def chunk_text(text: str, chunk_size: int = _CHUNK_SIZE, overlap: int = _CHUNK_OVERLAP) -> list[str]:
    """Split text into overlapping character chunks preserving word boundaries."""
    cleaned = " ".join((text or "").split())
    if not cleaned:
        return []
    if len(cleaned) <= chunk_size:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    while start < len(cleaned):
        end = min(start + chunk_size, len(cleaned))
        if end < len(cleaned):
            space_idx = cleaned.rfind(" ", start, end)
            if space_idx > start + chunk_size // 2:
                end = space_idx
        chunks.append(cleaned[start:end].strip())
        if end >= len(cleaned):
            break
        start = max(end - overlap, start + 1)
    return [c for c in chunks if c]


class DocumentAgent:
    """Local document analysis with RAG indexing and multi-format extraction."""

    def __init__(self) -> None:
        self._current_doc_text: Optional[str] = None
        self._current_doc_name: Optional[str] = None
        self._collection = None
        self._embedder = None

    def process(
        self,
        user_input: str,
        file_path: Optional[str] = None,
        memory_context: str = "",
    ) -> str:
        text_lower = user_input.lower()

        if file_path:
            return self.ingest_and_handle(file_path, user_input)

        if any(w in text_lower for w in ("search my doc", "search doc", "knowledge base", "find in doc")):
            hits = self.semantic_search(user_input, top_k=4)
            if not hits:
                return "No matching passages found in your local document knowledge base."
            context = "\n\n".join(f"[{h['source']}] {h['text']}" for h in hits)
            return llm.chat(
                prompt=f"Answer the user query using these document passages:\n\n{context}\n\nQuery: {user_input}",
                system=_DOC_SYSTEM,
            )

        if any(w in text_lower for w in ("summarize", "summary", "what is this about")):
            if self._current_doc_text:
                return self._summarize(self._current_doc_text, self._current_doc_name or "document")
            return "Please upload or select a document first, or pass its file path."

        if self._current_doc_text:
            return self._answer_question(user_input, self._current_doc_text, self._current_doc_name or "document")

        hits = self.semantic_search(user_input, top_k=3)
        if hits:
            context = "\n\n".join(f"[{h['source']}] {h['text']}" for h in hits)
            return llm.chat(
                prompt=f"Using these indexed excerpts:\n\n{context}\n\nQuestion: {user_input}",
                system=_DOC_SYSTEM,
            )

        system = _DOC_SYSTEM + (f"\n\nUSER CONTEXT:\n{memory_context}" if memory_context else "")
        return llm.chat(prompt=user_input, system=system)

    # ── Ingestion & Extraction ────────────────────────────────────────────────

    def ingest_and_handle(self, file_path: str | Path, query: str = "") -> str:
        path = Path(file_path)
        if not path.exists():
            return f"File not found: {path}"

        text = self.extract_text(path)
        if not text.strip():
            return f"Could not extract readable text from '{path.name}'."

        self._current_doc_text = text
        self._current_doc_name = path.name
        indexed_count = self.index_document(path.name, text)

        if query and any(w in query.lower() for w in ("summarize", "summary", "overview")):
            summary = self._summarize(text, path.name)
            return f"{summary}\n\n(Indexed {indexed_count} chunks locally.)"
        if query:
            answer = self._answer_question(query, text, path.name)
            return answer
        return f"Loaded '{path.name}' ({len(text)} chars, {indexed_count} chunks indexed)."

    def extract_text(self, path: Path) -> str:
        """Extract text from PDF, DOCX, TXT/MD, or image files."""
        suffix = path.suffix.lower()
        if suffix == ".pdf":
            return self._extract_pdf(path)
        if suffix == ".docx":
            return self._extract_docx(path)
        if suffix in (".txt", ".md", ".csv", ".json", ".py"):
            return path.read_text(encoding="utf-8", errors="replace")
        if suffix in (".png", ".jpg", ".jpeg", ".bmp", ".tiff", ".webp"):
            return self._extract_ocr(path)
        return path.read_text(encoding="utf-8", errors="replace")

    @staticmethod
    def _extract_pdf(path: Path) -> str:
        try:
            import fitz  # PyMuPDF

            parts: list[str] = []
            with fitz.open(str(path)) as doc:
                for page in doc:
                    parts.append(page.get_text())
            return "\n".join(parts)
        except ImportError:
            log.warning("PyMuPDF not installed — trying pdfplumber")
        try:
            import pdfplumber  # type: ignore

            with pdfplumber.open(str(path)) as pdf:
                return "\n".join(p.extract_text() or "" for p in pdf.pages)
        except ImportError as exc:
            raise RuntimeError("Install PyMuPDF (pip install PyMuPDF) to read PDFs.") from exc

    @staticmethod
    def _extract_docx(path: Path) -> str:
        try:
            import docx  # type: ignore

            document = docx.Document(str(path))
            return "\n".join(p.text for p in document.paragraphs if p.text.strip())
        except ImportError as exc:
            raise RuntimeError("Install python-docx (pip install python-docx) to read DOCX files.") from exc

    @staticmethod
    def _extract_ocr(path: Path) -> str:
        try:
            import pytesseract  # type: ignore
            from PIL import Image  # type: ignore

            return pytesseract.image_to_string(Image.open(str(path)))
        except ImportError:
            log.warning("pytesseract not installed — trying PaddleOCR")
        try:
            from paddleocr import PaddleOCR  # type: ignore

            ocr = PaddleOCR(use_angle_cls=True, lang="en", show_log=False)
            result = ocr.ocr(str(path), cls=True)
            lines = [line[1][0] for page in (result or []) for line in (page or [])]
            return "\n".join(lines)
        except ImportError:
            return ""

    # ── Local RAG Vector Store (ChromaDB) ─────────────────────────────────────

    def _get_collection(self):
        if self._collection is not None:
            return self._collection
        try:
            import chromadb  # type: ignore
            from chromadb.config import Settings as ChromaSettings  # type: ignore

            CHROMA_DIR.mkdir(parents=True, exist_ok=True)
            client = chromadb.PersistentClient(
                path=str(CHROMA_DIR),
                settings=ChromaSettings(anonymized_telemetry=False),
            )
            self._collection = client.get_or_create_collection(
                name=_DOC_COLLECTION,
                metadata={"hnsw:space": "cosine"},
            )
            return self._collection
        except Exception as exc:
            log.warning(f"Document RAG ChromaDB unavailable: {exc}")
            return None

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
            return self._embedder
        except Exception as exc:
            log.debug(f"Document RAG embedder unavailable: {exc}")
            return None

    def index_document(self, source_name: str, text: str) -> int:
        """Chunk and store document text in local ChromaDB."""
        chunks = chunk_text(text)
        if not chunks:
            return 0
        collection = self._get_collection()
        if collection is None:
            return 0

        doc_hash = hashlib.sha1(source_name.encode("utf-8")).hexdigest()[:10]
        ids = [f"{doc_hash}_{i}" for i in range(len(chunks))]
        metadatas = [{"source": source_name, "chunk": i} for i in range(len(chunks))]

        embedder = self._get_embedder()
        if embedder is not None:
            embeddings = embedder.encode(chunks).tolist()
            collection.upsert(ids=ids, documents=chunks, metadatas=metadatas, embeddings=embeddings)
        else:
            collection.upsert(ids=ids, documents=chunks, metadatas=metadatas)

        log.info(f"Indexed {len(chunks)} chunks for '{source_name}'")
        return len(chunks)

    def semantic_search(self, query: str, top_k: int = 4) -> list[dict[str, Any]]:
        """Retrieve relevant document chunks from local ChromaDB."""
        collection = self._get_collection()
        if collection is None:
            return []
        try:
            count = collection.count()
            if count == 0:
                return []
            n = min(top_k, count)
            embedder = self._get_embedder()
            if embedder is not None:
                emb = embedder.encode([query]).tolist()
                res = collection.query(query_embeddings=emb, n_results=n)
            else:
                res = collection.query(query_texts=[query], n_results=n)

            docs = (res.get("documents") or [[]])[0]
            metas = (res.get("metadatas") or [[]])[0]
            dists = (res.get("distances") or [[]])[0]
            return [
                {
                    "text": d,
                    "source": (m or {}).get("source", "unknown"),
                    "score": round(1.0 - float(dist), 4) if dist is not None else 0.0,
                }
                for d, m, dist in zip(docs, metas, dists)
            ]
        except Exception as exc:
            log.debug(f"Document semantic search failed: {exc}")
            return []

    # ── LLM Helpers ───────────────────────────────────────────────────────────

    def _summarize(self, text: str, name: str) -> str:
        excerpt = text[:6000]
        return llm.chat(
            prompt=f"Provide a concise structured summary of '{name}':\n\n{excerpt}",
            system=_DOC_SYSTEM,
        )

    def _answer_question(self, question: str, text: str, name: str) -> str:
        excerpt = text[:6000]
        return llm.chat(
            prompt=f"Document '{name}':\n\n{excerpt}\n\nQuestion: {question}",
            system=_DOC_SYSTEM,
        )
