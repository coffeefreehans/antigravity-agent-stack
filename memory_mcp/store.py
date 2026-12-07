"""Persistent Memory + Agentic Loop Checkpoint Store backed by SQLite (FTS5).

Stores cross-session memories and long-running loop state machines so Antigravity
conversations survive restarts, expose searchable context, and enforce reflection
before retries.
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


class MemoryStore:
    """Thread-safe/process-safe SQLite store with optional FTS5 full-text indexing."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        self.db_path = Path(db_path) if db_path else default_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.fts_enabled = False
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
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
    ) -> dict[str, Any]:
        now = _utc_now()
        mid = memory_id or str(uuid.uuid4())[:8]
        tags_list = tags or []
        tags_json = json.dumps(tags_list, ensure_ascii=False)
        pinned_int = 1 if pinned else 0

        with self._connect() as conn:
            existing = conn.execute("SELECT id, created_at FROM memories WHERE id = ?", (mid,)).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE memories
                    SET scope = ?, category = ?, title = ?, content = ?, tags = ?, pinned = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (scope, category, title, content, tags_json, pinned_int, now, mid),
                )
            else:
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

        self._export_markdown_index()
        return self.get_memory(mid) or {"id": mid, "title": title}

    def get_memory(self, memory_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
        return self._row_to_memory(row) if row else None

    def search_memories(
        self,
        query: str = "",
        category: str | None = None,
        scope: str | None = None,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        query = query.strip()
        with self._connect() as conn:
            if query and self.fts_enabled:
                # Escape double quotes in FTS5 query and search token-wise
                tokens = [t.replace('"', '""') for t in query.split() if t.strip()]
                fts_query = " OR ".join(f'"{t}"' for t in tokens) if tokens else f'"{query}"'
                sql = """
                    SELECT m.*
                    FROM memories_fts f
                    JOIN memories m ON m.id = f.id
                    WHERE memories_fts MATCH ?
                """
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
                sql = "SELECT * FROM memories WHERE 1=1"
                params = []
                if query:
                    like = f"%{query}%"
                    sql += " AND (title LIKE ? OR content LIKE ? OR tags LIKE ?)"
                    params.extend([like, like, like])
                if category:
                    sql += " AND category = ?"
                    params.append(category)
                if scope:
                    sql += " AND scope = ?"
                    params.append(scope)
                sql += " ORDER BY pinned DESC, updated_at DESC LIMIT ?"
                params.append(limit)
                rows = conn.execute(sql, params).fetchall()

            ids = [r["id"] for r in rows]
            if ids:
                placeholders = ",".join("?" for _ in ids)
                conn.execute(
                    f"UPDATE memories SET access_count = access_count + 1 WHERE id IN ({placeholders})",
                    ids,
                )

        return [self._row_to_memory(r) for r in rows]

    def forget_memory(self, memory_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
            if self.fts_enabled:
                conn.execute("DELETE FROM memories_fts WHERE id = ?", (memory_id,))
            deleted = cur.rowcount > 0
        if deleted:
            self._export_markdown_index()
        return deleted

    def list_by_tag(self, tag: str, limit: int = 20) -> list[dict[str, Any]]:
        return self.search_memories(query=tag, limit=limit)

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

        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO task_loops
                (loop_id, conversation_id, goal, state, steps_json, current_step, retry_count, max_retries, last_error, last_reflection, updated_at)
                VALUES (?, ?, ?, ?, ?, 0, 0, ?, '', '', ?)
                """,
                (lid, conversation_id, goal, state, json.dumps(step_objs, ensure_ascii=False), max_retries, now),
            )
        return self.get_loop(lid) or {"loop_id": lid}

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
        with self._connect() as conn:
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
                    error_msg or existing["last_error"],
                    reflection or existing["last_reflection"],
                    now,
                    loop_id,
                ),
            )
        return self.get_loop(loop_id) or existing

    def get_loop(self, loop_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM task_loops WHERE loop_id = ?", (loop_id,)).fetchone()
        return self._row_to_loop(row) if row else None

    def list_active_loops(self, conversation_id: str | None = None) -> list[dict[str, Any]]:
        placeholders = ",".join("?" for _ in ACTIVE_LOOP_STATES)
        sql = f"SELECT * FROM task_loops WHERE state IN ({placeholders})"
        params: list[Any] = list(ACTIVE_LOOP_STATES)
        if conversation_id:
            sql += " AND conversation_id = ?"
            params.append(conversation_id)
        sql += " ORDER BY updated_at DESC"
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_loop(r) for r in rows]

    def build_backfill_summary(self, workspace_paths: list[str] | None = None, limit: int = 8) -> str:
        """Render a concise context backfill block for SessionStart injection."""
        memories = self.search_memories(query="", limit=limit)
        active_loops = self.list_active_loops()
        if not memories and not active_loops:
            return ""

        lines: list[str] = ["[Persistent Memory Backfill]"]
        if workspace_paths:
            lines.append(f"Workspace: {', '.join(workspace_paths)}")
        if memories:
            lines.append("Key Cross-Session Memories:")
            for m in memories:
                pin = "[PIN] " if m["pinned"] else ""
                tags = f" ({', '.join(m['tags'])})" if m["tags"] else ""
                lines.append(f"- {pin}[{m['id']}|{m['category']}] {m['title']}{tags}: {m['content']}")
        if active_loops:
            lines.append("Active Long-Running Loops:")
            for lp in active_loops[:3]:
                lines.append(
                    f"- [{lp['loop_id']}] state={lp['state']} step={lp['current_step']}/{len(lp['steps'])} "
                    f"retries={lp['retry_count']}/{lp['max_retries']} goal={lp['goal']}"
                )
        lines.append("Use agent-memory MCP tools (`memory_search`, `memory_save`, `loop_checkpoint`) to query or update state.")
        return "\n".join(lines)

    def _export_markdown_index(self) -> None:
        index_path = self.db_path.parent / "MEMORY_INDEX.md"
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM memories ORDER BY pinned DESC, updated_at DESC LIMIT 100"
            ).fetchall()
        lines = ["# Persistent Memory Index", "", f"_Updated: {_utc_now()}_", ""]
        for r in rows:
            m = self._row_to_memory(r)
            pin = "PINNED " if m["pinned"] else ""
            lines.append(f"- **{pin}[{m['id']}] ({m['category']}/{m['scope']}) {m['title']}**: {m['content']}")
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
