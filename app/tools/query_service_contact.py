from __future__ import annotations

from typing import Any

from app.tools.base import BaseTool
from app.tools.mcp_gateway import MCPGateway


class QueryServiceContactTool(BaseTool):
    name = "query_service_contact"
    description = "Query public service contacts through the campus MCP server."
    risk_level = "low"
    mode = "read"

    def __init__(self) -> None:
        self.gateway = MCPGateway()

    def arguments_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {"department": {"type": "string"}},
            "required": ["department"],
        }

    def selection_hint(self) -> str:
        return "适用于查询部门电话、邮箱、位置、联系方式。"

    def selection_examples(self) -> list[str]:
        return ["校医院怎么联系", "保卫处电话是多少"]

    def run(self, **kwargs: Any) -> dict[str, Any]:
        return self.gateway.call_tool(self.name, kwargs)
