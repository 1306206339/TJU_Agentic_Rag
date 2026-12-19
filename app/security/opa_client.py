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
            result = payload.get("result") if isinstance(payload, dict) else None
            if isinstance(result, dict) and isinstance(result.get("allow"), bool):
                return result
            return {"allow": result is True}
        except (httpx.HTTPError, ValueError):
            return self._local_policy(input_data)

    @staticmethod
    def _local_policy(data: dict[str, Any]) -> dict[str, Any]:
        name = data.get("tool_name")
        role = data.get("role")
        allowed = name in {
            "search_docs", "read_doc", "query_library_hours", "query_service_contact",
            "open_service_link", "recommend_service_entry", "query_free_classrooms",
        }
        if name == "create_ticket_draft":
            allowed = role == "manager"
        elif name == "create_repair_draft":
            allowed = role in {"employee", "manager", "student", "staff"}
        return {"allow": allowed, "reason": "local fallback policy"}
