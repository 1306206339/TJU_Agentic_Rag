from __future__ import annotations

import re
from typing import Any


_FOLLOW_UP_MARKERS = ("那", "呢", "电话呢", "入口呢", "链接呢", "联系方式呢", "还有呢", "那如果")
_GENERIC_FILLERS = {"那", "呢", "呀", "啊", "吗", "嘛", "请问", "一下", "这个", "那个"}
_INTENT_SUFFIX = {
    "time": "时间",
    "location": "地点",
    "contact": "联系方式",
    "process": "流程",
    "policy": "规定",
    "compare": "区别",
    "overview": "说明",
}
_CAMPUS_NAMES = ("北洋园", "卫津路", "六里台")


def resolve_query_with_history(
    query: str,
    history: list[dict[str, Any]],
    user_memory_profile: dict[str, Any] | None = None,
    memory_context: dict[str, Any] | None = None,
    active_task_memory: dict[str, Any] | None = None,
    episodic_memories: list[dict[str, Any]] | None = None,
) -> tuple[str, bool, dict[str, Any]]:
    normalized = query.strip()
    if not normalized:
        return normalized, False, {}
    if not history and not active_task_memory:
        return normalized, False, {}
    if not _looks_like_follow_up(normalized):
        return normalized, False, {}

    last_turn = history[-1] if history else {}
    analysis = last_turn.get("query_analysis", {}) if isinstance(last_turn, dict) else {}
    base_entities = _dedupe(
        [
            entity
            for entity in analysis.get("entities", [])
            if isinstance(entity, str) and entity not in _CAMPUS_NAMES
        ]
    )
    memory_context = memory_context or {}
    active_task_memory = active_task_memory or {}
    episodic_memories = episodic_memories or []
    active_entities = [
        entity
        for entity in active_task_memory.get("entities", [])
        if isinstance(entity, str) and entity not in _CAMPUS_NAMES
    ]
    base_entities = _dedupe([*base_entities, *active_entities])
    if not base_entities:
        profile = user_memory_profile or {}
        top_entities = profile.get("top_entities", [])
        base_entities = [entity for entity in top_entities if isinstance(entity, str)][:2]
    if not base_entities:
        episodic_entities: list[str] = []
        for memory in episodic_memories[:3]:
            for entity in memory.get("value_json", {}).get("entities", []):
                if isinstance(entity, str) and entity not in _CAMPUS_NAMES:
                    episodic_entities.append(entity)
        base_entities = _dedupe(episodic_entities)[:2]

    current_core = _strip_follow_up_markers(normalized)
    current_campus = _extract_campus(normalized)
    if not current_campus:
        current_campus = (
            active_task_memory.get("campus")
            or (memory_context.get("preferred_campus") if isinstance(memory_context.get("preferred_campus"), str) else "")
            or ((user_memory_profile or {}).get("top_campuses") or [""])[0]
        )
    intent = analysis.get("retrieval_intent", "overview")
    resolved_references = {
        "entities": base_entities[:2],
        "campus": current_campus,
        "intent": intent,
        "active_task": active_task_memory.get("summary", ""),
    }

    if any(term in normalized for term in ("电话", "联系方式", "联系")) and base_entities:
        return " ".join([*base_entities[:2], "联系方式"]).strip(), True, resolved_references
    if any(term in normalized for term in ("入口", "链接", "网址", "官网")) and base_entities:
        components = [current_campus, *base_entities[:2], "入口"]
        return _join_unique(components), True, resolved_references
    if any(term in normalized for term in ("几点", "开放", "时间", "什么时候")) and base_entities:
        components = [current_campus, *base_entities[:2], "时间"]
        return _join_unique(components), True, resolved_references
    if any(term in normalized for term in ("确认", "提交", "继续", "就这个", "按这个")):
        task_summary = active_task_memory.get("summary") or " ".join(base_entities[:2])
        resolved = _join_unique([task_summary, normalized])
        if resolved and resolved != normalized:
            return resolved, True, resolved_references

    components = [current_core, current_campus, *base_entities[:2], _INTENT_SUFFIX.get(intent, "说明")]
    resolved = _join_unique(components)
    if resolved and resolved != normalized:
        return resolved, True, resolved_references
    return normalized, False, resolved_references


def _looks_like_follow_up(query: str) -> bool:
    if len(query) <= 12:
        return True
    return any(marker in query for marker in _FOLLOW_UP_MARKERS)


def _strip_follow_up_markers(query: str) -> str:
    lowered = query.strip()
    lowered = re.sub(r"^(那如果|那要是|那|如果是|要是)", "", lowered)
    lowered = re.sub(r"(呢|呀|啊|吗|嘛)$", "", lowered)
    parts = [part for part in re.split(r"\s+", lowered) if part and part not in _GENERIC_FILLERS]
    return " ".join(parts).strip()


def _extract_campus(query: str) -> str:
    for campus in _CAMPUS_NAMES:
        if campus in query:
            return campus
    return ""


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    output: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            output.append(value)
    return output


def _join_unique(values: list[str]) -> str:
    cleaned = _dedupe([value.strip() for value in values if isinstance(value, str) and value.strip()])
    return " ".join(cleaned).strip()
