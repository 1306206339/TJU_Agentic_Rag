from __future__ import annotations

import hashlib
import json
from typing import Any


def build_confirmation_id(session_id: str, tool_name: str, arguments: dict[str, Any]) -> str:
    payload = json.dumps(
        {"session_id": session_id, "tool_name": tool_name, "arguments": arguments},
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def build_tool_preview(tool_name: str, arguments: dict[str, Any]) -> str:
    if tool_name == "create_repair_draft":
        return "\n".join(
            [
                "已生成待确认的草稿执行预览：",
                f"- 工具：{tool_name}",
                f"- 事项：{arguments.get('topic', '')}",
                f"- 地点：{arguments.get('location', '')}",
                f"- 描述：{arguments.get('details', '')}",
                "如需执行，请调用确认接口。",
            ]
        )
    if tool_name == "create_ticket_draft":
        return "\n".join(
            [
                "已生成待确认的工单草稿预览：",
                f"- 标题：{arguments.get('title', '')}",
                f"- 内容：{arguments.get('body', '')}",
                "如需执行，请调用确认接口。",
            ]
        )
    return "\n".join(
        [
            "已生成待确认的工具执行预览：",
            f"- 工具：{tool_name}",
            f"- 参数：{json.dumps(arguments, ensure_ascii=False)}",
            "如需执行，请调用确认接口。",
        ]
    )
