"""05_multi_agent: Native Antigravity `run_workflow` Multi-Agent Pipeline.

Invoke from Antigravity using:
    run_workflow(
        ScriptPath="C:/Users/Administrator/.gemini/antigravity/scratch/antigravity-agent-stack/05_multi_agent/antigravity_workflow.py",
        Args={"goal": "Audit and harden module X", "targets": ["module_a.py", "module_b.py"]},
        Description="Multi-agent plan -> parallel work -> verify -> synthesize"
    )
"""

goal = args.get("goal", "Analyze workspace modules and propose verified improvements")
targets = args.get("targets", [])

phase("1. Planner & Architect")
plan = await agent(
    prompt=(
        f"Goal: {goal}\n"
        f"Candidate targets: {targets}\n"
        "Inspect the workspace read-only and produce a concrete task breakdown with explicit acceptance criteria."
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

phase("2. Parallel Specialist Execution (Isolated Workspaces)")
results = await parallel(
    plan["subtasks"],
    lambda task: agent(
        prompt=(
            f"Subtask [{task['id']}] on {task['target']}:\n"
            f"{task['instruction']}\n\n"
            f"Acceptance criteria: {task['acceptance']}\n"
            "Verify your findings or changes directly before calling finish."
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
    ),
)

phase("3. Independent Verifier & Synthesizer")
synthesis = await agent(
    prompt=(
        f"Goal: {goal}\n"
        f"Specialist Results: {results}\n"
        "Cross-check that every subtask is verified with concrete evidence. "
        "Synthesize final report and list any remaining gaps."
    ),
    schema={"type": "string"},
    role="Verifier-Synthesizer",
    type_name="research",
)
log(synthesis)
print(synthesis)
