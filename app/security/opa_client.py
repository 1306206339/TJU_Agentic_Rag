from __future__ import annotations

from typing import Any

import httpx

from app.core.config import get_settings


class OPAClient:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.url = f"{self.settings.opa_url.rstrip('/')}{self.settings.opa_policy_path}"

    def evaluate(self, input_data: dict[str, Any]) -> dict[str, Any]:
        try:
            response = httpx.post(self.url, json={"input": input_data}, timeout=3.0)
            response.raise_for_status()
            payload = response.json()
            result = payload.get("result")
            if isinstance(result, dict):
                return result
            return {"allow": bool(result)}
        except Exception:
            tool_name = input_data.get("tool_name", "")
            write_tools = {"send_email", "approve_workflow"}
            draft_tools = {"create_ticket_draft", "create_repair_draft"}
            is_write = tool_name in write_tools
            is_draft = tool_name in draft_tools
            if is_write and not self.settings.enable_write_tools:
                return {"allow": False, "reason": "write tools disabled by local fallback policy"}
            if is_draft:
                return {"allow": True, "reason": "draft tool allowed by local fallback policy"}
            return {"allow": True, "reason": "local fallback policy"}
