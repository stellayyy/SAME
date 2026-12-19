from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class RuntimeTool:
    """A registered, format-scoped tool exposed to a model."""

    name: str
    description: str
    media_type: str | None
    parameters: dict
    handler: Callable[[dict], dict]

    def function_schema(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


class RuntimeToolRegistry:
    """Expose only registered tools and validate arguments before execution."""

    def __init__(self, tools: list[RuntimeTool]):
        self._tools = {tool.name: tool for tool in tools}
        if len(self._tools) != len(tools):
            raise ValueError("Runtime tool names must be unique.")

    @property
    def schemas(self) -> list[dict]:
        return [tool.function_schema() for tool in self._tools.values()]

    def execute(self, name: str, raw_arguments: str, expected_media_type: str | None = None) -> dict:
        tool = self._tools.get(name)
        if tool is None:
            return {"status": "unknown_tool"}
        if expected_media_type and tool.media_type and tool.media_type != expected_media_type:
            return {"status": "format_mismatch", "expected": expected_media_type}
        try:
            arguments = json.loads(raw_arguments)
        except (TypeError, json.JSONDecodeError):
            return {"status": "invalid_arguments"}
        properties = tool.parameters.get("properties", {})
        required = tool.parameters.get("required", [])
        if (not isinstance(arguments, dict)
                or set(arguments) - set(properties)
                or any(key not in arguments for key in required)):
            return {"status": "invalid_arguments"}
        try:
            return tool.handler(arguments)
        except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
            return {"status": "error", "message": str(error)[:400]}


def run_tool_loop(model, messages: list[dict], registry: RuntimeToolRegistry,
                  expected_media_type: str | None = None, max_rounds: int = 3) -> dict:
    """Run bounded model-tool-observation turns for the tools registered in this context."""
    trace = []
    observations = []
    for _ in range(max_rounds):
        choice = model.request_tool_calls(messages, registry.schemas)
        message = choice.get("message") or {}
        calls = message.get("tool_calls") or []
        if not calls:
            return {"status": "success" if observations and any(item.get("status") == "success" for item in observations) else "no_tool_call",
                    "message": message.get("content") or "", "observations": observations, "trace": trace}
        if choice.get("finish_reason") == "length":
            raise ValueError("模型工具调用响应不完整。")
        if len(calls) != 1:
            raise ValueError("每轮暂只接受一个工具调用。")
        call = calls[0]
        function = call.get("function") or {}
        observation = registry.execute(function.get("name", ""), function.get("arguments", "{}"), expected_media_type)
        observations.append(observation)
        trace_observation = {key: value for key, value in observation.items() if key != "values"}
        trace.append({"tool": function.get("name", ""), **trace_observation})
        messages.extend([
            {"role": "assistant", "content": message.get("content") or "", "tool_calls": [call]},
            {"role": "tool", "tool_call_id": call.get("id", ""),
             "content": json.dumps(observation, ensure_ascii=False, default=str)},
        ])
    if observations and any(item.get("status") == "success" for item in observations):
        return {"status": "success", "message": "工具已执行并通过校验。", "observations": observations, "trace": trace}
    raise ValueError("工具调用达到轮数上限，仍未得到成功结果。")
