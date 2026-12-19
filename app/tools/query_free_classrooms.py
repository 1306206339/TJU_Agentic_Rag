from __future__ import annotations

from typing import Any

from app.tools.base import BaseTool
from app.tools.mcp_gateway import MCPGateway


class QueryFreeClassroomsTool(BaseTool):
    name = "query_free_classrooms"
    description = "Query public free classroom references through the campus MCP server."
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
        return "适用于查询空闲教室、自习室地点、晚间自习空间。"

    def run(self, **kwargs: Any) -> dict[str, Any]:
        return self.gateway.call_tool(self.name, kwargs)
