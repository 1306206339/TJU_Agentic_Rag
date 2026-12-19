from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from app.tools.campus_catalog import detect_campus, match_contact, match_service


@dataclass(slots=True)
class ToolSelection:
    tool_name: str
    arguments: dict[str, Any] = field(default_factory=dict)
    force_execute: bool = False

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def suggest_tool_call(query: str, query_analysis: dict[str, Any]) -> ToolSelection | None:
    normalized = query.strip()
    campus = detect_campus(normalized)

    if any(term in normalized for term in ("入口", "链接", "网址", "官网")):
        service = match_service(normalized)
        if service:
            return ToolSelection(
                tool_name="open_service_link",
                arguments={"service": service["service"], "campus": campus},
                force_execute=True,
            )

    if "图书馆" in normalized and any(term in normalized for term in ("时间", "开到几点", "开放", "闭馆", "几点")):
        return ToolSelection(
            tool_name="query_library_hours",
            arguments={"campus": campus},
            force_execute=True,
        )

    if any(term in normalized for term in ("联系方式", "电话", "联系谁", "咨询电话")):
        contact = match_contact(normalized)
        if contact:
            return ToolSelection(
                tool_name="query_service_contact",
                arguments={"department": contact["department"]},
                force_execute=True,
            )

    if any(term in normalized for term in ("空闲教室", "自习室")) and any(
        term in normalized for term in ("哪里", "哪儿", "晚上", "空闲", "地点")
    ):
        return ToolSelection(
            tool_name="query_free_classrooms",
            arguments={"campus": campus},
            force_execute=True,
        )

    if any(term in normalized for term in ("报修草稿", "生成报修", "报修内容", "帮我写报修")):
        return ToolSelection(
            tool_name="create_repair_draft",
            arguments={
                "topic": normalized,
                "location": f"{campus}宿舍",
                "details": normalized,
            },
            force_execute=True,
        )

    service = match_service(normalized)
    if service and any(term in normalized for term in ("系统", "服务", "入口")):
        return ToolSelection(
            tool_name="recommend_service_entry",
            arguments={"service": service["service"], "campus": campus},
            force_execute=True,
        )

    retrieval_intent = query_analysis.get("retrieval_intent")
    if retrieval_intent == "contact":
        contact = match_contact(normalized)
        if contact:
            return ToolSelection(
                tool_name="query_service_contact",
                arguments={"department": contact["department"]},
            )

    return None
