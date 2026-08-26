"""ATOS AI Subsystem — RAG (Retrieval-Augmented Generation) for research notes (Phase 9)."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Document:
    """A chunked document for retrieval."""

    doc_id: str
    content: str
    metadata: dict[str, Any]
    embedding: list[float] | None = None


class SimpleEmbedder:
    """Fallback embedder using character n-gram TF-IDF (no external deps)."""

    def __init__(self, dim: int = 384) -> None:
        self.dim = dim

    def embed(self, text: str) -> list[float]:
        # Deterministic hash-based embedding for offline/dev use
        # In production, swap for sentence-transformers or LM Studio embeddings
        hash_val = int(hashlib.sha256(text.encode()).hexdigest(), 16)
        vec = []
        for i in range(self.dim):
            bit = (hash_val >> (i % 64)) & 1
            vec.append(float(bit) * 2 - 1)  # -1 or +1
        # Normalize
        norm = sum(x * x for x in vec) ** 0.5
        return [x / norm for x in vec] if norm > 0 else vec

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        return [self.embed(t) for t in texts]


class RAGIndex:
    """SQLite-backed vector index with metadata filtering."""

    def __init__(self, db_path: Path, embedder: SimpleEmbedder | None = None) -> None:
        self.db_path = db_path
        self.embedder = embedder or SimpleEmbedder()
        self._init_db()

    def _init_db(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    doc_id TEXT PRIMARY KEY,
                    content TEXT NOT NULL,
                    metadata TEXT NOT NULL,
                    embedding TEXT NOT NULL,
                    created_at TEXT DEFAULT (datetime('now'))
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_metadata ON documents (metadata)"
            )

    def add(self, doc: Document) -> None:
        emb = doc.embedding or self.embedder.embed(doc.content)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO documents (doc_id, content, metadata, embedding) VALUES (?, ?, ?, ?)",
                (doc.doc_id, doc.content, json.dumps(doc.metadata), json.dumps(emb)),
            )

    def add_batch(self, docs: list[Document]) -> None:
        with sqlite3.connect(self.db_path) as conn:
            for doc in docs:
                emb = doc.embedding or self.embedder.embed(doc.content)
                conn.execute(
                    "INSERT OR REPLACE INTO documents (doc_id, content, metadata, embedding) VALUES (?, ?, ?, ?)",
                    (doc.doc_id, doc.content, json.dumps(doc.metadata), json.dumps(emb)),
                )

    def search(
        self,
        query: str,
        k: int = 5,
        metadata_filter: dict[str, Any] | None = None,
    ) -> list[tuple[Document, float]]:
        """Cosine similarity search with optional metadata filter."""
        q_emb = self.embedder.embed(query)
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT doc_id, content, metadata, embedding FROM documents"
            ).fetchall()

        results: list[tuple[Document, float]] = []
        for doc_id, content, metadata_json, emb_json in rows:
            metadata = json.loads(metadata_json)
            if metadata_filter:
                match = True
                for fk, fv in metadata_filter.items():
                    meta_val = metadata.get(fk)
                    if isinstance(meta_val, list):
                        if fv not in meta_val:
                            match = False
                            break
                    elif meta_val != fv:
                        match = False
                        break
                if not match:
                    continue
            emb = json.loads(emb_json)
            sim = sum(a * b for a, b in zip(q_emb, emb))
            results.append(
                (
                    Document(doc_id=doc_id, content=content, metadata=metadata, embedding=emb),
                    sim,
                )
            )

        results.sort(key=lambda x: x[1], reverse=True)
        return results[:k]

    def get(self, doc_id: str) -> Document | None:
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT doc_id, content, metadata, embedding FROM documents WHERE doc_id = ?",
                (doc_id,),
            ).fetchone()
        if row:
            doc_id, content, metadata_json, emb_json = row
            return Document(
                doc_id=doc_id,
                content=content,
                metadata=json.loads(metadata_json),
                embedding=json.loads(emb_json),
            )
        return None

    def delete(self, doc_id: str) -> bool:
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute("DELETE FROM documents WHERE doc_id = ?", (doc_id,))
            return cur.rowcount > 0


class ResearchRAG:
    """High-level RAG interface for ATOS research notes."""

    def __init__(self, index: RAGIndex) -> None:
        self.index = index

    def ingest_note(
        self,
        note_id: str,
        content: str,
        source: str,
        tags: list[str] | None = None,
        chunk_size: int = 1000,
        chunk_overlap: int = 200,
    ) -> list[str]:
        """Chunk and ingest a research note."""
        chunks = self._chunk(content, chunk_size, chunk_overlap)
        doc_ids = []
        for i, chunk in enumerate(chunks):
            doc_id = f"{note_id}#chunk{i}"
            doc = Document(
                doc_id=doc_id,
                content=chunk,
                metadata={
                    "note_id": note_id,
                    "source": source,
                    "tags": tags or [],
                    "chunk_index": i,
                    "total_chunks": len(chunks),
                },
            )
            self.index.add(doc)
            doc_ids.append(doc_id)
        return doc_ids

    def _chunk(self, text: str, size: int, overlap: int) -> list[str]:
        if len(text) <= size:
            return [text]
        chunks = []
        start = 0
        while start < len(text):
            end = min(start + size, len(text))
            chunks.append(text[start:end])
            start += size - overlap
        return chunks

    def query(
        self,
        question: str,
        k: int = 5,
        note_id: str | None = None,
        tag: str | None = None,
    ) -> list[tuple[Document, float]]:
        """Query the research corpus."""
        metadata_filter = {}
        if note_id:
            metadata_filter["note_id"] = note_id
        if tag:
            metadata_filter["tags"] = tag  # Note: exact match on JSON array; refine as needed
        return self.index.search(question, k=k, metadata_filter=metadata_filter or None)

    def build_context(self, results: list[tuple[Document, float]], max_chars: int = 4000) -> str:
        """Build a cited context string for LLM prompt."""
        parts = []
        total = 0
        for i, (doc, score) in enumerate(results):
            chunk = f"[Source {i+1}: {doc.metadata.get('note_id', 'unknown')}#{doc.metadata.get('chunk_index', 0)} (score={score:.3f})]\n{doc.content}\n"
            if total + len(chunk) > max_chars:
                break
            parts.append(chunk)
            total += len(chunk)
        return "\n".join(parts)


def create_research_rag(db_path: Path | None = None) -> ResearchRAG:
    """Create a ResearchRAG with default settings."""
    path = db_path or Path(__file__).parent.parent / "rag" / "research.db"
    index = RAGIndex(path)
    return ResearchRAG(index)