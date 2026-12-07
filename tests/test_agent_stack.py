"""End-to-end verification for all 5 Antigravity Agent Stack v0.2.0 capabilities."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

STACK_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(STACK_ROOT))

from memory_mcp.store import MemoryStore


def _load_module(name: str, rel_path: str):
    spec = importlib.util.spec_from_file_location(name, STACK_ROOT / rel_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


agent_mod = _load_module("agent_loop", "01_minimal_agent/agent_loop.py")
loop_mod = _load_module("state_machine", "03_agentic_loop/state_machine.py")
orch_mod = _load_module("orchestrator", "05_multi_agent/orchestrator.py")


def test_01_minimal_agent_closed_loop() -> None:
    registry = agent_mod.ToolRegistry()

    @registry.register()
    def multiply(a: int, b: int) -> int:
        """Multiply two integers."""
        return a * b

    @registry.register()
    def verbose_dump() -> str:
        """Return a large payload to verify observation capping."""
        return "X" * 500

    model = agent_mod.ScriptedModel(
        [
            agent_mod.ModelTurn(tool_calls=[{"name": "multiply", "arguments": {"a": 6, "b": 7}}]),
            agent_mod.ModelTurn(tool_calls=[{"name": "verbose_dump", "arguments": {}}]),
            agent_mod.ModelTurn(text="The product is 42."),
        ]
    )
    reply, messages = agent_mod.run_agent_loop(
        model, registry, "Compute 6 * 7", max_observation_chars=120
    )
    assert reply == "The product is 42."
    assert any(m["role"] == "tool" and m["content"] == "42" for m in messages)
    dump_msgs = [m["content"] for m in messages if m.get("name") == "verbose_dump"]
    assert dump_msgs and "truncated" in dump_msgs[0]


def test_02_persistent_memory_cross_session_backfill(tmp_path: Path) -> None:
    db_path = tmp_path / "memory.db"
    store1 = MemoryStore(db_path)
    try:
        saved = store1.upsert_memory(
            title="Default test runner",
            content="Always run pytest after editing Python modules. " * 10,
            category="decision",
            tags=["python", "testing"],
            pinned=True,
        )
        for i in range(6):
            store1.upsert_memory(
                title=f"Extra Note {i}",
                content="Detailed note content " * 15,
                category="fact",
            )
        assert (tmp_path / "MEMORY_INDEX.md").exists()
    finally:
        store1.close()

    # Read-only fast path (zero DDL / zero writes)
    store2 = MemoryStore(db_path, read_only=True)
    try:
        hits = store2.search_memories("pytest", compact=True)
        assert len(hits) == 1
        assert hits[0]["id"] == saved["id"]
        assert "snippet" in hits[0] and "created_at" not in hits[0]

        full = store2.get_memory(saved["id"])
        assert full is not None and "Always run pytest" in full["content"]

        backfill = store2.build_backfill_summary(workspace_paths=[str(tmp_path)], max_chars=400)
        assert backfill.startswith("[Memory Backfill]")
        assert "Default test runner" in backfill
        assert len(backfill) <= 400
    finally:
        store2.close()


def test_03_agentic_loop_reflection_and_retry() -> None:
    attempts = {"count": 0}

    def planner(goal: str) -> list[str]:
        return [f"Step 1 for {goal}"]

    def executor(goal: str, plan: list[str]):
        attempts["count"] += 1
        if attempts["count"] == 1:
            return loop_mod.StepOutcome(ok=False, error="Missing config key")
        return loop_mod.StepOutcome(ok=True, output="Config fixed and executed")

    def verifier(goal: str, outcome):
        return loop_mod.StepOutcome(ok="fixed" in outcome.output)

    def reflector(goal: str, error: str, attempt: int) -> str:
        return f"Detected {error} on attempt {attempt}; injecting default config."

    runner = loop_mod.AutonomousLoopRunner(planner, executor, verifier, reflector, max_retries=2)
    record = runner.run("Deploy worker")
    assert record.state == loop_mod.LoopState.DONE
    assert record.attempt == 2
    assert len(record.reflections) == 1


def test_04_mcp_server_stdio_protocol(tmp_path: Path) -> None:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    db_path = tmp_path / "mcp_test.db"

    async def _exercise() -> None:
        env = dict(os.environ)
        env["AGY_MEMORY_DB"] = str(db_path)
        env["PYTHONUNBUFFERED"] = "1"
        params = StdioServerParameters(
            command=sys.executable,
            args=[str(STACK_ROOT / "memory_mcp" / "server.py")],
            env=env,
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()

                tools_res = await session.list_tools()
                tool_names = {t.name for t in tools_res.tools}
                assert {"memory_save", "memory_search", "memory_get", "loop_start", "loop_checkpoint"} <= tool_names

                save_res = await session.call_tool(
                    "memory_save",
                    {"title": "MCP Protocol", "content": "MCP separates Tools, Resources, Prompts.", "tags": ["mcp"]},
                )
                assert not save_res.is_error
                saved_id = json.loads(save_res.content[0].text)["id"]

                search_res = await session.call_tool("memory_search", {"query": "MCP"})
                assert not search_res.is_error
                assert "snippet" in search_res.content[0].text

                get_res = await session.call_tool("memory_get", {"memory_id": saved_id})
                assert not get_res.is_error
                assert "MCP separates Tools" in get_res.content[0].text

                loop_res = await session.call_tool(
                    "loop_start",
                    {"goal": "Verify MCP loop", "steps": ["Check tools", "Check resources"], "conversation_id": "mcp-conv"},
                )
                assert not loop_res.is_error

                resources_res = await session.list_resources()
                uris = {str(r.uri) for r in resources_res.resources}
                assert "memory://index" in uris

                read_res = await session.read_resource("memory://index")
                assert "MCP Protocol" in read_res.contents[0].text
                assert "Verify MCP loop" in read_res.contents[0].text

                prompts_res = await session.list_prompts()
                prompt_names = {p.name for p in prompts_res.prompts}
                assert "reflection_review_prompt" in prompt_names

                prompt_out = await session.get_prompt(
                    "reflection_review_prompt",
                    {"task_goal": "Fix build", "error_summary": "Exit code 1"},
                )
                assert prompt_out.messages

    asyncio.run(_exercise())


def test_04b_antigravity_hooks_stdin_stdout(tmp_path: Path) -> None:
    db_path = tmp_path / "hook_test.db"
    store = MemoryStore(db_path)
    try:
        store.upsert_memory(title="Hook Memory", content="Injected on SessionStart", pinned=True)
        lp = store.start_loop(goal="Finish audit", steps=["Inspect", "Verify"], conversation_id="conv-123")
    finally:
        store.close()

    env = dict(os.environ)
    env["AGY_MEMORY_DB"] = str(db_path)
    env["PLUGIN_ROOT"] = str(STACK_ROOT)
    env["PLUGIN_DATA"] = str(tmp_path)

    hooks_dir = STACK_ROOT / "hooks"
    session_proc = subprocess.run(
        [sys.executable, str(hooks_dir / "memory-backfill.py")],
        input=json.dumps({"conversationId": "conv-123", "workspacePaths": [str(tmp_path)]}),
        text=True,
        capture_output=True,
        env=env,
        check=True,
    )
    session_out = json.loads(session_proc.stdout)
    injected = session_out["injectSteps"][0]["systemMessage"]["systemMessage"]
    assert "Hook Memory" in injected
    assert lp["loop_id"] in injected

    stop_proc = subprocess.run(
        [sys.executable, str(hooks_dir / "loop-guard.py")],
        input=json.dumps(
            {
                "conversationId": "conv-123",
                "terminationReason": "NO_TOOL_CALL",
                "continuationActive": False,
            }
        ),
        text=True,
        capture_output=True,
        env=env,
        check=True,
    )
    stop_out = json.loads(stop_proc.stdout)
    assert stop_out["decision"] == "continue"

    normal_proc = subprocess.run(
        [sys.executable, str(hooks_dir / "loop-guard.py")],
        input=json.dumps(
            {
                "conversationId": "conv-normal",
                "terminationReason": "NO_TOOL_CALL",
                "continuationActive": False,
            }
        ),
        text=True,
        capture_output=True,
        env=env,
        check=True,
    )
    assert json.loads(normal_proc.stdout) == {}


def test_05_multi_agent_pipeline() -> None:
    pipeline = orch_mod.MultiAgentPipeline(
        planner_fn=lambda g: [
            {"id": "t1", "role": "researcher", "target": "auth"},
            {"id": "t2", "role": "auditor", "target": "db"},
        ],
        worker_fn=lambda task: {"task_id": task["id"], "status": "ok", "target": task["target"]},
        verifier_fn=lambda out: (out["status"] == "ok", f"verified {out['target']}"),
        synthesizer_fn=lambda g, pkts: f"{g}: {len(pkts)} verified packets",
    )
    report, board = pipeline.run("Security audit")
    assert report == "Security audit: 2 verified packets"
    assert len(board.packets) == 4
    assert board.packets[-1].verified is True
