"""05_multi_agent: Token-optimized Native Antigravity `run_workflow` Pipeline.

v0.2.0 optimizations:
- Routes parallel leaf workers to fast `flash` model by default (overridable via `worker_model`).
- Clips worker summaries before passing to Synthesizer to avoid context bloat.
"""

goal = args.get("goal", "Analyze workspace modules and propose verified improvements")
targets = args.get("targets", [])
worker_model = args.get("worker_model", "flash")

phase("1. Planner")
plan = await agent(
    prompt=(
        f"Goal: {goal}\nTargets: {targets}\n"
        "Inspect read-only and break into minimal subtasks with concise acceptance checks."
    ),
    schema={
        "type": "object",
        "properties": {
            "subtasks": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "target": {"type": "string"},
                        "instruction": {"type": "string"},
                        "acceptance": {"type": "string"},
                    },
                    "required": ["id", "target", "instruction", "acceptance"],
                },
            }
        },
        "required": ["subtasks"],
    },
    role="Planner",
    type_name="research",
)
log(f"Planned {len(plan['subtasks'])} subtask(s)")

phase("2. Parallel Workers")
results = await parallel(
    plan["subtasks"],
    lambda task: agent(
        prompt=(
            f"[{task['id']}] {task['target']}: {task['instruction']}\n"
            f"Check: {task['acceptance']}. Reply concisely (<=120 words) with concrete evidence."
        ),
        schema={
            "type": "object",
            "properties": {
                "id": {"type": "string"},
                "summary": {"type": "string"},
                "verified": {"type": "boolean"},
                "evidence": {"type": "string"},
            },
            "required": ["id", "summary", "verified", "evidence"],
        },
        role=f"Worker-{task['id']}",
        type_name="self",
        workspace="inherit",
        model=worker_model,
    ),
)

compact_results = [
    {
        "id": r["id"],
        "ok": r["verified"],
        "summary": r["summary"][:240],
        "evidence": r["evidence"][:160],
    }
    for r in results
]

phase("3. Verifier & Synthesizer")
synthesis = await agent(
    prompt=(
        f"Goal: {goal}\nResults: {compact_results}\n"
        "Verify every subtask is backed by evidence and write a concise final report."
    ),
    schema={"type": "string"},
    role="Verifier-Synthesizer",
    type_name="research",
)
log(synthesis)
print(synthesis)
