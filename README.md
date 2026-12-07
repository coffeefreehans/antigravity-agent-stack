<div align="center">

<img src="./assets/logo.svg" width="84" height="84" alt="Antigravity Agent Stack Logo" />

# Antigravity Agent Stack

**A portable Antigravity plugin & reference stack for persistent memory, autonomous reflection loops, 3-primitive MCP, and multi-agent workflows—with zero core modifications.**

<p>
  <a href="./README.md"><strong>English</strong></a> ·
  <a href="./README.zh-CN.md">简体中文</a> ·
  <a href="./BENCHMARK.md">Benchmarks</a>
</p>

<p>
  <img src="https://img.shields.io/badge/version-0.2.0-0ea5e9?style=flat-square" alt="Version 0.2.0" />
  <img src="https://img.shields.io/badge/python-3.10%2B-3776ab?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/MCP-2.0%2B%20(3%20Primitives)-8b5cf6?style=flat-square" alt="MCP 2.0+" />
  <img src="https://img.shields.io/badge/tests-6%2F6%20passed-10b981?style=flat-square" alt="Tests 6/6 passed" />
  <img src="https://img.shields.io/badge/agy%20validate--strict-passed-10b981?style=flat-square" alt="agy plugin validate passed" />
  <a href="./LICENSE"><img src="https://img.shields.io/badge/license-MIT-64748b?style=flat-square" alt="MIT License" /></a>
</p>

</div>

---

> [!TIP]
> **Zero-Kernel-Touch Architecture:** Everything installs cleanly as a standard Antigravity user plugin (`plugin.json` + `hooks.json` + `mcp_config.json` + `skills/`), using relative paths, `PLUGIN_ROOT`, and `PLUGIN_DATA` across Windows, macOS, and Linux.

## Architecture Overview

```mermaid
flowchart LR
    NewChat["New Antigravity Session"] -->|"SessionStart Hook (ro, <=750 chars)"| Backfill["memory-backfill.py"]
    Backfill -->|"Inject [Memory Backfill]"| Agent["Antigravity Agent"]
    Agent <-->|"stdio MCP: Tools / Resources / Prompts"| MCP["agent-stack-memory MCP"]
    MCP <-->|"WAL + FTS5 + Versioned Cache"| DB[("SQLite memory.db")]
    Agent -->|"Stop Hook (if loop_start active)"| Guard["loop-guard.py"]
    Guard -->|"Require verify & DONE"| Agent
    Agent -->|"run_workflow / parallel flash"| Multi["Multi-Agent Pipeline"]
```

---

## What's Inside (5 Core Agent Capabilities)

| # | Capability | Implementation | Key Highlights |
| :-: | --- | --- | --- |
| **1** | **Minimal Agent Loop** | [`01_minimal_agent/`](./01_minimal_agent/agent_loop.py) | Typed JSON-Schema `ToolRegistry`, `run_agent_loop`, observation clipping (`1,500` chars), rolling history compaction, plus [SDK starter](./01_minimal_agent/sdk_quickstart.py). |
| **2** | **Persistent Memory** | [`memory_mcp/store.py`](./memory_mcp/store.py)<br/>[`hooks/memory-backfill.py`](./hooks/memory-backfill.py) | SQLite **FTS5** index + readable `MEMORY_INDEX.md` + automatic `SessionStart` context backfill across sessions. |
| **3** | **Autonomous Loops** | [`03_agentic_loop/`](./03_agentic_loop/state_machine.py)<br/>[`hooks/loop-guard.py`](./hooks/loop-guard.py) | Explicit `PLANNING -> EXECUTING -> VERIFYING -> REFLECTING -> DONE/FAILED` state machine + `Stop` hook guarding tracked loops against premature exit. |
| **4** | **Standard MCP Server** | [`memory_mcp/server.py`](./memory_mcp/server.py)<br/>[`mcp_config.json`](./mcp_config.json) | Exposes all 3 MCP primitives (**7 Tools**, **4 Resources**, **3 Prompts**) with progressive recall (`memory_search` snippets -> `memory_get`). |
| **5** | **Multi-Agent System** | [`05_multi_agent/`](./05_multi_agent/antigravity_workflow.py)<br/>[`SKILL.md`](./skills/agentic-memory-loop/SKILL.md) | Native `run_workflow` pipeline (`Planner -> flash Parallel Workers -> Verifier-Synthesizer`) + standalone `MultiAgentPipeline` (`HandoffPacket` + `Blackboard`). |

<details>
<summary><strong>MCP vs Traditional REST / RPC API (Why MCP Matters)</strong></summary>

| Dimension | Traditional REST / RPC API | Model Context Protocol (MCP) |
| --- | --- | --- |
| **Discovery** | Static OpenAPI / hardcoded SDK | Dynamic `initialize` capability negotiation + `tools/list`, `resources/list`, `prompts/list` |
| **Control Split** | App hardcodes every call | **Tools** (Model-driven), **Resources** (Host-driven), **Prompts** (User/Workflow-driven) |
| **Transport & State** | Mostly stateless HTTP request/response | Stateful bidirectional JSON-RPC 2.0 over `stdio` or Streamable HTTP |
| **Context Mounting** | Manual prompt string concatenation | Native `resource://` URIs + parameterized templates (`memory://topic/{tag}`) |
| **Governance** | Per-API bespoke wrappers | Host-mediated policies (`allow`/`deny`/`ask`) & tool filtering |

</details>

---

## Quickstart (2 Steps)

### Prerequisites
- Python **3.10+** (`python` on `PATH`)
- Antigravity (`agy` CLI / Antigravity 2.0 / IDE)

### Install

```bash
# 1. Install the only runtime dependency
pip install mcp

# 2. Clone and install as an Antigravity plugin
git clone https://github.com/coffeefreehans/antigravity-agent-stack.git
agy plugin install ./antigravity-agent-stack
```

> [!NOTE]
> On Windows, if `agy plugin install` hits a transient directory-rename lock (`Access is denied`), copy the cloned folder directly to `~/.gemini/config/plugins/antigravity-agent-stack`.

Verify installation & remote manifest:

```bash
agy plugin list
agy mcp list
agy plugin validate https://github.com/coffeefreehans/antigravity-agent-stack --strict
```

### Everyday Usage (In a New Conversation)
- **Cross-session memory**: *"Use `memory_save` (`pinned=true`) to remember that this project uses pytest and concise answers."* -> Open a brand-new conversation and ask *"What are my project conventions?"* (`SessionStart` auto-backfills it).
- **Verified autonomous loop**: *"Call `loop_start` for this task, verify every step, record root causes via `loop_checkpoint(state='REFLECTING')` before retrying, and mark `DONE` only after tests pass."*
- **Multi-agent workflow**: *"Run `05_multi_agent/antigravity_workflow.py` via `run_workflow` for `<goal>`."*

---

## Verified Tests & Benchmarks (`v0.1.0` -> `v0.2.0`)

| Benchmark Metric (50 memories + 1 active loop) | `v0.1.0` | `v0.2.0` | Improvement |
| --- | ---: | ---: | ---: |
| 50 memory writes + 1 loop start | 276.08 ms | 27.60 ms | **10.00x faster (-90.0%)** |
| 100 FTS5 searches (warm MCP server) | 449.50 ms | 0.31 ms | **1450.00x faster (-99.9%)** |
| 100 backfill renders | 463.04 ms | 0.12 ms | **3858.67x faster (-100.0%)** |
| `SessionStart` hook (cold subprocess avg) | 69.61 ms | 51.35 ms | **1.36x faster (-26.2%)** |
| `SessionStart` backfill payload | 3,929 chars (~983 tok) | 702 chars (~176 tok) | **-82.1% tokens** |
| `memory_search` JSON (top 6 hits) | 3,919 chars (~980 tok) | 1,268 chars (~317 tok) | **-67.6% tokens** |
| `memory://recent` resource JSON (top 10) | 7,184 chars (~1,796 tok) | 2,076 chars (~519 tok) | **-71.1% tokens** |
| `SKILL.md` prompt footprint | 2,686 chars (~672 tok) | 1,309 chars (~328 tok) | **-51.3% tokens** |
| Multi-turn tool observation (4,000-char output) | 4,000 chars (~1,000 tok) | 1,526 chars (~382 tok) | **-61.9% tokens** |

<details>
<summary><strong>Automated Test Suite: 6 / 6 PASSED (`pytest tests/ -v`)</strong></summary>

| Test Case | Coverage | Status |
| --- | --- | :-: |
| `test_01_minimal_agent_closed_loop` | Tool schema binding, execution loop, observation truncation | PASSED |
| `test_02_persistent_memory_cross_session_backfill` | SQLite FTS5 cross-session recall, read-only mode, `max_chars` backfill cap | PASSED |
| `test_03_agentic_loop_reflection_and_retry` | `PLANNING -> EXECUTING -> VERIFYING -> REFLECTING -> DONE` state machine & retry | PASSED |
| `test_04_mcp_server_stdio_protocol` | Live `stdio` MCP JSON-RPC client-server (`tools`, `resources`, `prompts`, `memory_get`) | PASSED |
| `test_04b_antigravity_hooks_stdin_stdout` | `SessionStart` memory backfill & `Stop` loop guard hook stdin/stdout JSON contract | PASSED |
| `test_05_multi_agent_pipeline` | `MultiAgentPipeline` typed `HandoffPacket` & `Blackboard` verification | PASSED |

</details>

See [`BENCHMARK.md`](./BENCHMARK.md) (or [`BENCHMARK.zh-CN.md`](./BENCHMARK.zh-CN.md)) for full benchmark methodology and reproduction steps.

---

## Project Structure

```text
antigravity-agent-stack/
├── plugin.json                        # Antigravity plugin manifest (v0.2.0)
├── mcp_config.json                    # Portable stdio MCP config (agent-stack-memory)
├── hooks.json                         # SessionStart & Stop lifecycle hooks
├── assets/logo.svg                    # Plugin icon
├── hooks/
│   ├── memory-backfill.py             # Read-only SessionStart backfill (<=750 chars)
│   └── loop-guard.py                  # Active loop Stop guard
├── memory_mcp/
│   ├── store.py                       # SQLite FTS5 + versioned cache + progressive recall
│   └── server.py                      # 3-primitive MCPServer (Tools, Resources, Prompts)
├── skills/agentic-memory-loop/SKILL.md
├── 01_minimal_agent/                  # Minimal closed-loop & SDK quickstart
├── 03_agentic_loop/                   # Standalone reflection state machine
├── 05_multi_agent/                    # run_workflow pipeline & Blackboard orchestrator
├── benchmarks/bench_compare.py        # Reproducible v0.1.0 vs v0.2.0 benchmark
└── tests/test_agent_stack.py          # End-to-end test suite
```

## License

[MIT](./LICENSE)
