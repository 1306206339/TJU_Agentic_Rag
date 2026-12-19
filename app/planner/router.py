from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Protocol

import httpx

from app.core.config import get_settings


ALLOWED_TASK_TYPES = {
    "faq",
    "action_request",
    "compare_sources",
    "policy_interpretation",
    "summarize_case",
    "need_clarification",
    "chitchat",
}
ALLOWED_RISK_LEVELS = {"low", "medium", "high"}
DEFAULT_CLARIFICATION_QUESTION = "问题有些短。你想查询哪个制度、客户、项目或时间范围？"


@dataclass(slots=True)
class RoutedTask:
    task_type: str
    risk_level: str
    needs_clarification: bool
    clarification_question: str | None = None
    route_source: str = "rule"
    confidence: float | None = None
    fallback_reason: str | None = None


class TaskRouterAnalyzer(Protocol):
    def analyze(self, *, normalized_query: str, rule_route: RoutedTask) -> RoutedTask: ...


class NullTaskRouterAnalyzer:
    def analyze(self, *, normalized_query: str, rule_route: RoutedTask) -> RoutedTask:
        return RoutedTask(
            task_type=rule_route.task_type,
            risk_level=rule_route.risk_level,
            needs_clarification=rule_route.needs_clarification,
            clarification_question=rule_route.clarification_question,
            route_source="rule",
        )


class OpenAITaskRouter:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.enabled = self.settings.enable_llm_task_routing and bool(self.settings.openai_api_key)

    def analyze(self, *, normalized_query: str, rule_route: RoutedTask) -> RoutedTask:
        if not self.enabled:
            return RoutedTask(
                task_type=rule_route.task_type,
                risk_level=rule_route.risk_level,
                needs_clarification=rule_route.needs_clarification,
                clarification_question=rule_route.clarification_question,
                route_source="rule",
            )

        response_text = self._request_route(normalized_query=normalized_query, rule_route=rule_route)
        return self._parse_route(response_text)

    def _request_route(self, *, normalized_query: str, rule_route: RoutedTask) -> str:
        prompt = (
            "你是校园智能体的第一层任务路由器。"
            "请判断用户问题最合适的 task_type、risk_level，以及是否需要澄清。"
            "task_type 只能是 faq, action_request, compare_sources, policy_interpretation, "
            "summarize_case, need_clarification, chitchat 之一。"
            "risk_level 只能是 low, medium, high 之一。"
            "chitchat 适用于寒暄、自我介绍、模型身份、能力介绍、致谢等闲聊。"
            "need_clarification 只在问题过短、指代不明、目标不清时使用。"
            "输出 JSON，不要输出解释性文本。"
            '格式为 {"task_type":"chitchat","risk_level":"low","needs_clarification":false,'
            '"clarification_question":null,"confidence":0.91}。'
        )
        user_payload = {
            "query": normalized_query,
            "rule_route": {
                "task_type": rule_route.task_type,
                "risk_level": rule_route.risk_level,
                "needs_clarification": rule_route.needs_clarification,
                "clarification_question": rule_route.clarification_question,
            },
        }
        response = httpx.post(
            f"{self.settings.openai_base_url.rstrip('/')}/chat/completions",
            headers={
                "Authorization": f"Bearer {self.settings.openai_api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": self.settings.openai_model,
                "temperature": 0.0,
                "messages": [
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
                ],
            },
            timeout=self.settings.llm_task_router_timeout_seconds,
        )
        response.raise_for_status()
        payload = response.json()
        return payload.get("choices", [{}])[0].get("message", {}).get("content", "")

    def _parse_route(self, response_text: str) -> RoutedTask:
        if not response_text:
            raise ValueError("Empty task routing response")
        try:
            payload = json.loads(response_text)
        except json.JSONDecodeError:
            start = response_text.find("{")
            end = response_text.rfind("}")
            if start == -1 or end == -1 or start >= end:
                raise ValueError("Task router response is not valid JSON")
            payload = json.loads(response_text[start : end + 1])

        task_type = payload.get("task_type")
        if not isinstance(task_type, str) or task_type not in ALLOWED_TASK_TYPES:
            raise ValueError("Task router returned invalid task_type")

        risk_level = payload.get("risk_level", "low")
        if not isinstance(risk_level, str) or risk_level not in ALLOWED_RISK_LEVELS:
            risk_level = "low"

        needs_clarification = bool(payload.get("needs_clarification", False))
        clarification_question = payload.get("clarification_question")
        if not isinstance(clarification_question, str) or not clarification_question.strip():
            clarification_question = DEFAULT_CLARIFICATION_QUESTION if needs_clarification else None

        confidence = payload.get("confidence")
        if isinstance(confidence, (int, float)):
            confidence = float(confidence)
        else:
            confidence = None

        return RoutedTask(
            task_type=task_type,
            risk_level=risk_level,
            needs_clarification=needs_clarification,
            clarification_question=clarification_question,
            route_source="llm",
            confidence=confidence,
        )


def route_task(query: str) -> RoutedTask:
    normalized = query.lower().strip()

    action_keywords = ["创建", "发起", "审批", "建单", "create", "approve", "ticket", "send"]
    compare_keywords = ["比较", "差异", "冲突", "一致", "versus", "compare"]
    policy_keywords = ["制度", "政策", "规范", "rule", "policy"]
    summary_keywords = ["汇总", "总结", "摘要", "summarize", "summary"]
    chitchat_keywords = [
        "你好",
        "您好",
        "嗨",
        "hello",
        "hi",
        "谢谢",
        "thank",
        "哈哈",
        "在吗",
        "你是谁",
        "你是什么",
        "你是什么模型",
        "你是哪个模型",
        "你能做什么",
        "你会什么",
        "介绍一下你自己",
        "早上好",
        "晚上好",
    ]

    if any(keyword in normalized for keyword in chitchat_keywords):
        return RoutedTask(task_type="chitchat", risk_level="low", needs_clarification=False, route_source="rule")

    if any(keyword in normalized for keyword in action_keywords):
        return RoutedTask(
            task_type="action_request",
            risk_level="medium",
            needs_clarification=False,
            route_source="rule",
        )

    if any(keyword in normalized for keyword in compare_keywords):
        return RoutedTask(
            task_type="compare_sources",
            risk_level="low",
            needs_clarification=False,
            route_source="rule",
        )

    if any(keyword in normalized for keyword in policy_keywords):
        return RoutedTask(
            task_type="policy_interpretation",
            risk_level="low",
            needs_clarification=False,
            route_source="rule",
        )

    if any(keyword in normalized for keyword in summary_keywords):
        return RoutedTask(
            task_type="summarize_case",
            risk_level="low",
            needs_clarification=False,
            route_source="rule",
        )

    if len(normalized) < 8:
        return RoutedTask(
            task_type="need_clarification",
            risk_level="low",
            needs_clarification=True,
            clarification_question=DEFAULT_CLARIFICATION_QUESTION,
            route_source="rule",
        )

    return RoutedTask(task_type="faq", risk_level="low", needs_clarification=False, route_source="rule")


def route_task_with_llm(
    query: str,
    *,
    analyzer: TaskRouterAnalyzer | None = None,
) -> RoutedTask:
    rule_route = route_task(query)
    router = analyzer or OpenAITaskRouter()
    try:
        routed = router.analyze(normalized_query=query, rule_route=rule_route)
    except httpx.TimeoutException:
        routed = route_task(query)
        routed.fallback_reason = "timeout"
        return routed
    except httpx.HTTPError:
        routed = route_task(query)
        routed.fallback_reason = "http_error"
        return routed
    except ValueError:
        routed = route_task(query)
        routed.fallback_reason = "parse_error"
        return routed

    if routed.route_source != "llm":
        return routed

    threshold = get_settings().llm_task_router_confidence_threshold
    if routed.confidence is None or routed.confidence < threshold:
        fallback = route_task(query)
        fallback.fallback_reason = "low_confidence"
        return fallback
    return routed
