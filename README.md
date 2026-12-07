# Antigravity Agent Stack

A portable **Antigravity Plugin** + reference architecture equipping Antigravity with five core agent engineering capabilities—without modifying Antigravity internals:

1. **Minimal Agent Closed-Loop (`01_minimal_agent/agent_loop.py`, `sdk_quickstart.py`)**
   - Model invocation -> JSON-Schema tool binding -> execution -> observation loop.
   - Includes a deterministic `ScriptedModel` for offline testing and a Google Antigravity SDK starter.

2. **Cross-Session Persistent Memory (`memory_mcp/store.py` + `hooks/memory-backfill.py`)**
   - SQLite FTS5 full-text memory index (stored in `$PLUGIN_DATA/memory.db` or `~/.gemini/antigravity/memory_store/memory.db`) plus readable `MEMORY_INDEX.md`.
   - `SessionStart` hook (`hooks/memory-backfill.py`) automatically injects pinned/recent memories and active loop state into every new Antigravity conversation.

3. **Autonomous Agentic Loops (`03_agentic_loop/state_machine.py` + `hooks/loop-guard.py`)**
   - Explicit `PLANNING -> EXECUTING -> VERIFYING -> REFLECTING -> DONE/FAILED` state machine requiring root-cause reflection before retrying failures.
   - `Stop` hook (`hooks/loop-guard.py`) guards conversations that explicitly start a tracked loop via `loop_start`, while leaving regular Q&A conversations completely unaffected.

4. **Standard 3-Primitive MCP Server (`memory_mcp/server.py`, registered in `mcp_config.json` as `agent-stack-memory`)**
   - Built with `mcp>=2.0.0` (`MCPServer`) over `stdio`:
     - **Tools**: `memory_save`, `memory_search` (compact progressive recall), `memory_get`, `memory_forget`, `loop_start`, `loop_checkpoint`, `loop_status`
     - **Resources**: `memory://index`, `memory://recent`, `memory://topic/{tag}`, `loop://active`
     - **Prompts**: `memory_bootstrap_prompt`, `reflection_review_prompt`, `multi_agent_handoff_prompt`

   | Dimension | Traditional REST / RPC API | Model Context Protocol (MCP) |
   | --- | --- | --- |
   | Discovery | Static OpenAPI / hardcoded SDK | Dynamic `initialize` negotiation + `tools/list`, `resources/list`, `prompts/list` |
   | Control Split | App hardcodes every call | **Tools** (Model-driven), **Resources** (Host-driven), **Prompts** (User/Workflow-driven) |
   | Session & Transport | Mostly stateless HTTP request/response | Stateful bidirectional JSON-RPC 2.0 over `stdio` or Streamable HTTP |
   | Context Mounting | Manual prompt concatenation | Native `resource://` URIs + templates (`memory://topic/{tag}`) |
   | Governance | Per-API bespoke auth/wrappers | Host-mediated policies (`allow`/`deny`/`ask`) & tool filtering |

5. **Multi-Agent Orchestration (`05_multi_agent/antigravity_workflow.py`, `orchestrator.py`, `skills/agentic-memory-loop/SKILL.md`)**
   - Ready-to-run `run_workflow` pipeline (`Planner -> parallel Workers -> Verifier-Synthesizer`) and standalone `MultiAgentPipeline` (`HandoffPacket` + `Blackboard`).

---

## Installation (For Any User)

### Prerequisites
- Python 3.10+ (`python` available on `PATH`)
- Antigravity (`agy` CLI / Antigravity 2.0 / IDE)

### Install in 2 Steps

```bash
# 1. Install the only runtime dependency
pip install mcp

# 2. Clone and install as an Antigravity plugin
git clone https://github.com/coffeefreehans/antigravity-agent-stack.git
agy plugin install ./antigravity-agent-stack
```

Verify installation:

```bash
agy plugin list
agy mcp list
```

> Or validate directly against GitHub before installing:
> ```bash
> agy plugin validate https://github.com/coffeefreehans/antigravity-agent-stack --strict
> ```

---

## Running Tests & Benchmarks

See [`BENCHMARK.md`](./BENCHMARK.md) for the full v0.1.0 vs v0.2.0 speed and token comparison.

```bash
pip install pytest
pytest tests/ -v
python benchmarks/bench_compare.py
```
