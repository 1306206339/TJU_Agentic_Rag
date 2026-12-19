from __future__ import annotations

from typing import Any, Callable

from app.tools.campus_catalog import load_campus_catalog


def _catalog() -> dict[str, Any]:
    return load_campus_catalog()


def _match_service(service: str) -> dict[str, Any] | None:
    normalized = service.lower()
    for entry in _catalog().get("service_links", []):
        terms = [entry.get("service", ""), *entry.get("aliases", [])]
        if any(term and term.lower() == normalized for term in terms):
            return entry
        if any(term and term.lower() in normalized for term in terms):
            return entry
    return None


def _match_contact(department: str) -> dict[str, Any] | None:
    normalized = department.lower()
    for entry in _catalog().get("contacts", []):
        name = entry.get("department", "")
        if name and (name.lower() == normalized or name.lower() in normalized):
            return entry
    return None


def query_library_hours(campus: str = "北洋园") -> dict[str, Any]:
    details = _catalog().get("library_hours", {}).get(campus) or _catalog().get("library_hours", {}).get("北洋园", {})
    return {
        "status": "success",
        "result_type": "public_info",
        "title": details.get("title", f"{campus}图书馆开放时间"),
        "summary": details.get("summary", "暂无公开开放时间，请以现场公告为准。"),
        "items": details.get("items", []),
        "source_url": details.get("source_url"),
    }


def query_service_contact(department: str) -> dict[str, Any]:
    contact = _match_contact(department)
    if not contact:
        return {
            "status": "error",
            "result_type": "public_info",
            "title": "未找到联系方式",
            "summary": f"没有找到与 {department} 对应的公开联系方式。",
            "items": [],
        }
    return {
        "status": "success",
        "result_type": "public_info",
        "title": f"{contact['department']} 联系方式",
        "summary": f"可通过电话或邮箱联系 {contact['department']}。",
        "items": [
            {"label": "电话", "value": contact.get("phone", "")},
            {"label": "邮箱", "value": contact.get("email", "")},
            {"label": "位置", "value": contact.get("location", "")},
        ],
    }


def open_service_link(service: str, campus: str = "北洋园") -> dict[str, Any]:
    entry = _match_service(service)
    if not entry:
        return {
            "status": "error",
            "result_type": "link",
            "title": "未找到服务入口",
            "summary": f"没有找到与 {service} 对应的公开入口。",
            "message": "请尝试更具体的服务名称。",
        }
    return {
        "status": "success",
        "result_type": "link",
        "title": f"{entry['service']}入口",
        "summary": entry.get("description", ""),
        "url": entry.get("url"),
        "payload": {
            "campus": campus,
            "usage_hint": entry.get("usage_hint", ""),
        },
    }


def recommend_service_entry(service: str, campus: str = "北洋园") -> dict[str, Any]:
    entry = _match_service(service)
    if not entry:
        return {
            "status": "error",
            "result_type": "link",
            "title": "未找到推荐入口",
            "summary": f"没有找到与 {service} 对应的服务入口。",
            "message": "请尝试更具体的服务名称。",
        }
    return {
        "status": "success",
        "result_type": "link",
        "title": f"{entry['service']}推荐入口",
        "summary": entry.get("description", ""),
        "url": entry.get("url"),
        "payload": {
            "campus": campus,
            "usage_hint": entry.get("usage_hint", ""),
        },
    }


def query_free_classrooms(campus: str = "北洋园") -> dict[str, Any]:
    details = _catalog().get("free_classrooms", {}).get(campus) or _catalog().get("free_classrooms", {}).get("北洋园", {})
    return {
        "status": "success",
        "result_type": "public_info",
        "title": details.get("title", f"{campus}空闲教室参考"),
        "summary": details.get("summary", "暂无公开空闲教室数据，请以当天现场安排为准。"),
        "items": details.get("items", []),
        "source_url": details.get("source_url"),
    }


def create_repair_draft(topic: str, location: str = "北洋园宿舍", details: str = "") -> dict[str, Any]:
    service = _match_service("宿舍报修")
    body = f"报修事项：{topic}。发生地点：{location}。问题描述：{details or topic}。"
    return {
        "status": "success",
        "result_type": "draft",
        "title": "宿舍报修草稿",
        "summary": "已生成可直接复制使用的报修草稿。",
        "payload": {
            "body": body,
            "structured_fields": {
                "location": location,
                "topic": topic,
                "details": details or topic,
            },
            "service_url": service.get("url") if service else None,
        },
        "next_step": "请确认草稿内容后，再前往报修入口提交。",
    }


TOOL_HANDLERS: dict[str, Callable[..., dict[str, Any]]] = {
    "query_library_hours": query_library_hours,
    "query_service_contact": query_service_contact,
    "open_service_link": open_service_link,
    "recommend_service_entry": recommend_service_entry,
    "query_free_classrooms": query_free_classrooms,
    "create_repair_draft": create_repair_draft,
}

