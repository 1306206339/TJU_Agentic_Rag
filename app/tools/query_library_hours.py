from __future__ import annotations

from typing import Any

from app.tools.base import BaseTool
from app.tools.mcp_gateway import MCPGateway


class QueryLibraryHoursTool(BaseTool):
    name = "query_library_hours"
    description = "Query public library hours through the campus MCP server."
    risk_level = "low"
    mode = "read"

    def __init__(self) -> None:
        self.gateway = MCPGateway()

    def arguments_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "campus": {"type": "string", "enum": ["北洋园", "卫津路", "六里台"]},
            },
            "required": ["campus"],
        }

    def selection_hint(self) -> str:
        return "适用于图书馆开放时间、闭馆时间、开到几点等问题。"

    def selection_examples(self) -> list[str]:
        return ["北洋园图书馆今天开到几点", "卫津路图书馆开放时间"]

    def run(self, **kwargs: Any) -> dict[str, Any]:
        return self.gateway.call_tool(self.name, kwargs)
