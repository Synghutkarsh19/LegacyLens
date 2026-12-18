from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

import numpy as np

from app.llm.embeddings import cosine_similarity, embed_text_sync
from app.models import BugMemoryCreate, BugMemoryItem, CodeCitation

_FTS_SAFE_RE = re.compile(r"[A-Za-z0-9_]+")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _to_fts_query(query: str, max_terms: int = 16) -> str:
    tokens = _FTS_SAFE_RE.findall(query)
    seen: List[str] = []
    for t in tokens:
        low = t.lower()
        if len(low) >= 2 and low not in seen:
            seen.append(low)
        if len(seen) >= max_terms:
            break
    if not seen:
        return ""
    return " OR ".join(f'"{t}"' for t in seen)


class AppVaultStore:
    """
    Isolated per-application SQLite + FTS5 + vector store.
    Each application has its own directory and `vault.db` so data never crosses app boundaries.
    """

    def __init__(self, vault_dir: Path, strict_local_only: bool = False) -> None:
        self.vault_dir = vault_dir
        self.vault_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.vault_dir / "vault.db"
        self.audit_path = self.vault_dir / "audit.jsonl"
        self.strict_local_only = strict_local_only
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS indexed_files (
                    file_path TEXT PRIMARY KEY,
                    sha256 TEXT NOT NULL,
                    language TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    indexed_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS chunks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    file_path TEXT NOT NULL,
                    symbol_name TEXT NOT NULL,
                    symbol_type TEXT NOT NULL,
                    start_line INTEGER NOT NULL,
                    end_line INTEGER NOT NULL,
                    content TEXT NOT NULL,
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    embedding BLOB NOT NULL,
                    embedding_dim INTEGER NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_chunks_file ON chunks(file_path);
                CREATE INDEX IF NOT EXISTS idx_chunks_symbol ON chunks(symbol_name);

                CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
                    chunk_id UNINDEXED,
                    file_path,
                    symbol_name,
                    symbol_type,
                    content
                );

                CREATE TABLE IF NOT EXISTS bug_memory (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    error_signature TEXT NOT NULL,
                    normalized_signature TEXT NOT NULL,
                    stack_trace TEXT NOT NULL DEFAULT '',
                    root_cause TEXT NOT NULL,
                    fix_summary TEXT NOT NULL,
                    fix_diff TEXT NOT NULL DEFAULT '',
                    affected_files_json TEXT NOT NULL DEFAULT '[]',
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    verified INTEGER NOT NULL DEFAULT 1,
                    ticket_ref TEXT NOT NULL DEFAULT '',
                    hit_count INTEGER NOT NULL DEFAULT 0,
                    embedding BLOB NOT NULL,
                    embedding_dim INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_bug_norm_sig ON bug_memory(normalized_signature);
                """
            )

    def append_audit(self, event_type: str, payload: Dict[str, Any]) -> None:
        record = {
            "timestamp": _utc_now(),
            "event_type": event_type,
            **payload,
        }
        with self.audit_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")

    def read_audit(self, limit: int = 100) -> List[Dict[str, Any]]:
        if not self.audit_path.exists():
            return []
        lines = self.audit_path.read_text(encoding="utf-8").splitlines()
        out: List[Dict[str, Any]] = []
        for line in reversed(lines[-limit:]):
            if line.strip():
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        return out

    def get_stats(self) -> Dict[str, int]:
        with self._connect() as conn:
            file_count = conn.execute("SELECT COUNT(*) FROM indexed_files").fetchone()[0]
            chunk_count = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
            bug_count = conn.execute("SELECT COUNT(*) FROM bug_memory").fetchone()[0]
        return {
            "file_count": int(file_count),
            "chunk_count": int(chunk_count),
            "bug_count": int(bug_count),
        }

    def get_file_hash(self, file_path: str) -> Optional[str]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT sha256 FROM indexed_files WHERE file_path = ?",
                (file_path,),
            ).fetchone()
            return str(row["sha256"]) if row else None

    def clear_code_index(self) -> None:
        """Clear indexed code/doc chunks while preserving Bug Fix Memory and audit logs."""
        with self._connect() as conn:
            conn.execute("DELETE FROM chunks_fts")
            conn.execute("DELETE FROM chunks")
            conn.execute("DELETE FROM indexed_files")

    def replace_file_chunks(
        self,
        file_path: str,
        sha256: str,
        language: str,
        size_bytes: int,
        chunks: List[Dict[str, Any]],
    ) -> int:
        now = _utc_now()
        with self._connect() as conn:
            old_ids = [
                row["id"]
                for row in conn.execute(
                    "SELECT id FROM chunks WHERE file_path = ?", (file_path,)
                ).fetchall()
            ]
            if old_ids:
                placeholders = ",".join("?" for _ in old_ids)
                conn.execute(
                    f"DELETE FROM chunks_fts WHERE chunk_id IN ({placeholders})",
                    old_ids,
                )
                conn.execute("DELETE FROM chunks WHERE file_path = ?", (file_path,))

            conn.execute(
                """
                INSERT INTO indexed_files (file_path, sha256, language, size_bytes, indexed_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(file_path) DO UPDATE SET
                    sha256=excluded.sha256,
                    language=excluded.language,
                    size_bytes=excluded.size_bytes,
                    indexed_at=excluded.indexed_at
                """,
                (file_path, sha256, language, size_bytes, now),
            )

            created = 0
            for chunk in chunks:
                content = chunk["content"]
                symbol_name = chunk.get("symbol_name", "")
                symbol_type = chunk.get("symbol_type", "block")
                start_line = int(chunk.get("start_line", 1))
                end_line = int(chunk.get("end_line", start_line))
                metadata = json.dumps(chunk.get("metadata", {}))

                embed_input = f"{file_path}\n{symbol_type} {symbol_name}\n{content}"
                vec = embed_text_sync(embed_input, strict_local_only=self.strict_local_only)

                cur = conn.execute(
                    """
                    INSERT INTO chunks (
                        file_path, symbol_name, symbol_type, start_line, end_line,
                        content, metadata_json, embedding, embedding_dim
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        file_path,
                        symbol_name,
                        symbol_type,
                        start_line,
                        end_line,
                        content,
                        metadata,
                        vec.tobytes(),
                        int(vec.shape[0]),
                    ),
                )
                chunk_id = cur.lastrowid
                conn.execute(
                    """
                    INSERT INTO chunks_fts (chunk_id, file_path, symbol_name, symbol_type, content)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (chunk_id, file_path, symbol_name, symbol_type, content),
                )
                created += 1
        return created

    def remove_missing_files(self, active_paths: set) -> int:
        with self._connect() as conn:
            existing = [
                row["file_path"]
                for row in conn.execute("SELECT file_path FROM indexed_files").fetchall()
            ]
            removed = 0
            for fp in existing:
                if fp not in active_paths:
                    old_ids = [
                        row["id"]
                        for row in conn.execute(
                            "SELECT id FROM chunks WHERE file_path = ?", (fp,)
                        ).fetchall()
                    ]
                    if old_ids:
                        placeholders = ",".join("?" for _ in old_ids)
                        conn.execute(
                            f"DELETE FROM chunks_fts WHERE chunk_id IN ({placeholders})",
                            old_ids,
                        )
                    conn.execute("DELETE FROM chunks WHERE file_path = ?", (fp,))
                    conn.execute("DELETE FROM indexed_files WHERE file_path = ?", (fp,))
                    removed += 1
            return removed

    def list_files(self, limit: int = 500) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT f.file_path, f.language, f.size_bytes, f.indexed_at,
                       COUNT(c.id) AS chunk_count
                FROM indexed_files f
                LEFT JOIN chunks c ON c.file_path = f.file_path
                GROUP BY f.file_path
                ORDER BY f.file_path ASC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def hybrid_search_chunks(self, query: str, top_k: int = 8) -> List[CodeCitation]:
        if not query.strip():
            return []

        q_vec = embed_text_sync(query, strict_local_only=self.strict_local_only)
        fts_q = _to_fts_query(query)

        bm25_scores: Dict[int, float] = {}
        with self._connect() as conn:
            if fts_q:
                try:
                    fts_rows = conn.execute(
                        """
                        SELECT chunk_id, bm25(chunks_fts) AS rank
                        FROM chunks_fts
                        WHERE chunks_fts MATCH ?
                        ORDER BY rank ASC
                        LIMIT 40
                        """,
                        (fts_q,),
                    ).fetchall()
                    for idx, row in enumerate(fts_rows):
                        # SQLite bm25() returns negative values where more negative = better match
                        bm25_scores[int(row["chunk_id"])] = 1.0 / (1.0 + idx * 0.15)
                except sqlite3.OperationalError:
                    pass

            rows = conn.execute(
                """
                SELECT id, file_path, symbol_name, symbol_type, start_line, end_line,
                       content, embedding, embedding_dim
                FROM chunks
                """
            ).fetchall()

        scored: List[Tuple[float, sqlite3.Row]] = []
        for row in rows:
            cid = int(row["id"])
            vec = np.frombuffer(row["embedding"], dtype=np.float32)
            vec_sim = max(0.0, cosine_similarity(q_vec, vec))
            kw_score = bm25_scores.get(cid, 0.0)
            combined = 0.55 * vec_sim + 0.45 * kw_score
            if combined > 0.05:
                scored.append((combined, row))

        scored.sort(key=lambda item: item[0], reverse=True)
        results: List[CodeCitation] = []
        for score, row in scored[:top_k]:
            results.append(
                CodeCitation(
                    file_path=row["file_path"],
                    symbol_name=row["symbol_name"],
                    symbol_type=row["symbol_type"],
                    start_line=int(row["start_line"]),
                    end_line=int(row["end_line"]),
                    score=round(float(score), 4),
                    snippet=row["content"][:1800],
                )
            )
        return results

    # ---- Bug Fix Memory operations ----

    def insert_bug_memory(
        self, item: BugMemoryCreate, normalized_signature: str
    ) -> BugMemoryItem:
        now = _utc_now()
        embed_input = (
            f"{item.title}\n{item.error_signature}\n{normalized_signature}\n"
            f"{item.stack_trace[:3000]}\n{item.root_cause}"
        )
        vec = embed_text_sync(embed_input, strict_local_only=self.strict_local_only)

        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO bug_memory (
                    title, error_signature, normalized_signature, stack_trace,
                    root_cause, fix_summary, fix_diff, affected_files_json,
                    tags_json, verified, ticket_ref, hit_count, embedding,
                    embedding_dim, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?)
                """,
                (
                    item.title,
                    item.error_signature,
                    normalized_signature,
                    item.stack_trace,
                    item.root_cause,
                    item.fix_summary,
                    item.fix_diff,
                    json.dumps(item.affected_files),
                    json.dumps(item.tags),
                    1 if item.verified else 0,
                    item.ticket_ref,
                    vec.tobytes(),
                    int(vec.shape[0]),
                    now,
                    now,
                ),
            )
            bug_id = int(cur.lastrowid)
        return self.get_bug_memory(bug_id)  # type: ignore[return-value]

    def _row_to_bug(self, row: sqlite3.Row) -> BugMemoryItem:
        return BugMemoryItem(
            id=int(row["id"]),
            title=row["title"],
            error_signature=row["error_signature"],
            normalized_signature=row["normalized_signature"],
            stack_trace=row["stack_trace"],
            root_cause=row["root_cause"],
            fix_summary=row["fix_summary"],
            fix_diff=row["fix_diff"],
            affected_files=json.loads(row["affected_files_json"] or "[]"),
            tags=json.loads(row["tags_json"] or "[]"),
            verified=bool(row["verified"]),
            ticket_ref=row["ticket_ref"],
            hit_count=int(row["hit_count"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def get_bug_memory(self, bug_id: int) -> Optional[BugMemoryItem]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM bug_memory WHERE id = ?", (bug_id,)
            ).fetchone()
            return self._row_to_bug(row) if row else None

    def list_bug_memory(self, query: str = "", limit: int = 100) -> List[BugMemoryItem]:
        with self._connect() as conn:
            if query.strip():
                like = f"%{query.strip()}%"
                rows = conn.execute(
                    """
                    SELECT * FROM bug_memory
                    WHERE title LIKE ? OR error_signature LIKE ? OR root_cause LIKE ? OR fix_summary LIKE ?
                    ORDER BY hit_count DESC, updated_at DESC
                    LIMIT ?
                    """,
                    (like, like, like, like, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM bug_memory ORDER BY hit_count DESC, updated_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            return [self._row_to_bug(r) for r in rows]

    def load_bug_memory_vectors(self) -> List[Tuple[BugMemoryItem, np.ndarray]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM bug_memory ORDER BY id DESC").fetchall()
        items: List[Tuple[BugMemoryItem, np.ndarray]] = []
        for row in rows:
            vec = np.frombuffer(row["embedding"], dtype=np.float32)
            items.append((self._row_to_bug(row), vec))
        return items

    def increment_bug_hit(self, bug_id: int) -> None:
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                "UPDATE bug_memory SET hit_count = hit_count + 1, updated_at = ? WHERE id = ?",
                (now, bug_id),
            )

    def delete_bug_memory(self, bug_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM bug_memory WHERE id = ?", (bug_id,))
            return cur.rowcount > 0
