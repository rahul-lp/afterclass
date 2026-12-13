import asyncio
import json
from collections.abc import Callable
from dataclasses import dataclass

from openai.types.responses import Response


@dataclass(frozen=True)
class ResponseTool:
    name: str
    description: str
    parameters: dict
    execute: Callable[[dict], dict]


class Tools:
    """Allowlisted tools with at most one execution per settled Luna turn."""

    def __init__(self, *tools: ResponseTool):
        self.tools = {tool.name: tool for tool in tools}
        self.result: tuple[str, dict, str] | None = None

    def options(self) -> dict:
        return {"tools": [{
            "type": "function", "name": tool.name, "description": tool.description, "strict": True,
            "parameters": tool.parameters,
        } for tool in self.tools.values()], "parallel_tool_calls": False}

    def output(self, response: Response, current: Callable[[], bool]) -> tuple[str, dict] | None:
        calls = [item for item in response.output if item.type == "function_call"]
        if response.status != "completed" or not calls:
            return None
        if not current():
            raise asyncio.CancelledError
        if len(calls) != 1:
            raise ValueError("Expected at most one Luna function call")
        call = calls[0]
        tool = self.tools.get(call.name)
        try:
            args = json.loads(call.arguments)
        except ValueError:
            args = None
        if self.result is not None and tool is not None and self.result[:2] == (tool.name, args):
            _, _, payload = self.result
        elif self.result is None and tool is not None and isinstance(args, dict):
            payload = json.dumps(tool.execute(args), ensure_ascii=False)
            self.result = (tool.name, args, payload)
        else:
            payload = '{"status":"error","reason":"invalid_or_retried_tool_request"}'
        return call.name if tool else "", {"type": "function_call_output", "call_id": call.call_id, "output": payload}


def read_tool(name: str, description: str, read: Callable[[], dict]) -> ResponseTool:
    def execute(args: dict) -> dict:
        return read() if not args else {"status": "error", "reason": "invalid_tool_request"}

    return ResponseTool(name, description,
                        {"type": "object", "properties": {}, "required": [], "additionalProperties": False}, execute)
