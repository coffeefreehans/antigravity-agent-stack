<div align="center">

# 性能与 Token 对比报告：`v0.1.0` vs `v0.2.0`

**同机实测耗时加速、Token 降本数据与全链路自动化测试报告。**

<p>
  <a href="./BENCHMARK.md">English</a> ·
  <a href="./BENCHMARK.zh-CN.md"><strong>简体中文</strong></a> ·
  <a href="./README.zh-CN.md">返回中文主页</a>
</p>

</div>

---

> [!NOTE]
> 本报告由 [`benchmarks/bench_compare.py`](./benchmarks/bench_compare.py) 在 Windows（Python `3.12.10`）环境下生成，基于 **50 条记忆 + 1 条活动 Loop** 的完全一致负载，对比 Git 基线 [`aa34b07`](../../commit/aa34b07)（`v0.1.0`）与 `v0.2.0`。

## 1. 速度对比（Latency & Throughput）

| 压测项 | `v0.1.0` | `v0.2.0` | 耗时变化 | 加速比 | 核心优化点 |
| --- | ---: | ---: | ---: | ---: | --- |
| **50 次记忆写入 + 1 次 Loop 创建** | 276.08 ms | 27.60 ms | **-90.0%** | **10.00x** | 复用 SQLite 长连接、`PRAGMA synchronous=NORMAL`、取消写后多余 `SELECT` |
| **100 次 FTS5 搜索（常驻 MCP）** | 449.50 ms | 0.31 ms | **-99.9%** | **1450.00x** | 版本失效内存缓存 + 零写入只读查询（移除读时 `UPDATE access_count`） |
| **100 次回填摘要生成** | 463.04 ms | 0.12 ms | **-100.0%** | **3858.67x** | 缓存紧凑型回填文本 + `idx_memories_pinned_updated` 索引 |
| **`SessionStart` Hook（冷启动均值）** | 69.61 ms | 51.35 ms | **-26.2%** | **1.36x** | 只读 SQLite URI（`?mode=ro`）跳过 DDL 与 WAL（约 45 ms 为 Python 启动本身） |
| **`Stop` Hook（冷启动均值）** | 57.53 ms | 52.59 ms | **-8.6%** | **1.09x** | 只读 SQLite URI + `idx_loops_conv_state` 联合索引 |

## 2. Token 消耗对比（Payload Size）

Token 数按中英文/JSON 混合常见经验公式（`ceil(chars / 4)`）估算。

| 上下文 / 负载面 | `v0.1.0` 字符（约 Tok） | `v0.2.0` 字符（约 Tok） | 降幅 | 实现机制 |
| --- | ---: | ---: | ---: | --- |
| **`SessionStart` 自动回填** | 3,929 (~983) | 702 (~176) | **-82.1%** | 强制 `max_chars=750` 预算上限、`limit=5`、紧凑单行格式 |
| **`memory_search` 返回（Top 6）** | 3,919 (~980) | 1,268 (~317) | **-67.6%** | 渐进式披露：默认 `compact=True` 仅返摘要，需要详情再调 `memory_get(id)` |
| **`memory://recent` 资源（Top 10）** | 7,184 (~1,796) | 2,076 (~519) | **-71.1%** | 去除缩进空格（`separators=(",",":")`）+ 精简字段投影 |
| **`SKILL.md` 技能提示词** | 2,686 (~672) | 1,309 (~328) | **-51.3%** | 提炼为高密度指令，删去冗余重复表述 |
| **超长工具返回（4,000 字符）** | 4,000 (~1,000) | 1,526 (~382) | **-61.9%** | `max_observation_chars=1500` 截断 + 滑动历史窗口压缩 |

> [!TIP]
> **多智能体成本分层（`05_multi_agent/antigravity_workflow.py`）：** 并行叶节点工人默认路由至轻量高速的 `worker_model="flash"`，仅保留 `Planner` 与 `Verifier-Synthesizer` 使用主推理模型，并在汇总前裁剪工人输出长度。

## 3. 自动化功能与协议验证矩阵

通过 `pytest tests/ -v`（**6 / 6 全部通过**）与 `agy plugin validate --strict`（**严格校验通过**）：

| 检查项 | 验证范围 | 结果 |
| --- | --- | :-: |
| `test_01_minimal_agent_closed_loop` | 工具 Schema 自动绑定、执行闭环、1,500 字符观测截断 | PASSED |
| `test_02_persistent_memory_cross_session_backfill` | FTS5 检索、只读 DB 模式、`max_chars` 回填预算上限 | PASSED |
| `test_03_agentic_loop_reflection_and_retry` | 失败 -> 根因反思 -> 重试 -> 验收 -> `DONE` 状态流转 | PASSED |
| `test_04_mcp_server_stdio_protocol` | 真实 `stdio` MCP 客户端-服务端通信（`memory_save`、`memory_search`、`memory_get`、`loop_start`、`memory://index`、`reflection_review_prompt`） | PASSED |
| `test_04b_antigravity_hooks_stdin_stdout` | `SessionStart`（`memory-backfill.py`）与 `Stop`（`loop-guard.py`）stdin/stdout JSON 契约 | PASSED |
| `test_05_multi_agent_pipeline` | `MultiAgentPipeline` 强类型 `HandoffPacket` 与 `Blackboard` 协同验收 | PASSED |
| `agy plugin validate --strict` | 插件清单、Skill、Hook 与 MCP 服务加载校验（本地目录 / `.zip` / GitHub URL） | PASSED |

## 4. 本地复现

```powershell
pytest tests/ -v
python benchmarks/bench_compare.py
```
