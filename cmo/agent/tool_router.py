from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from cmo.tools.base import Tool


class ToolRouter:
    def __init__(self):
        self.tools: dict[str, Tool] = {}

    def register(self, tool: Tool):
        self.tools[tool.name] = tool

    def get_tool_schemas(self) -> list[dict]:
        """Return Anthropic-format tool definitions."""
        return [
            {
                "name": tool.name,
                "description": tool.description,
                "input_schema": tool.parameters(),
            }
            for tool in self.tools.values()
        ]

    def execute(self, name: str, input_data: dict) -> str:
        tool = self.tools.get(name)
        if not tool:
            return f"Error: unknown tool '{name}'"
        try:
            return tool.execute(**input_data)
        except Exception as e:
            return f"Error executing {name}: {e}"
