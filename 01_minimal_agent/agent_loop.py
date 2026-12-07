"""01_minimal_agent: Minimal Agent Closed-Loop with observation capping & history compaction."""

from __future__ import annotations

import inspect
import json
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol


@dataclass
class ToolSpec:
    """Typed tool metadata exposed to the model."""

    name: str
    description: str
    parameters: dict[str, Any]
    fn: Callable[..., Any]


class ToolRegistry:
    """Binds Python functions to JSON-Schema tool definitions and dispatches calls."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(
        self, name: str | None = None, description: str | None = None
    ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
            tool_name = name or fn.__name__
            tool_desc = (description or inspect.getdoc(fn) or tool_name).strip()
            sig = inspect.signature(fn)
            properties: dict[str, Any] = {}
            required: list[str] = []
            type_map = {
                int: "integer",
                float: "number",
                bool: "boolean",
                str: "string",
                dict: "object",
                list: "array",
            }
            for param_name, param in sig.parameters.items():
                json_type = type_map.get(param.annotation, "string")
                properties[param_name] = {"type": json_type}
                if param.default is inspect.Parameter.empty:
                    required.append(param_name)

            schema = {"type": "object", "properties": properties, "required": required}
            self._tools[tool_name] = ToolSpec(
                name=tool_name,
                description=tool_desc,
                parameters=schema,
                fn=fn,
            )
            return fn

        return decorator

    def schemas(self) -> list[dict[str, Any]]:
        return [
            {"name": spec.name, "description": spec.description, "parameters": spec.parameters}
            for spec in self._tools.values()
        ]

    def execute(self, name: str, arguments: dict[str, Any]) -> str:
        if name not in self._tools:
            return json.dumps({"error": f"Unknown tool: {name}"}, ensure_ascii=False)
        try:
            result = self._tools[name].fn(**arguments)
            return result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, separators=(",", ":"))
        except Exception as exc:  # noqa: BLE001
            return json.dumps({"error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False)


@dataclass
class ModelTurn:
    """Normalized output of a single model invocation."""

    text: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)


class ChatModel(Protocol):
    def generate(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ModelTurn:
        ...


class ScriptedModel:
    """Deterministic model backend for testing the Agent closed-loop offline."""

    def __init__(self, turns: list[ModelTurn]) -> None:
        self._turns = list(turns)
        self._idx = 0

    def generate(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ModelTurn:
        if self._idx >= len(self._turns):
            return ModelTurn(text="[No more scripted turns]")
        turn = self._turns[self._idx]
        self._idx += 1
        return turn


def _clip_observation(text: str, max_chars: int) -> str:
    if max_chars <= 0 or len(text) <= max_chars:
        return text
    omitted = len(text) - max_chars
    return f"{text[:max_chars]}\n...[truncated {omitted} chars]"


def _compact_history(messages: list[dict[str, Any]], max_messages: int | None) -> list[dict[str, Any]]:
    """Keep system + initial user prompt + most recent messages when exceeding budget."""
    if not max_messages or len(messages) <= max_messages:
        return messages
    keep_tail = max(1, max_messages - 2)
    return messages[:2] + messages[-keep_tail:]


def run_agent_loop(
    model: ChatModel,
    registry: ToolRegistry,
    user_prompt: str,
    system_prompt: str = "You are a precise tool-using agent.",
    max_turns: int = 8,
    max_observation_chars: int = 1500,
    max_history_messages: int | None = 14,
) -> tuple[str, list[dict[str, Any]]]:
    """Execute Model -> Tool Binding -> Execution -> Observation with token bounds."""
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
    tool_schemas = registry.schemas()

    for _ in range(max_turns):
        window = _compact_history(messages, max_history_messages)
        turn = model.generate(window, tool_schemas)
        if not turn.tool_calls:
            messages.append({"role": "assistant", "content": turn.text})
            return turn.text, messages

        messages.append({"role": "assistant", "content": turn.text, "tool_calls": turn.tool_calls})
        for call in turn.tool_calls:
            tool_name = call["name"]
            tool_args = call.get("arguments", {})
            observation = _clip_observation(registry.execute(tool_name, tool_args), max_observation_chars)
            messages.append({"role": "tool", "name": tool_name, "content": observation})

    return "Max turns exceeded without final response.", messages
