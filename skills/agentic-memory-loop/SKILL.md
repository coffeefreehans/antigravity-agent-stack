---
name: agentic-memory-loop
description: >-
  Cross-session persistent memory, autonomous reflection loops, and multi-agent
  orchestration protocol for Antigravity. Activate when recalling prior session
  decisions, saving durable preferences/facts, running long multi-step tasks
  requiring retry/verification, or coordinating specialized subagents/workflows.
---

# Agentic Memory, Autonomous Loop & Multi-Agent Protocol

## 1. Cross-Session Persistent Memory (`agent-stack-memory` MCP)

The `SessionStart` hook (`hooks/memory-backfill.py`) automatically injects top
pinned and recent memories when a conversation starts. In addition:

1. **Recall on demand**: Before making assumptions about project architecture,
   user preferences, or prior decisions, call `memory_search(query=...)` or read
   MCP resource `memory://index`.
2. **Save durable facts**: Whenever the user states a standing preference, an
   architecture decision is finalized, or a subtle bug root cause is uncovered,
   call `memory_save(title=..., content=..., category=..., tags=[...])`.
   - Categories: `preference`, `decision`, `fact`, `lesson`, `project`.
   - Set `pinned=True` only for critical cross-project rules or core context.

## 2. Long-Running Autonomous Loop (`PLAN -> EXECUTE -> VERIFY -> REFLECT`)

For multi-step engineering tasks that must survive errors and enforce verification:

1. **Initialize**: Call `loop_start(goal=..., steps=[...], conversation_id=<id>)`.
   This registers an active checkpoint guarded by the `Stop` hook.
2. **Execute & Verify**: After each step, run an objective verification command
   (tests, lint, MCP/CLI probe). Only mark a step done when verified.
3. **Reflect on Failure**: Never repeat the exact same failing call. On failure,
   call `loop_checkpoint(loop_id=..., state="REFLECTING", error_msg=..., reflection="<root cause + revised plan>")`
   before retrying.
4. **Close Cleanly**: When all steps pass verification, call
   `loop_checkpoint(loop_id=..., state="DONE", mark_step_done=True)` so the
   `Stop` hook allows clean completion.

## 3. Multi-Agent Orchestration Selection

Choose the right Antigravity native mechanism:

- **Single specialist delegation**: Use `invoke_subagent` (e.g., `research`,
  `browser`, or custom `define_subagent`).
- **Code-driven DAG / parallel fan-out + schema validation**: Use `run_workflow`
  with `phase()`, `parallel()`, `pipeline()`, `workspace="branch"` (for parallel
  writers), and strict JSON `schema`. See `05_multi_agent/antigravity_workflow.py`.
- **Interactive multi-role collaboration board**: Use `/swarm` (`swarm` tool)
  when workers should converse on a shared board and iterate asynchronously.
