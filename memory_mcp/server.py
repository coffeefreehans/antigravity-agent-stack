"""Standard MCP Server (mcp 2.x MCPServer) exposing Tools, Resources, and Prompts.

Implements all three MCP primitives to demonstrate how Model Context Protocol
separates model-controlled Tools, host-controlled Resources, and user/workflow Prompts.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

# Allow running directly as `python server.py` without installing as a package
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp.server.mcpserver import MCPServer
from memory_mcp.store import MemoryStore

mcp = MCPServer(
    name="agent-memory",
    instructions=(
        "Cross-session persistent memory and autonomous loop state machine server. "
        "Query memory_search before making assumptions about user preferences or past decisions, "
        "and persist durable outcomes with memory_save."
    ),
)

_store: MemoryStore | None = None


def get_store() -> MemoryStore:
    global _store
    if _store is None:
        _store = MemoryStore()
    return _store


# ---------------------------------------------------------------------------
# 1. MCP TOOLS (Model-controlled actions with typed schemas)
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
    """Save or update a cross-session persistent memory entry indexed by SQLite FTS5."""
    return get_store().upsert_memory(
        title=title,
        content=content,
        category=category,
        tags=tags,
        scope=scope,
        pinned=pinned,
        memory_id=memory_id,
    )


@mcp.tool()
def memory_search(
    query: str = "",
    category: str | None = None,
    scope: str | None = None,
    limit: int = 8,
) -> list[dict[str, Any]]:
    """Search cross-session memories using FTS5 full-text ranking (or empty query for recent/pinned)."""
    return get_store().search_memories(query=query, category=category, scope=scope, limit=limit)


@mcp.tool()
def memory_forget(memory_id: str) -> dict[str, Any]:
    """Delete an obsolete or incorrect memory entry by its ID."""
    deleted = get_store().forget_memory(memory_id)
    return {"deleted": deleted, "memory_id": memory_id}


@mcp.tool()
def loop_start(
    goal: str,
    steps: list[str],
    conversation_id: str = "",
    max_retries: int = 3,
    loop_id: str | None = None,
) -> dict[str, Any]:
    """Start a tracked long-running Agentic Loop checkpoint in SQLite."""
    return get_store().start_loop(
        goal=goal,
        steps=steps,
        conversation_id=conversation_id,
        max_retries=max_retries,
        loop_id=loop_id,
    )


@mcp.tool()
def loop_checkpoint(
    loop_id: str,
    state: str,
    current_step: int | None = None,
    reflection: str = "",
    error_msg: str = "",
    mark_step_done: bool = False,
) -> dict[str, Any]:
    """Transition an active Agentic Loop state (PLANNING/EXECUTING/VERIFYING/REFLECTING/DONE/FAILED)."""
    return get_store().checkpoint_loop(
        loop_id=loop_id,
        state=state,
        current_step=current_step,
        reflection=reflection,
        error_msg=error_msg,
        mark_step_done=mark_step_done,
    )


@mcp.tool()
def loop_status(conversation_id: str | None = None) -> list[dict[str, Any]]:
    """Inspect active autonomous task loops and their retry/reflection state."""
    return get_store().list_active_loops(conversation_id=conversation_id)


# ---------------------------------------------------------------------------
# 2. MCP RESOURCES (Host/Application-controlled read-only context URIs)
# ---------------------------------------------------------------------------


@mcp.resource("memory://index", mime_type="text/markdown")
def read_memory_index() -> str:
    """Read-only backfill summary of pinned memories and active autonomous loops."""
    summary = get_store().build_backfill_summary(limit=15)
    return summary or "# Persistent Memory Index\n\n(No memories saved yet.)"


@mcp.resource("memory://recent", mime_type="application/json")
def read_recent_memories() -> str:
    """Most recently updated persistent memories as JSON."""
    items = get_store().search_memories(query="", limit=10)
    return json.dumps(items, ensure_ascii=False, indent=2)


@mcp.resource("memory://topic/{tag}", mime_type="application/json")
def read_memories_by_tag(tag: str) -> str:
    """Parameterized resource template returning memories matching a tag/topic."""
    items = get_store().list_by_tag(tag=tag, limit=20)
    return json.dumps(items, ensure_ascii=False, indent=2)


@mcp.resource("loop://active", mime_type="application/json")
def read_active_loops() -> str:
    """Read-only snapshot of active Agentic Loop checkpoints."""
    return json.dumps(get_store().list_active_loops(), ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# 3. MCP PROMPTS (Reusable server-provided orchestration templates)
# ---------------------------------------------------------------------------


@mcp.prompt()
def memory_bootstrap_prompt(project_name: str) -> str:
    """Prompt template to backfill context at the start of a project session."""
    return (
        f"Before proposing changes for project '{project_name}', read the resource `memory://index` "
        "or call `memory_search` to load prior decisions, conventions, and active loops. "
        "At task completion, persist durable decisions using `memory_save`."
    )


@mcp.prompt()
def reflection_review_prompt(task_goal: str, error_summary: str) -> str:
    """Prompt template enforcing root-cause reflection before retrying a failed step."""
    return (
        f"Goal: {task_goal}\n"
        f"Observed Failure: {error_summary}\n"
        "Do NOT repeat the identical action. Diagnose the root cause, state the hypothesis, "
        "record it via `loop_checkpoint(state='REFLECTING', reflection=...)`, then execute a revised fix and verify."
    )


@mcp.prompt()
def multi_agent_handoff_prompt(role: str, upstream_summary: str) -> str:
    """Standardized context handoff prompt between specialized agents."""
    return (
        f"You are acting as specialist role: {role}.\n"
        f"Upstream Handoff Context:\n{upstream_summary}\n\n"
        "Verify inputs against workspace files directly, complete only your scoped deliverable, "
        "and return concise structured findings plus any risks."
    )


if __name__ == "__main__":
    mcp.run(transport="stdio")
