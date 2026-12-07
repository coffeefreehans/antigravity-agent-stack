"""Standard MCP Server (mcp 2.x MCPServer) exposing Tools, Resources, and Prompts.

v0.2.0 token & latency optimizations:
- Progressive recall: `memory_search` defaults to `compact=True` (snippets only);
  call `memory_get(memory_id)` to fetch full text on demand.
- Compact JSON serialization (no indentation bloat) for resources.
- Concise tool descriptions to minimize fixed per-turn system prompt overhead.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp.server.mcpserver import MCPServer
from memory_mcp.store import MemoryStore

mcp = MCPServer(
    name="agent-stack-memory",
    instructions=(
        "Cross-session memory & loop checkpoint server. "
        "Use compact memory_search first, memory_get(id) for details, memory_save for durable facts."
    ),
)

_store: MemoryStore | None = None


def get_store() -> MemoryStore:
    global _store
    if _store is None:
        _store = MemoryStore()
    return _store


def _compact_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


# ---------------------------------------------------------------------------
# 1. MCP TOOLS
# ---------------------------------------------------------------------------


@mcp.tool()
def memory_save(
    title: str,
    content: str,
    category: str = "fact",
    tags: list[str] | None = None,
    scope: str = "global",
    pinned: bool = False,
    memory_id: str | None = None,
) -> dict[str, Any]:
    """Save or update a persistent memory entry."""
    saved = get_store().upsert_memory(
        title=title,
        content=content,
        category=category,
        tags=tags,
        scope=scope,
        pinned=pinned,
        memory_id=memory_id,
    )
    return {"id": saved["id"], "title": saved["title"], "pinned": saved["pinned"]}


@mcp.tool()
def memory_search(
    query: str = "",
    category: str | None = None,
    scope: str | None = None,
    limit: int = 6,
    compact: bool = True,
) -> list[dict[str, Any]]:
    """Search memories (compact snippets by default; pass compact=False or call memory_get for full text)."""
    return get_store().search_memories(
        query=query, category=category, scope=scope, limit=limit, compact=compact
    )


@mcp.tool()
def memory_get(memory_id: str) -> dict[str, Any]:
    """Fetch full content and metadata of a single memory by ID."""
    item = get_store().get_memory(memory_id)
    return item if item is not None else {"error": f"Memory not found: {memory_id}"}


@mcp.tool()
def memory_forget(memory_id: str) -> dict[str, Any]:
    """Delete a memory entry by ID."""
    return {"deleted": get_store().forget_memory(memory_id), "memory_id": memory_id}


@mcp.tool()
def loop_start(
    goal: str,
    steps: list[str],
    conversation_id: str = "",
    max_retries: int = 3,
    loop_id: str | None = None,
) -> dict[str, Any]:
    """Start a tracked autonomous loop checkpoint guarded by the Stop hook."""
    lp = get_store().start_loop(
        goal=goal,
        steps=steps,
        conversation_id=conversation_id,
        max_retries=max_retries,
        loop_id=loop_id,
    )
    return {"loop_id": lp["loop_id"], "state": lp["state"], "steps": len(lp["steps"])}


@mcp.tool()
def loop_checkpoint(
    loop_id: str,
    state: str,
    current_step: int | None = None,
    reflection: str = "",
    error_msg: str = "",
    mark_step_done: bool = False,
) -> dict[str, Any]:
    """Update loop state (PLANNING/EXECUTING/VERIFYING/REFLECTING/DONE/FAILED)."""
    lp = get_store().checkpoint_loop(
        loop_id=loop_id,
        state=state,
        current_step=current_step,
        reflection=reflection,
        error_msg=error_msg,
        mark_step_done=mark_step_done,
    )
    return {
        "loop_id": lp["loop_id"],
        "state": lp["state"],
        "step": lp["current_step"],
        "retries": lp["retry_count"],
    }


@mcp.tool()
def loop_status(conversation_id: str | None = None) -> list[dict[str, Any]]:
    """List active autonomous loops."""
    return [
        {
            "loop_id": lp["loop_id"],
            "state": lp["state"],
            "step": f"{lp['current_step']}/{len(lp['steps'])}",
            "goal": lp["goal"],
        }
        for lp in get_store().list_active_loops(conversation_id=conversation_id)
    ]


# ---------------------------------------------------------------------------
# 2. MCP RESOURCES
# ---------------------------------------------------------------------------


@mcp.resource("memory://index", mime_type="text/markdown")
def read_memory_index() -> str:
    """Compact token-budgeted summary of pinned memories and active loops."""
    return get_store().build_backfill_summary(limit=10, max_chars=1200) or "[Memory Backfill]\n(empty)"


@mcp.resource("memory://recent", mime_type="application/json")
def read_recent_memories() -> str:
    """Recent memories in compact JSON."""
    return _compact_json(get_store().search_memories(query="", limit=10, compact=True))


@mcp.resource("memory://topic/{tag}", mime_type="application/json")
def read_memories_by_tag(tag: str) -> str:
    """Compact JSON memories matching a tag/topic."""
    return _compact_json(get_store().list_by_tag(tag=tag, limit=15, compact=True))


@mcp.resource("loop://active", mime_type="application/json")
def read_active_loops() -> str:
    """Compact JSON snapshot of active loops."""
    return _compact_json(get_store().list_active_loops())


# ---------------------------------------------------------------------------
# 3. MCP PROMPTS
# ---------------------------------------------------------------------------


@mcp.prompt()
def memory_bootstrap_prompt(project_name: str) -> str:
    """Bootstrap project context from persistent memory."""
    return (
        f"Project '{project_name}': call `memory_search(query='{project_name}')` first; "
        "fetch details only via `memory_get(id)`. Save durable decisions with `memory_save`."
    )


@mcp.prompt()
def reflection_review_prompt(task_goal: str, error_summary: str) -> str:
    """Enforce root-cause reflection before retrying a failed step."""
    return (
        f"Goal: {task_goal}\nFailure: {error_summary}\n"
        "Diagnose root cause, call `loop_checkpoint(state='REFLECTING', reflection=...)`, then execute revised fix."
    )


@mcp.prompt()
def multi_agent_handoff_prompt(role: str, upstream_summary: str) -> str:
    """Concise structured handoff between specialist agents."""
    return (
        f"Role: {role}\nContext: {upstream_summary}\n"
        "Verify directly against files, stay within scope, return concise findings + risks."
    )


if __name__ == "__main__":
    mcp.run(transport="stdio")
