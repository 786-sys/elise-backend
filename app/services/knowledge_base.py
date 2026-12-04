from __future__ import annotations

import json
import math
import re
import uuid
from pathlib import Path
from typing import Any

from app.services.db import DatabaseEngine


class LocalKnowledgeBase:
    """Document-backed retrieval with optional FastEmbed + Supabase pgvector.

    Without the optional `fastembed` package it remains usable through a lexical
    fallback. Source names and chunk text are always retained for answer grounding.
    """
    def __init__(self, directory: Path, database_engine: DatabaseEngine | None = None, embedding_model: str = "BAAI/bge-small-en-v1.5"):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.database_engine = database_engine
        self.embedding_model = embedding_model
        self._embedder = None
        self._embedding_failed = False
        self.pgvector_enabled = False
        self.embedding_available = False
        self._ensure_chunk_table()
        self.index_directory()

    def _ensure_chunk_table(self) -> None:
        if not self.database_engine:
            return
        if self.database_engine.dialect == "postgresql":
            try:
                with self.database_engine.connect() as conn:
                    conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
                    conn.execute("CREATE TABLE IF NOT EXISTS knowledge_chunks (id TEXT PRIMARY KEY, source TEXT NOT NULL, chunk_index INTEGER NOT NULL, text TEXT NOT NULL, embedding vector(384), created_at TEXT NOT NULL, UNIQUE(source, chunk_index))")
                self.pgvector_enabled = True
                return
            except Exception:
                # Projects that have not enabled pgvector still retain their documents.
                try:
                    with self.database_engine.connect() as conn:
                        conn.raw.rollback()
                except Exception:
                    pass
                with self.database_engine.connect() as conn:
                    conn.execute("CREATE TABLE IF NOT EXISTS knowledge_chunks (id TEXT PRIMARY KEY, source TEXT NOT NULL, chunk_index INTEGER NOT NULL, text TEXT NOT NULL, embedding_json TEXT, created_at TEXT NOT NULL, UNIQUE(source, chunk_index))")
        else:
            with self.database_engine.connect() as conn:
                conn.execute("CREATE TABLE IF NOT EXISTS knowledge_chunks (id TEXT PRIMARY KEY, source TEXT NOT NULL, chunk_index INTEGER NOT NULL, text TEXT NOT NULL, embedding_json TEXT, created_at TEXT NOT NULL, UNIQUE(source, chunk_index))")

    @staticmethod
    def tokens(text: str) -> set[str]:
        return {token for token in re.findall(r"[a-z0-9]+", text.lower()) if len(token) > 2}

    @staticmethod
    def chunks(text: str, size: int = 1000, overlap: int = 140) -> list[str]:
        normalized = re.sub(r"\s+", " ", text).strip()
        if not normalized:
            return []
        out = []
        start = 0
        while start < len(normalized):
            end = min(len(normalized), start + size)
            if end < len(normalized):
                boundary = normalized.rfind(" ", start + size // 2, end)
                if boundary > start:
                    end = boundary
            chunk = normalized[start:end].strip()
            if chunk:
                out.append(chunk)
            if end >= len(normalized):
                break
            start = max(start + 1, end - overlap)
        return out

    def _get_embedder(self):
        if self._embedding_failed:
            return None
        if self._embedder is None:
            try:
                from fastembed import TextEmbedding
                self._embedder = TextEmbedding(model_name=self.embedding_model)
            except Exception:
                self._embedding_failed = True
                return None
        return self._embedder

    def _embed(self, texts: list[str]) -> list[list[float]] | None:
        embedder = self._get_embedder()
        if not embedder:
            return None
        try:
            vectors = [vector.tolist() for vector in embedder.embed(texts)]
            self.embedding_available = True
            return vectors
        except Exception:
            return None

    def index_document(self, source: str, text: str) -> dict[str, Any]:
        pieces = self.chunks(text)
        vectors = self._embed(pieces) if pieces else None
        if not self.database_engine:
            return {"source": source, "chunks": len(pieces), "embedded": bool(vectors)}
        with self.database_engine.connect() as conn:
            conn.execute("DELETE FROM knowledge_chunks WHERE source = ?", (source,))
            for index, piece in enumerate(pieces):
                vector = vectors[index] if vectors else None
                if self.database_engine.dialect == "postgresql" and self.pgvector_enabled:
                    vector_value = "[" + ",".join(f"{value:.8f}" for value in vector) + "]" if vector else None
                    if vector:
                        conn.execute("INSERT INTO knowledge_chunks(id, source, chunk_index, text, embedding, created_at) VALUES(?,?,?,?,CAST(? AS vector),?)", (str(uuid.uuid4()), source, index, piece, vector_value, self._now()))
                    else:
                        conn.execute("INSERT INTO knowledge_chunks(id, source, chunk_index, text, embedding, created_at) VALUES(?,?,?,?,NULL,?)", (str(uuid.uuid4()), source, index, piece, self._now()))
                elif self.database_engine.dialect == "postgresql":
                    conn.execute("INSERT INTO knowledge_chunks(id, source, chunk_index, text, embedding_json, created_at) VALUES(?,?,?,?,?,?)", (str(uuid.uuid4()), source, index, piece, json.dumps(vector) if vector else None, self._now()))
                else:
                    conn.execute("INSERT INTO knowledge_chunks(id, source, chunk_index, text, embedding_json, created_at) VALUES(?,?,?,?,?,?)", (str(uuid.uuid4()), source, index, piece, json.dumps(vector) if vector else None, self._now()))
        return {"source": source, "chunks": len(pieces), "embedded": bool(vectors)}

    @staticmethod
    def _now() -> str:
        from datetime import datetime, timezone
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    def index_directory(self) -> None:
        if not self.database_engine:
            return
        for path in self.directory.iterdir():
            if not path.is_file() or path.suffix.lower() not in {".md", ".txt", ".pdf"}:
                continue
            with self.database_engine.connect() as conn:
                exists = conn.execute("SELECT 1 AS found FROM knowledge_chunks WHERE source = ? LIMIT 1", (path.name,)).fetchone()
            if not exists:
                self.index_document(path.name, path.read_text(encoding="utf-8", errors="ignore"))

    def _lexical_retrieve(self, query: str, top_k: int) -> list[dict[str, str]]:
        query_terms = self.tokens(query)
        if not query_terms:
            return []
        candidates: list[dict[str, str]] = []
        if self.database_engine:
            with self.database_engine.connect() as conn:
                rows = conn.execute("SELECT source, text FROM knowledge_chunks").fetchall()
            candidates = rows
        else:
            for path in self.directory.rglob("*"):
                if path.suffix.lower() not in {".md", ".txt"} or not path.is_file():
                    continue
                raw = path.read_text(encoding="utf-8", errors="ignore")
                candidates.extend({"source": path.name, "text": part.strip()} for part in self.chunks(raw) if part.strip())
        ranked = []
        for item in candidates:
            terms = self.tokens(item["text"])
            overlap = len(query_terms & terms)
            if overlap:
                ranked.append({"source": item["source"], "text": item["text"], "score": str(overlap / max(len(query_terms), 1)), "retrieval": "lexical"})
        ranked.sort(key=lambda item: float(item["score"]), reverse=True)
        return ranked[:top_k]

    def retrieve(self, query: str, top_k: int = 3) -> list[dict[str, str]]:
        if not query.strip():
            return []
        query_vector = self._embed([query])
        if query_vector and self.database_engine:
            try:
                if self.database_engine.dialect == "postgresql" and self.pgvector_enabled:
                    vector = "[" + ",".join(f"{value:.8f}" for value in query_vector[0]) + "]"
                    with self.database_engine.connect() as conn:
                        rows = conn.execute("SELECT source, text, 1 - (embedding <=> CAST(? AS vector)) AS score FROM knowledge_chunks WHERE embedding IS NOT NULL ORDER BY embedding <=> CAST(? AS vector) LIMIT ?", (vector, vector, top_k)).fetchall()
                    if rows:
                        return [{"source": row["source"], "text": row["text"], "score": str(float(row["score"])), "retrieval": "pgvector"} for row in rows]
                else:
                    with self.database_engine.connect() as conn:
                        rows = conn.execute("SELECT source, text, embedding_json FROM knowledge_chunks WHERE embedding_json IS NOT NULL").fetchall()
                    scored = []
                    q = query_vector[0]
                    qnorm = math.sqrt(sum(x * x for x in q)) or 1.0
                    for row in rows:
                        v = json.loads(row["embedding_json"])
                        denom = qnorm * (math.sqrt(sum(x * x for x in v)) or 1.0)
                        score = sum(a * b for a, b in zip(q, v)) / denom
                        scored.append({"source": row["source"], "text": row["text"], "score": str(score), "retrieval": "local_vector"})
                    scored.sort(key=lambda item: float(item["score"]), reverse=True)
                    if scored:
                        return scored[:top_k]
            except Exception:
                # Missing pgvector extension or model mismatch: use the local fallback.
                pass
        return self._lexical_retrieve(query, top_k)
