from __future__ import annotations

from typing import Any

from app.tools.base import BaseTool
from app.tools.mcp_gateway import MCPGateway


class RecommendServiceEntryTool(BaseTool):
    name = "recommend_service_entry"
    description = "Recommend a public campus service entry through the campus MCP server."
    risk_level = "low"
    mode = "read"

    def __init__(self) -> None:
        self.gateway = MCPGateway()

    def arguments_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "service": {"type": "string"},
                "campus": {"type": "string", "enum": ["北洋园", "卫津路", "六里台"]},
            },
            "required": ["service"],
        }

    def selection_hint(self) -> str:
        return "适用于需要推荐某项校园服务办理入口，但不一定明确要官网链接的场景。"

    def run(self, **kwargs: Any) -> dict[str, Any]:
        return self.gateway.call_tool(self.name, kwargs)
