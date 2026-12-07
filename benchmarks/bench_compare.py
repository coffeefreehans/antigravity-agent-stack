"""Apples-to-apples benchmark: v0.1.0 (git baseline) vs v0.2.0 (working tree).

Measures wall-clock speed (ms) and token footprint (~chars/4) on identical payloads:
1. 50 memory writes
2. 100 FTS5 searches + 100 backfill renders
3. SessionStart & Stop hook cold-start subprocess latency
4. Token payload comparison (SessionStart backfill, memory_search, memory://recent, SKILL.md, multi-turn observation)
"""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent


def est_tokens(text: str) -> int:
    """Standard ~4 chars/token estimate for English/JSON mixed payloads."""
    return max(1, math.ceil(len(text) / 4)) if text else 0


def _measure_tree(tree_dir: Path, is_v2: bool) -> dict[str, Any]:
    runner_code = r"""
import json, os, subprocess, sys, tempfile, time
from pathlib import Path

tree = Path(sys.argv[1])
is_v2 = sys.argv[2] == "1"
sys.path.insert(0, str(tree))
from memory_mcp.store import MemoryStore

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
    db = Path(td) / "bench.db"

    t0 = time.perf_counter()
    s = MemoryStore(db)
    for i in range(50):
        s.upsert_memory(
            title=f"Architecture Decision {i}",
            content=("Use modular adapters, strict schema validation, and explicit state transitions across boundaries. " * 4).strip(),
            category="decision",
            tags=["arch", f"mod{i%5}"],
            pinned=(i < 5),
        )
    s.start_loop(goal="Verify modular pipeline end to end", steps=["Plan", "Execute", "Verify"], conversation_id="conv-bench")
    write_50_ms = (time.perf_counter() - t0) * 1000
    if hasattr(s, "close"):
        s.close()

    # Fresh read-path store (like MCP server warm queries)
    sr = MemoryStore(db, read_only=True) if is_v2 else MemoryStore(db)
    t1 = time.perf_counter()
    for _ in range(100):
        hits = sr.search_memories("schema validation", limit=6, compact=True) if is_v2 else sr.search_memories("schema validation", limit=6)
    search_100_ms = (time.perf_counter() - t1) * 1000

    t2 = time.perf_counter()
    for _ in range(100):
        bf = sr.build_backfill_summary()
    backfill_100_ms = (time.perf_counter() - t2) * 1000

    if is_v2:
        recent_json = json.dumps(sr.search_memories("", limit=10, compact=True), ensure_ascii=False, separators=(",", ":"))
    else:
        recent_json = json.dumps(sr.search_memories("", limit=10), ensure_ascii=False, indent=2)
    search_json = json.dumps(hits, ensure_ascii=False, separators=(",", ":") if is_v2 else None)
    if hasattr(sr, "close"):
        sr.close()
    del s, sr
    import gc
    gc.collect()

    env = dict(os.environ, AGY_MEMORY_DB=str(db), PLUGIN_ROOT=str(tree), PLUGIN_DATA=td)
    p_sess = json.dumps({"conversationId": "conv-bench"})
    p_stop = json.dumps({"conversationId": "conv-other", "terminationReason": "NO_TOOL_CALL"})

    # Warm filesystem cache once, then average 5 cold subprocess invocations
    subprocess.run([sys.executable, str(tree / "hooks/memory-backfill.py")], input=p_sess, text=True, capture_output=True, env=env, check=True)
    th0 = time.perf_counter()
    for _ in range(5):
        subprocess.run([sys.executable, str(tree / "hooks/memory-backfill.py")], input=p_sess, text=True, capture_output=True, env=env, check=True)
    hook_session_ms = ((time.perf_counter() - th0) * 1000) / 5

    subprocess.run([sys.executable, str(tree / "hooks/loop-guard.py")], input=p_stop, text=True, capture_output=True, env=env, check=True)
    th1 = time.perf_counter()
    for _ in range(5):
        subprocess.run([sys.executable, str(tree / "hooks/loop-guard.py")], input=p_stop, text=True, capture_output=True, env=env, check=True)
    hook_stop_ms = ((time.perf_counter() - th1) * 1000) / 5

    skill_text = (tree / "skills/agentic-memory-loop/SKILL.md").read_text(encoding="utf-8")

    # Measure multi-turn observation payload (4000-char tool output)
    sys.path.insert(0, str(tree / "01_minimal_agent"))
    import agent_loop as al
    reg = al.ToolRegistry()
    @reg.register()
    def big_tool() -> str:
        return "A" * 4000
    m = al.ScriptedModel([
        al.ModelTurn(tool_calls=[{"name": "big_tool", "arguments": {}}]),
        al.ModelTurn(text="done"),
    ])
    _, msgs = al.run_agent_loop(m, reg, "run big tool")
    tool_obs_chars = sum(len(x.get("content", "")) for x in msgs if x["role"] == "tool")

    print(json.dumps({
        "write_50_ms": round(write_50_ms, 2),
        "search_100_ms": round(search_100_ms, 2),
        "backfill_100_ms": round(backfill_100_ms, 2),
        "hook_session_ms": round(hook_session_ms, 2),
        "hook_stop_ms": round(hook_stop_ms, 2),
        "backfill_chars": len(bf),
        "search_json_chars": len(search_json),
        "recent_json_chars": len(recent_json),
        "skill_chars": len(skill_text),
        "tool_obs_chars": tool_obs_chars,
    }))
"""
    proc = subprocess.run(
        [sys.executable, "-c", runner_code, str(tree_dir), "1" if is_v2 else "0"],
        text=True,
        capture_output=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Benchmark failed for {tree_dir}:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
    return json.loads(proc.stdout.strip())


def main() -> None:
    baseline_ref = os.environ.get("BENCH_BASE_REF", "aa34b07")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        v1_dir = Path(td) / "v1"
        v1_dir.mkdir()
        tar_path = Path(td) / "v1.tar"
        subprocess.run(
            ["git", "archive", "--format=tar", "-o", str(tar_path), baseline_ref],
            cwd=str(ROOT),
            check=True,
        )
        with tarfile.open(tar_path) as tf:
            tf.extractall(v1_dir, filter="data")

        v1 = _measure_tree(v1_dir, is_v2=False)
        v2 = _measure_tree(ROOT, is_v2=True)

    def pct(old: float, new: float) -> str:
        if old == 0:
            return "0%"
        diff = ((old - new) / old) * 100
        return f"-{diff:.1f}%" if diff >= 0 else f"+{-diff:.1f}%"

    def speedup(old: float, new: float) -> str:
        return f"{old / new:.2f}x" if new > 0 else "inf"

    report = {
        "baseline_ref": baseline_ref,
        "v1": v1,
        "v2": v2,
        "speed_improvements": {
            k: {"v1_ms": v1[k], "v2_ms": v2[k], "reduction": pct(v1[k], v2[k]), "speedup": speedup(v1[k], v2[k])}
            for k in ["write_50_ms", "search_100_ms", "backfill_100_ms", "hook_session_ms", "hook_stop_ms"]
        },
        "token_improvements": {
            k: {
                "v1_chars": v1[k],
                "v2_chars": v2[k],
                "v1_est_tokens": est_tokens("x" * v1[k]),
                "v2_est_tokens": est_tokens("x" * v2[k]),
                "reduction": pct(v1[k], v2[k]),
            }
            for k in ["backfill_chars", "search_json_chars", "recent_json_chars", "skill_chars", "tool_obs_chars"]
        },
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
