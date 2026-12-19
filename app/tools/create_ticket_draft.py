from __future__ import annotations

from datetime import datetime
from typing import Any

from app.tools.base import BaseTool


class CreateTicketDraftTool(BaseTool):
    name = "create_ticket_draft"
    description = "Create a low-risk draft ticket from the current task context."
    risk_level = "medium"
    mode = "draft"
    requires_confirmation = True

    def arguments_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "body": {"type": "string"},
            },
            "required": [],
        }

    def selection_hint(self) -> str:
        return "适用于需要生成低风险工单草稿的场景；只生成草稿，不会直接创建真实工单。"

    def run(self, **kwargs: Any) -> dict[str, Any]:
        return {
            "ticket_id": f"DRAFT-{datetime.utcnow().strftime('%Y%m%d%H%M%S')}",
            "title": kwargs.get("title", "Knowledge task draft"),
            "body": kwargs.get("body", ""),
            "status": "draft_created",
        }
