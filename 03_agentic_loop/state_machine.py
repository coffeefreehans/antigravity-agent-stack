"""03_agentic_loop: Autonomous Agentic Loop with State Machine, Verification & Reflection.

Transitions:
    PLANNING -> EXECUTING -> VERIFYING -> DONE
                    ^            |
                    |        (failure)
                    +---- REFLECTING (diagnose + revise strategy, bounded by max_retries)
                                 |
                         (retries exhausted) -> FAILED
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Callable


class LoopState(str, Enum):
    PLANNING = "PLANNING"
    EXECUTING = "EXECUTING"
    VERIFYING = "VERIFYING"
    REFLECTING = "REFLECTING"
    DONE = "DONE"
    FAILED = "FAILED"


@dataclass
class StepOutcome:
    ok: bool
    output: str = ""
    error: str = ""


@dataclass
class LoopRecord:
    goal: str
    state: LoopState = LoopState.PLANNING
    attempt: int = 0
    max_retries: int = 3
    history: list[str] = field(default_factory=list)
    reflections: list[str] = field(default_factory=list)
    final_output: str = ""


class AutonomousLoopRunner:
    """Executes an autonomous Plan -> Execute -> Verify -> Reflect loop."""

    def __init__(
        self,
        planner: Callable[[str], list[str]],
        executor: Callable[[str, list[str]], StepOutcome],
        verifier: Callable[[str, StepOutcome], StepOutcome],
        reflector: Callable[[str, str, int], str],
        max_retries: int = 3,
    ) -> None:
        self.planner = planner
        self.executor = executor
        self.verifier = verifier
        self.reflector = reflector
        self.max_retries = max_retries

    def run(self, goal: str) -> LoopRecord:
        record = LoopRecord(goal=goal, max_retries=self.max_retries)
        record.history.append(f"PLANNING: {goal}")
        plan = self.planner(goal)
        record.state = LoopState.EXECUTING

        while record.state not in (LoopState.DONE, LoopState.FAILED):
            if record.state == LoopState.EXECUTING:
                record.attempt += 1
                record.history.append(f"EXECUTING attempt={record.attempt} plan={plan}")
                exec_res = self.executor(goal, plan)
                if not exec_res.ok:
                    record.state = LoopState.REFLECTING
                    err = exec_res.error or "Execution failed"
                    record.history.append(f"EXEC_ERROR: {err}")
                    self._handle_reflection(record, err, plan)
                    continue
                record.state = LoopState.VERIFYING
                verify_res = self.verifier(goal, exec_res)
                if verify_res.ok:
                    record.state = LoopState.DONE
                    record.final_output = exec_res.output
                    record.history.append("VERIFYING: PASSED -> DONE")
                else:
                    record.state = LoopState.REFLECTING
                    err = verify_res.error or "Verification failed"
                    record.history.append(f"VERIFY_FAIL: {err}")
                    self._handle_reflection(record, err, plan)

        return record

    def _handle_reflection(self, record: LoopRecord, error: str, plan: list[str]) -> None:
        if record.attempt > record.max_retries:
            record.state = LoopState.FAILED
            record.history.append("FAILED: max_retries exceeded")
            return
        reflection = self.reflector(record.goal, error, record.attempt)
        if not reflection.strip():
            raise ValueError("Reflector must produce a non-empty root-cause reflection.")
        record.reflections.append(reflection)
        record.history.append(f"REFLECTING: {reflection}")
        plan.append(f"Revision after attempt {record.attempt}: {reflection}")
        record.state = LoopState.EXECUTING
