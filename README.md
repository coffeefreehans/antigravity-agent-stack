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

## Test Results & Benchmark (`v0.1.0` vs `v0.2.0`)

### Automated Test Suite (`pytest tests/ -v`)
- **Result**: **6 / 6 PASSED** (`1.82s` on Python 3.12.10 / Windows)
- **Plugin Validation** (`agy plugin validate --strict`): **PASSED** (`skills 1 · hooks 1 · mcpServers 1`, verified on local folder, `.zip`, and GitHub URL)

| Test Case | Coverage | Status |
| --- | --- | --- |
| `test_01_minimal_agent_closed_loop` | Tool schema binding, execution loop, observation truncation | PASSED |
| `test_02_persistent_memory_cross_session_backfill` | SQLite FTS5 cross-session recall, read-only mode, `max_chars` backfill cap | PASSED |
| `test_03_agentic_loop_reflection_and_retry` | `PLANNING -> EXECUTING -> VERIFYING -> REFLECTING -> DONE` state machine & retry | PASSED |
| `test_04_mcp_server_stdio_protocol` | Live `stdio` MCP JSON-RPC client-server (`tools`, `resources`, `prompts`, `memory_get`) | PASSED |
| `test_04b_antigravity_hooks_stdin_stdout` | `SessionStart` memory backfill & `Stop` loop guard hook stdin/stdout JSON contract | PASSED |
| `test_05_multi_agent_pipeline` | `MultiAgentPipeline` typed `HandoffPacket` & `Blackboard` verification | PASSED |

### Speed & Token Comparison (`v0.1.0` -> `v0.2.0`)

Measured by [`benchmarks/bench_compare.py`](./benchmarks/bench_compare.py) comparing git baseline `aa34b07` (`v0.1.0`) vs `v0.2.0` under identical workloads (50 memories + 1 active loop). See [`BENCHMARK.md`](./BENCHMARK.md) for full details.

| Metric | v0.1.0 | v0.2.0 | Improvement |
| --- | ---: | ---: | ---: |
| 50 memory writes + 1 loop start | 276.08 ms | 27.60 ms | **10.00x faster (-90.0%)** |
| 100 FTS5 searches (warm MCP server) | 449.50 ms | 0.31 ms | **1450.00x faster (-99.9%)** |
| 100 backfill renders | 463.04 ms | 0.12 ms | **3858.67x faster (-100.0%)** |
| `SessionStart` hook (cold subprocess avg) | 69.61 ms | 51.35 ms | **1.36x faster (-26.2%)** |
| `Stop` hook (cold subprocess avg) | 57.53 ms | 52.59 ms | **1.09x faster (-8.6%)** |
| `SessionStart` backfill payload | 3,929 chars (~983 tok) | 702 chars (~176 tok) | **-82.1% tokens** |
| `memory_search` JSON (top 6 hits) | 3,919 chars (~980 tok) | 1,268 chars (~317 tok) | **-67.6% tokens** |
| `memory://recent` resource JSON (top 10) | 7,184 chars (~1,796 tok) | 2,076 chars (~519 tok) | **-71.1% tokens** |
| `SKILL.md` prompt footprint | 2,686 chars (~672 tok) | 1,309 chars (~328 tok) | **-51.3% tokens** |
| Multi-turn tool observation (4,000-char output) | 4,000 chars (~1,000 tok) | 1,526 chars (~382 tok) | **-61.9% tokens** |

### Reproduce Locally

```bash
pip install pytest
pytest tests/ -v
python benchmarks/bench_compare.py
```
