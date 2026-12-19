from __future__ import annotations

from typing import Any

from app.tools.base import BaseTool
from app.tools.mcp_gateway import MCPGateway


class CreateRepairDraftTool(BaseTool):
    name = "create_repair_draft"
    description = "Create a campus repair draft through the campus MCP server."
    risk_level = "medium"
    mode = "draft"
    requires_confirmation = True

    def __init__(self) -> None:
        self.gateway = MCPGateway()

    def arguments_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "topic": {"type": "string"},
                "location": {"type": "string"},
                "details": {"type": "string"},
            },
            "required": ["topic"],
        }

    def selection_hint(self) -> str:
        return "适用于生成宿舍、空调、设施报修草稿；只生成草稿，不会直接提交。"

    def selection_examples(self) -> list[str]:
        return ["帮我写宿舍空调报修内容", "生成报修草稿"]

    def run(self, **kwargs: Any) -> dict[str, Any]:
        return self.gateway.call_tool(self.name, kwargs)
