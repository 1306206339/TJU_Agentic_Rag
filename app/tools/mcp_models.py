from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(slots=True)
class MCPToolResult:
    status: str
    tool_name: str
    result_type: str
    title: str = ""
    summary: str = ""
    payload: dict[str, Any] = field(default_factory=dict)
    items: list[dict[str, Any]] = field(default_factory=list)
    url: str | None = None
    source_url: str | None = None
    next_step: str | None = None
    message: str = ""

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def format_mcp_tool_result(result: dict[str, Any]) -> str:
    result_type = result.get("result_type", "")
    title = result.get("title", "")
    summary = result.get("summary", "")
    message = result.get("message", "")
    lines: list[str] = []
    if title:
        lines.append(title)
    if summary:
        lines.append(summary)
    if message:
        lines.append(message)

    if result_type == "link":
        if result.get("url"):
            lines.append(f"入口链接：{result['url']}")
        usage_hint = result.get("payload", {}).get("usage_hint")
        if usage_hint:
            lines.append(f"使用提示：{usage_hint}")
    elif result_type == "public_info":
        for item in result.get("items", [])[:5]:
            lines.append(f"- {item.get('label', '')}: {item.get('value', '')}")
        if result.get("source_url"):
            lines.append(f"来源：{result['source_url']}")
    elif result_type == "draft":
        body = result.get("payload", {}).get("body")
        if body:
            lines.append(f"草稿内容：{body}")
        next_step = result.get("next_step")
        if next_step:
            lines.append(f"下一步：{next_step}")
        service_url = result.get("payload", {}).get("service_url")
        if service_url:
            lines.append(f"提交入口：{service_url}")

    return "\n".join(line for line in lines if line)
