---
name: agentic-memory-loop
description: >-
  Cross-session persistent memory, reflection loops, and multi-agent routing.
  Use when recalling/saving durable context, running verified multi-step tasks,
  or orchestrating subagents/workflows.
---

# Agentic Memory, Loop & Multi-Agent Protocol

## 1. Persistent Memory (`agent-stack-memory`)
- `SessionStart` injects `[Memory Backfill]`.
- Recall progressively: `memory_search(query=...)` returns compact snippets -> call `memory_get(memory_id)` only for needed full entries.
- Save durable decisions/preferences/lessons via `memory_save(title, content, category, tags, pinned)`.

## 2. Autonomous Loop (`PLAN -> EXECUTE -> VERIFY -> REFLECT`)
- Start long tasks with `loop_start(goal, steps, conversation_id)` (`Stop` hook prevents premature exit).
- Verify each step objectively before advancing.
- On failure: never repeat the same call; log root cause via `loop_checkpoint(loop_id, state="REFLECTING", error_msg, reflection)` first, then retry.
- Finish cleanly with `loop_checkpoint(loop_id, state="DONE", mark_step_done=True)`.

## 3. Multi-Agent Routing
- Single specialist: `invoke_subagent`.
- Parallel/DAG fan-out: `run_workflow` (route leaf workers to `model="flash"`, pass compact summaries upstream).
- Open-ended board collaboration: `/swarm`.
