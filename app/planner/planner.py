from __future__ import annotations

from typing import Literal


NextAction = Literal["clarify", "answer", "execute_tool", "deny"]


def decide_next_action(
    *,
    task_type: str,
    needs_clarification: bool,
    evidence_count: int,
    risk_level: str,
) -> NextAction:
    if needs_clarification:
        return "clarify"

    if evidence_count == 0 and task_type != "action_request":
        return "clarify"

    if task_type == "action_request":
        return "execute_tool"

    if risk_level == "high":
        return "deny"

    return "answer"
