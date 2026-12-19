from __future__ import annotations

from typing import Any

from app.security.opa_client import OPAClient


class GuardrailService:
    def __init__(self) -> None:
        self.opa = OPAClient()

    def check_tool_access(
        self,
        *,
        user_id: str,
        role: str,
        department: str | None,
        task_type: str,
        tool_name: str,
        risk_level: str,
        parameters: dict[str, Any],
    ) -> dict[str, Any]:
        return self.opa.evaluate(
            {
                "user_id": user_id,
                "role": role,
                "department": department,
                "task_type": task_type,
                "tool_name": tool_name,
                "risk_level": risk_level,
                "parameters": parameters,
            }
        )
