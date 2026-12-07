"""05_multi_agent: Standalone Multi-Agent Orchestrator with Blackboard & Handoff Packets.

Demonstrates role-isolated agents (Planner, Workers, Verifier, Synthesizer)
communicating through structured HandoffPackets and a shared Blackboard.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class HandoffPacket:
    """Typed contract passed between upstream and downstream specialist agents."""

    sender: str
    recipient: str
    task_id: str
    payload: dict[str, Any]
    verified: bool = False


@dataclass
class Blackboard:
    """Shared state board recording artifacts, handoffs, and audit log."""

    goal: str
    packets: list[HandoffPacket] = field(default_factory=list)
    artifacts: dict[str, Any] = field(default_factory=dict)

    def post(self, packet: HandoffPacket) -> None:
        self.packets.append(packet)
        self.artifacts[f"{packet.sender}:{packet.task_id}"] = packet.payload


class MultiAgentPipeline:
    """Coordinates Planner -> Parallel/Sequential Workers -> Verifier -> Synthesizer."""

    def __init__(
        self,
        planner_fn: Callable[[str], list[dict[str, str]]],
        worker_fn: Callable[[dict[str, str]], dict[str, Any]],
        verifier_fn: Callable[[dict[str, Any]], tuple[bool, str]],
        synthesizer_fn: Callable[[str, list[HandoffPacket]], str],
    ) -> None:
        self.planner_fn = planner_fn
        self.worker_fn = worker_fn
        self.verifier_fn = verifier_fn
        self.synthesizer_fn = synthesizer_fn

    def run(self, goal: str) -> tuple[str, Blackboard]:
        board = Blackboard(goal=goal)
        subtasks = self.planner_fn(goal)
        board.post(
            HandoffPacket(
                sender="planner",
                recipient="workers",
                task_id="plan",
                payload={"subtasks": subtasks},
                verified=True,
            )
        )

        verified_packets: list[HandoffPacket] = []
        for task in subtasks:
            tid = task["id"]
            work_out = self.worker_fn(task)
            ok, note = self.verifier_fn(work_out)
            pkt = HandoffPacket(
                sender=f"worker:{task.get('role', 'general')}",
                recipient="synthesizer",
                task_id=tid,
                payload={"result": work_out, "verification_note": note},
                verified=ok,
            )
            board.post(pkt)
            verified_packets.append(pkt)

        final_report = self.synthesizer_fn(goal, verified_packets)
        board.post(
            HandoffPacket(
                sender="synthesizer",
                recipient="user",
                task_id="final",
                payload={"report": final_report},
                verified=all(p.verified for p in verified_packets),
            )
        )
        return final_report, board
