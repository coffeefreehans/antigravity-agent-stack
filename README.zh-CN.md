<div align="center">

<img src="./assets/logo.svg" width="84" height="84" alt="Antigravity Agent Stack Logo" />

# Antigravity Agent Stack

**零侵入内核的可移植 Antigravity 插件与 Agent 工程栈：跨会话记忆、自主反思循环、三原语 MCP 架构与多智能体协同。**

<p>
  <a href="./README.md">English</a> ·
  <a href="./README.zh-CN.md"><strong>简体中文</strong></a> ·
  <a href="./BENCHMARK.zh-CN.md">性能对比报告</a>
</p>

<p>
  <img src="https://img.shields.io/badge/version-0.2.0-0ea5e9?style=flat-square" alt="Version 0.2.0" />
  <img src="https://img.shields.io/badge/python-3.10%2B-3776ab?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/MCP-2.0%2B%20(三原语)-8b5cf6?style=flat-square" alt="MCP 2.0+" />
  <img src="https://img.shields.io/badge/测试-6%2F6%20通过-10b981?style=flat-square" alt="Tests 6/6 passed" />
  <img src="https://img.shields.io/badge/agy%20校验-严格模式通过-10b981?style=flat-square" alt="agy plugin validate passed" />
  <a href="./LICENSE"><img src="https://img.shields.io/badge/license-MIT-64748b?style=flat-square" alt="MIT License" /></a>
</p>

</div>

---

> [!TIP]
> **零内核改动（Zero-Kernel-Touch）：** 全部能力通过 Antigravity 官方插件规范（`plugin.json` + `hooks.json` + `mcp_config.json` + `skills/`）交付，采用相对路径、`PLUGIN_ROOT` 与 `PLUGIN_DATA` 环境变量，跨 Windows / macOS / Linux 即装即用。

## 整体架构图

```mermaid
flowchart LR
    NewChat["新开 Antigravity 对话"] -->|"SessionStart Hook (只读 <=750字)"| Backfill["memory-backfill.py"]
    Backfill -->|"自动注入 [Memory Backfill]"| Agent["Antigravity 智能体"]
    Agent <-->|"stdio MCP: Tools / Resources / Prompts"| MCP["agent-stack-memory MCP"]
    MCP <-->|"WAL + FTS5 + 版本化缓存"| DB[("SQLite memory.db")]
    Agent -->|"Stop Hook (仅限已立项任务)"| Guard["loop-guard.py"]
    Guard -->|"未验证通过禁止早退"| Agent
    Agent -->|"run_workflow / flash 并行"| Multi["多智能体协同流水线"]
```

---

## 核心能力（五大工程闭环）

| 序号 | 能力模块 | 核心源码 | 实现亮点 |
| :-: | --- | --- | --- |
| **1** | **最小 Agent 闭环** | [`01_minimal_agent/`](./01_minimal_agent/agent_loop.py) | 基于类型注解自动生成 JSON Schema 的 `ToolRegistry`、`run_agent_loop`、超长工具输出截断（`1,500` 字符）与滑动历史压缩，附 [SDK 快速模板](./01_minimal_agent/sdk_quickstart.py)。 |
| **2** | **跨会话状态持久化** | [`memory_mcp/store.py`](./memory_mcp/store.py)<br/>[`hooks/memory-backfill.py`](./hooks/memory-backfill.py) | SQLite **FTS5** 全文记忆索引 + 可读的 `MEMORY_INDEX.md` + `SessionStart` 启动自动上下文回填。 |
| **3** | **长时自主反思循环** | [`03_agentic_loop/`](./03_agentic_loop/state_machine.py)<br/>[`hooks/loop-guard.py`](./hooks/loop-guard.py) | 显式状态机 `PLANNING -> EXECUTING -> VERIFYING -> REFLECTING -> DONE/FAILED` + `Stop` 钩子防止未验收提前停机（普通对话零打扰）。 |
| **4** | **标准 MCP 核心架构** | [`memory_mcp/server.py`](./memory_mcp/server.py)<br/>[`mcp_config.json`](./mcp_config.json) | 完整实现 MCP **三大原语**（**7 个 Tools**、**4 个 Resources**、**3 个 Prompts**），支持渐进式召回（`memory_search` 先返摘要 -> 按需 `memory_get` 取全文）。 |
| **5** | **多智能体协同系统** | [`05_multi_agent/`](./05_multi_agent/antigravity_workflow.py)<br/>[`SKILL.md`](./skills/agentic-memory-loop/SKILL.md) | 原生 `run_workflow` 编排（`Planner -> flash 并行工人 -> Verifier 汇总`）+ 独立 `MultiAgentPipeline`（`HandoffPacket` 强类型交接与 `Blackboard` 黑板）。 |

<details>
<summary><strong>MCP 与传统 REST / RPC API 的本质区别（点击展开）</strong></summary>

| 对比维度 | 传统 REST / RPC API | Model Context Protocol (MCP) |
| --- | --- | --- |
| **能力发现** | 静态 OpenAPI / 硬编码 SDK | 动态 `initialize` 能力协商 + `tools/list`、`resources/list`、`prompts/list` |
| **控制权划分** | 应用层硬编码所有调用 | **Tools**（模型驱动）、**Resources**（宿主驱动）、**Prompts**（用户/流程驱动） |
| **传输与状态** | 多为无状态 HTTP 请求/响应 | 基于 `stdio` / Streamable HTTP 的有状态双向 JSON-RPC 2.0 |
| **上下文挂载** | 手动拼接字符串进 Prompt | 原生 `resource://` URI 与参数模板（`memory://topic/{tag}`） |
| **安全治理** | 各业务自行封装鉴权 | 宿主统一策略管控（`allow` / `deny` / `ask`）与工具过滤 |

</details>

---

## 两步快速安装（任何人都能用）

### 环境要求
- Python **3.10+**（命令行可执行 `python`）
- Antigravity（`agy` CLI / Antigravity 2.0 / IDE）

### 安装步骤

```bash
# 1. 安装唯一外部依赖
pip install mcp

# 2. 克隆仓库并安装为 Antigravity 插件
git clone https://github.com/coffeefreehans/antigravity-agent-stack.git
agy plugin install ./antigravity-agent-stack
```

> [!NOTE]
> 如果在 Windows 上遇到系统临时文件锁导致 `agy plugin install` 报 `Access is denied`，直接把克隆好的文件夹复制到 `~/.gemini/config/plugins/antigravity-agent-stack` 即可。

安装后验证：

```bash
agy plugin list
agy mcp list
agy plugin validate https://github.com/coffeefreehans/antigravity-agent-stack --strict
```

### 日常怎么用（新开一个对话即自动生效）
- **跨会话记忆**：在新对话里说「用 `memory_save`（`pinned=true`）记住我所有 Python 项目用 pytest」-> 关掉再开一个**全新空白对话**问「我的测试习惯是什么？」，无需任何 `@` 引用，启动时已自动回填。
- **长任务反思防早退**：在复杂任务最后加「先调用 `loop_start` 立项，每步必须验证，失败先写 `REFLECTING` 反思再改，全通过再标 `DONE`」。
- **多智能体并行**：直接说「用 `run_workflow` 执行 `05_multi_agent/antigravity_workflow.py` 审计 `<目标>`」。

---

## 实测结果与性能对比（`v0.1.0` -> `v0.2.0`）

由 [`benchmarks/bench_compare.py`](./benchmarks/bench_compare.py) 在同一台设备（Windows / Python 3.12.10）上对 `v0.1.0`（commit `aa34b07`）与 `v0.2.0` 同负载实测（详情见 [`BENCHMARK.zh-CN.md`](./BENCHMARK.zh-CN.md)）：

| 压测项（50 条记忆 + 1 条活动 Loop） | `v0.1.0` | `v0.2.0` | 优化幅度 |
| --- | ---: | ---: | ---: |
| 50 次写入 + 1 次 Loop 创建 | 276.08 ms | 27.60 ms | **提速 10.00x (-90.0%)** |
| 100 次 FTS5 搜索（常驻 MCP 进程） | 449.50 ms | 0.31 ms | **提速 1450.00x (-99.9%)** |
| 100 次回填摘要生成 | 463.04 ms | 0.12 ms | **提速 3858.67x (-100.0%)** |
| `SessionStart` Hook（冷启动子进程均值） | 69.61 ms | 51.35 ms | **提速 1.36x (-26.2%)** |
| `SessionStart` 自动回填体积 | 3,929 字符 (~983 tok) | 702 字符 (~176 tok) | **Token -82.1%** |
| `memory_search` 返回体积（Top 6） | 3,919 字符 (~980 tok) | 1,268 字符 (~317 tok) | **Token -67.6%** |
| `memory://recent` 资源体积（Top 10） | 7,184 字符 (~1,796 tok) | 2,076 字符 (~519 tok) | **Token -71.1%** |
| `SKILL.md` 指令占用 | 2,686 字符 (~672 tok) | 1,309 字符 (~328 tok) | **Token -51.3%** |
| 单次工具超长输出（4,000 字符） | 4,000 字符 (~1,000 tok) | 1,526 字符 (~382 tok) | **Token -61.9%** |

<details>
<summary><strong>自动化测试套件：6 / 6 全部通过（点击展开明细）</strong></summary>

| 测试用例 | 覆盖范围 | 结果 |
| --- | --- | :-: |
| `test_01_minimal_agent_closed_loop` | 工具 Schema 自动绑定、执行闭环、超长观测截断 | PASSED |
| `test_02_persistent_memory_cross_session_backfill` | FTS5 跨会话检索、只读快速路径、`max_chars` 回填预算上限 | PASSED |
| `test_03_agentic_loop_reflection_and_retry` | 失败 -> 根因反思 -> 重试 -> 验收 -> `DONE` 状态流转 | PASSED |
| `test_04_mcp_server_stdio_protocol` | 真实 `stdio` MCP 客户端-服务端通信（Tools / Resources / Prompts / `memory_get`） | PASSED |
| `test_04b_antigravity_hooks_stdin_stdout` | `SessionStart` 记忆回填与 `Stop` 防早退 Hook 的 stdin/stdout JSON 契约 | PASSED |
| `test_05_multi_agent_pipeline` | `MultiAgentPipeline` 强类型 `HandoffPacket` 与 `Blackboard` 协同验收 | PASSED |

</details>

---

## 目录结构

```text
antigravity-agent-stack/
├── plugin.json                        # Antigravity 插件清单 (v0.2.0)
├── mcp_config.json                    # 可移植 stdio MCP 配置 (agent-stack-memory)
├── hooks.json                         # SessionStart & Stop 生命周期 Hook
├── assets/logo.svg                    # 插件图标
├── hooks/
│   ├── memory-backfill.py             # 只读 SessionStart 自动回填 (<=750 字符)
│   └── loop-guard.py                  # 活动 Loop 防早退守卫
├── memory_mcp/
│   ├── store.py                       # SQLite FTS5 + 版本化缓存 + 渐进式召回
│   └── server.py                      # 三原语 MCPServer (Tools, Resources, Prompts)
├── skills/agentic-memory-loop/SKILL.md
├── 01_minimal_agent/                  # 最小 Agent 闭环与 SDK 示例
├── 03_agentic_loop/                   # 独立反思状态机
├── 05_multi_agent/                    # run_workflow 编排与黑板协同框架
├── benchmarks/bench_compare.py        # 可复现 v0.1.0 vs v0.2.0 基准压测脚本
└── tests/test_agent_stack.py          # 端到端测试套件
```

## 开源协议

[MIT](./LICENSE)
