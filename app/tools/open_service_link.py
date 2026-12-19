from __future__ import annotations

from typing import Any

from app.tools.base import BaseTool
from app.tools.mcp_gateway import MCPGateway


class OpenServiceLinkTool(BaseTool):
    name = "open_service_link"
    description = "Return a public campus service entry link through the campus MCP server."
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
        return "适用于明确要官网、网址、链接、系统入口的问题。"

    def selection_examples(self) -> list[str]:
        return ["选课系统入口在哪", "统一身份认证官网"]

    def run(self, **kwargs: Any) -> dict[str, Any]:
        return self.gateway.call_tool(self.name, kwargs)
