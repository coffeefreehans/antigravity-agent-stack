"""Persistent Memory + Agentic Loop Checkpoint Store backed by SQLite (FTS5).

v0.2.0 optimizations:
- Persistent connection reuse + read-only fast path (zero DDL on hook/read startup)
- SQLite indexes (pinned/updated_at, conversation_id/state) + PRAGMA tuning
- Version-invalidated in-memory query cache + zero-write read queries
- Progressive disclosure (`compact=True` snippets + `get_memory` on demand)
- Token-budgeted `build_backfill_summary(max_chars=750)`
"""

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


VALID_LOOP_STATES = {"PLANNING", "EXECUTING", "VERIFYING", "REFLECTING", "DONE", "FAILED"}
ACTIVE_LOOP_STATES = {"PLANNING", "EXECUTING", "VERIFYING", "REFLECTING"}


def default_db_path() -> Path:
    env_path = os.environ.get("AGY_MEMORY_DB")
    if env_path:
        return Path(env_path)
    plugin_data = os.environ.get("PLUGIN_DATA")
    if plugin_data:
        return Path(plugin_data) / "memory.db"
    return Path.home() / ".gemini" / "antigravity" / "memory_store" / "memory.db"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _truncate(text: str, max_chars: int) -> str:
    text = " ".join(text.split())
    if len(text) <= max_chars:
        return text
    return text[: max(0, max_chars - 3)].rstrip() + "..."


class MemoryStore:
    """SQLite FTS5 store with connection reuse, TTL/version cache, and compact recall."""

    def __init__(self, db_path: Path | str | None = None, *, read_only: bool = False) -> None:
        self.db_path = Path(db_path) if db_path else default_db_path()
        self.read_only = read_only and self.db_path.exists()
        self.fts_enabled = False
        self._conn: sqlite3.Connection | None = None
        self._version = 0
        self._cache: dict[tuple[Any, ...], Any] = {}

        if not self.read_only:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self._init_db()
        else:
            # Probe FTS availability cheaply without running DDL
            conn = self._get_conn()
            row = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='memories_fts'"
            ).fetchone()
            self.fts_enabled = row is not None

    def _get_conn(self) -> sqlite3.Connection:
        if self._conn is not None:
            return self._conn
        if self.read_only:
            conn = sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True, timeout=5.0)
            conn.execute("PRAGMA query_only=ON;")
        else:
            conn = sqlite3.connect(str(self.db_path), timeout=5.0)
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=5000;")
        conn.execute("PRAGMA temp_store=MEMORY;")
        conn.execute("PRAGMA cache_size=-4000;")
        self._conn = conn
        return conn

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def __del__(self) -> None:
        self.close()

    def _invalidate(self) -> None:
        self._version += 1
        self._cache.clear()

    def _init_db(self) -> None:
        conn = self._get_conn()
        with conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS memories (
                    id TEXT PRIMARY KEY,
                    scope TEXT NOT NULL DEFAULT 'global',
                    category TEXT NOT NULL DEFAULT 'fact',
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    tags TEXT NOT NULL DEFAULT '[]',
                    pinned INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    access_count INTEGER NOT NULL DEFAULT 0
                );

                CREATE INDEX IF NOT EXISTS idx_memories_pinned_updated
                ON memories(pinned DESC, updated_at DESC);

                CREATE TABLE IF NOT EXISTS task_loops (
                    loop_id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL DEFAULT '',
                    goal TEXT NOT NULL,
                    state TEXT NOT NULL DEFAULT 'PLANNING',
                    steps_json TEXT NOT NULL DEFAULT '[]',
                    current_step INTEGER NOT NULL DEFAULT 0,
                    retry_count INTEGER NOT NULL DEFAULT 0,
                    max_retries INTEGER NOT NULL DEFAULT 3,
                    last_error TEXT NOT NULL DEFAULT '',
                    last_reflection TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_loops_conv_state
                ON task_loops(conversation_id, state);
                """
            )
            try:
                conn.execute(
                    """
                    CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
                        id UNINDEXED,
                        title,
                        content,
                        tags,
                        category
                    );
                    """
                )
                self.fts_enabled = True
            except sqlite3.OperationalError:
                self.fts_enabled = False

    def upsert_memory(
        self,
        title: str,
        content: str,
        category: str = "fact",
        tags: list[str] | None = None,
        scope: str = "global",
        pinned: bool = False,
        memory_id: str | None = None,
        export_index: bool = True,
    ) -> dict[str, Any]:
        now = _utc_now()
        mid = memory_id or str(uuid.uuid4())[:8]
        tags_list = tags or []
        tags_json = json.dumps(tags_list, ensure_ascii=False)
        pinned_int = 1 if pinned else 0
        conn = self._get_conn()

        with conn:
            existing = conn.execute(
                "SELECT created_at, access_count FROM memories WHERE id = ?", (mid,)
            ).fetchone()
            if existing:
                created_at = existing["created_at"]
                access_count = existing["access_count"]
                conn.execute(
                    """
                    UPDATE memories
                    SET scope = ?, category = ?, title = ?, content = ?, tags = ?, pinned = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (scope, category, title, content, tags_json, pinned_int, now, mid),
                )
            else:
                created_at = now
                access_count = 0
                conn.execute(
                    """
                    INSERT INTO memories (id, scope, category, title, content, tags, pinned, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (mid, scope, category, title, content, tags_json, pinned_int, now, now),
                )

            if self.fts_enabled:
                conn.execute("DELETE FROM memories_fts WHERE id = ?", (mid,))
                conn.execute(
                    "INSERT INTO memories_fts (id, title, content, tags, category) VALUES (?, ?, ?, ?, ?)",
                    (mid, title, content, " ".join(tags_list), category),
                )

        self._invalidate()
        if export_index:
            self._export_markdown_index()
        return {
            "id": mid,
            "scope": scope,
            "category": category,
            "title": title,
            "content": content,
            "tags": tags_list,
            "pinned": pinned,
            "created_at": created_at,
            "updated_at": now,
            "access_count": access_count,
        }

    def get_memory(self, memory_id: str) -> dict[str, Any] | None:
        row = self._get_conn().execute(
            "SELECT * FROM memories WHERE id = ?", (memory_id,)
        ).fetchone()
        return self._row_to_memory(row) if row else None

    def search_memories(
        self,
        query: str = "",
        category: str | None = None,
        scope: str | None = None,
        limit: int = 8,
        *,
        compact: bool = False,
        snippet_chars: int = 120,
        touch_access: bool = False,
    ) -> list[dict[str, Any]]:
        query = query.strip()
        cache_key = ("search", self._version, query, category, scope, limit, compact, snippet_chars)
        if not touch_access and cache_key in self._cache:
            return self._cache[cache_key]

        conn = self._get_conn()
        cols = (
            "m.id, m.category, m.title, m.content, m.pinned"
            if compact
            else "m.*"
        )
        if query and self.fts_enabled:
            tokens = [t.replace('"', '""') for t in query.split() if t.strip()]
            fts_query = " OR ".join(f'"{t}"' for t in tokens) if tokens else f'"{query}"'
            sql = (
                f"SELECT {cols} FROM memories_fts f "
                "JOIN memories m ON m.id = f.id "
                "WHERE memories_fts MATCH ?"
            )
            params: list[Any] = [fts_query]
            if category:
                sql += " AND m.category = ?"
                params.append(category)
            if scope:
                sql += " AND m.scope = ?"
                params.append(scope)
            sql += " ORDER BY m.pinned DESC, bm25(memories_fts), m.updated_at DESC LIMIT ?"
            params.append(limit)
            rows = conn.execute(sql, params).fetchall()
        else:
            sql = f"SELECT {cols} FROM memories m WHERE 1=1"
            params = []
            if query:
                like = f"%{query}%"
                sql += " AND (m.title LIKE ? OR m.content LIKE ? OR m.tags LIKE ?)"
                params.extend([like, like, like])
            if category:
                sql += " AND m.category = ?"
                params.append(category)
            if scope:
                sql += " AND m.scope = ?"
                params.append(scope)
            sql += " ORDER BY m.pinned DESC, m.updated_at DESC LIMIT ?"
            params.append(limit)
            rows = conn.execute(sql, params).fetchall()

        if touch_access and not self.read_only and rows:
            ids = [r["id"] for r in rows]
            placeholders = ",".join("?" for _ in ids)
            with conn:
                conn.execute(
                    f"UPDATE memories SET access_count = access_count + 1 WHERE id IN ({placeholders})",
                    ids,
                )

        if compact:
            result = [
                {
                    "id": r["id"],
                    "cat": r["category"],
                    "title": r["title"],
                    "snippet": _truncate(r["content"], snippet_chars),
                    **({"pin": True} if r["pinned"] else {}),
                }
                for r in rows
            ]
        else:
            result = [self._row_to_memory(r) for r in rows]

        if not touch_access:
            self._cache[cache_key] = result
        return result

    def forget_memory(self, memory_id: str) -> bool:
        conn = self._get_conn()
        with conn:
            cur = conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
            if self.fts_enabled:
                conn.execute("DELETE FROM memories_fts WHERE id = ?", (memory_id,))
            deleted = cur.rowcount > 0
        if deleted:
            self._invalidate()
            self._export_markdown_index()
        return deleted

    def list_by_tag(self, tag: str, limit: int = 20, *, compact: bool = True) -> list[dict[str, Any]]:
        return self.search_memories(query=tag, limit=limit, compact=compact)

    def start_loop(
        self,
        goal: str,
        steps: list[str],
        conversation_id: str = "",
        max_retries: int = 3,
        loop_id: str | None = None,
    ) -> dict[str, Any]:
        lid = loop_id or f"loop-{str(uuid.uuid4())[:8]}"
        now = _utc_now()
        step_objs = [{"title": s, "status": "pending"} for s in steps]
        if step_objs:
            step_objs[0]["status"] = "in_progress"
        state = "EXECUTING" if step_objs else "PLANNING"

        conn = self._get_conn()
        with conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO task_loops
                (loop_id, conversation_id, goal, state, steps_json, current_step, retry_count, max_retries, last_error, last_reflection, updated_at)
                VALUES (?, ?, ?, ?, ?, 0, 0, ?, '', '', ?)
                """,
                (lid, conversation_id, goal, state, json.dumps(step_objs, ensure_ascii=False), max_retries, now),
            )
        self._invalidate()
        return {
            "loop_id": lid,
            "conversation_id": conversation_id,
            "goal": goal,
            "state": state,
            "steps": step_objs,
            "current_step": 0,
            "retry_count": 0,
            "max_retries": max_retries,
            "last_error": "",
            "last_reflection": "",
            "updated_at": now,
        }

    def checkpoint_loop(
        self,
        loop_id: str,
        state: str,
        current_step: int | None = None,
        reflection: str = "",
        error_msg: str = "",
        mark_step_done: bool = False,
    ) -> dict[str, Any]:
        if state not in VALID_LOOP_STATES:
            raise ValueError(f"Invalid state {state!r}; expected one of {sorted(VALID_LOOP_STATES)}")

        existing = self.get_loop(loop_id)
        if not existing:
            raise KeyError(f"Loop not found: {loop_id}")

        steps = existing["steps"]
        idx = existing["current_step"] if current_step is None else current_step
        retry_count = existing["retry_count"]

        if error_msg and state == "REFLECTING":
            if not reflection.strip():
                raise ValueError("Self-reflection note is required when entering REFLECTING state after an error.")
            retry_count += 1
            if retry_count > existing["max_retries"]:
                state = "FAILED"

        if mark_step_done and 0 <= idx < len(steps):
            steps[idx]["status"] = "done"
            if idx + 1 < len(steps):
                idx += 1
                steps[idx]["status"] = "in_progress"

        now = _utc_now()
        last_error = error_msg or existing["last_error"]
        last_reflection = reflection or existing["last_reflection"]
        conn = self._get_conn()
        with conn:
            conn.execute(
                """
                UPDATE task_loops
                SET state = ?, steps_json = ?, current_step = ?, retry_count = ?,
                    last_error = ?, last_reflection = ?, updated_at = ?
                WHERE loop_id = ?
                """,
                (
                    state,
                    json.dumps(steps, ensure_ascii=False),
                    idx,
                    retry_count,
                    last_error,
                    last_reflection,
                    now,
                    loop_id,
                ),
            )
        self._invalidate()
        return {
            "loop_id": loop_id,
            "conversation_id": existing["conversation_id"],
            "goal": existing["goal"],
            "state": state,
            "steps": steps,
            "current_step": idx,
            "retry_count": retry_count,
            "max_retries": existing["max_retries"],
            "last_error": last_error,
            "last_reflection": last_reflection,
            "updated_at": now,
        }

    def get_loop(self, loop_id: str) -> dict[str, Any] | None:
        row = self._get_conn().execute(
            "SELECT * FROM task_loops WHERE loop_id = ?", (loop_id,)
        ).fetchone()
        return self._row_to_loop(row) if row else None

    def list_active_loops(self, conversation_id: str | None = None) -> list[dict[str, Any]]:
        cache_key = ("loops", self._version, conversation_id)
        if cache_key in self._cache:
            return self._cache[cache_key]

        placeholders = ",".join("?" for _ in ACTIVE_LOOP_STATES)
        sql = f"SELECT * FROM task_loops WHERE state IN ({placeholders})"
        params: list[Any] = list(ACTIVE_LOOP_STATES)
        if conversation_id:
            sql += " AND conversation_id = ?"
            params.append(conversation_id)
        sql += " ORDER BY updated_at DESC"
        rows = self._get_conn().execute(sql, params).fetchall()
        res = [self._row_to_loop(r) for r in rows]
        self._cache[cache_key] = res
        return res

    def build_backfill_summary(
        self,
        workspace_paths: list[str] | None = None,
        limit: int = 5,
        max_chars: int = 750,
    ) -> str:
        """Render a token-budgeted compact backfill block for SessionStart injection."""
        ws_key = tuple(workspace_paths or ())
        cache_key = ("backfill", self._version, ws_key, limit, max_chars)
        if cache_key in self._cache:
            return self._cache[cache_key]

        memories = self.search_memories(query="", limit=limit, compact=True, snippet_chars=88)
        active_loops = self.list_active_loops()
        if not memories and not active_loops:
            return ""

        lines: list[str] = ["[Memory Backfill]"]
        total_len = len(lines[0])
        for m in memories:
            pin = "*" if m.get("pin") else ""
            entry = f"- [{m['id']}|{m['cat']}{pin}] {m['title']}: {m['snippet']}"
            if total_len + len(entry) + 1 > max_chars:
                break
            lines.append(entry)
            total_len += len(entry) + 1

        for lp in active_loops[:2]:
            entry = (
                f"- [LOOP {lp['loop_id']}] {lp['state']} "
                f"({lp['current_step']}/{len(lp['steps'])}) { _truncate(lp['goal'], 60) }"
            )
            if total_len + len(entry) + 1 > max_chars:
                break
            lines.append(entry)
            total_len += len(entry) + 1

        out = "\n".join(lines)
        self._cache[cache_key] = out
        return out

    def _export_markdown_index(self) -> None:
        index_path = self.db_path.parent / "MEMORY_INDEX.md"
        rows = self._get_conn().execute(
            "SELECT id, category, scope, title, content, pinned FROM memories ORDER BY pinned DESC, updated_at DESC LIMIT 100"
        ).fetchall()
        lines = ["# Persistent Memory Index", "", f"_Updated: {_utc_now()}_", ""]
        for r in rows:
            pin = "PIN " if r["pinned"] else ""
            lines.append(
                f"- **{pin}[{r['id']}] ({r['category']}/{r['scope']}) {r['title']}**: {_truncate(r['content'], 180)}"
            )
        index_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    @staticmethod
    def _row_to_memory(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "scope": row["scope"],
            "category": row["category"],
            "title": row["title"],
            "content": row["content"],
            "tags": json.loads(row["tags"]),
            "pinned": bool(row["pinned"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "access_count": row["access_count"],
        }

    @staticmethod
    def _row_to_loop(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "loop_id": row["loop_id"],
            "conversation_id": row["conversation_id"],
            "goal": row["goal"],
            "state": row["state"],
            "steps": json.loads(row["steps_json"]),
            "current_step": row["current_step"],
            "retry_count": row["retry_count"],
            "max_retries": row["max_retries"],
            "last_error": row["last_error"],
            "last_reflection": row["last_reflection"],
            "updated_at": row["updated_at"],
        }
