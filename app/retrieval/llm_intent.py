from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Protocol

import httpx

from app.core.config import get_settings


ALLOWED_INTENTS = {"location", "process", "time", "contact", "compare", "policy", "overview"}


@dataclass(slots=True)
class IntentResult:
    retrieval_intent: str | None = None
    entities: list[str] = field(default_factory=list)
    confidence: float | None = None
    needs_clarification: bool = False


class IntentAnalyzer(Protocol):
    def analyze(
        self,
        *,
        normalized_query: str,
        rule_intent: str,
        rule_entities: list[str],
    ) -> IntentResult: ...


class NullIntentAnalyzer:
    def analyze(
        self,
        *,
        normalized_query: str,
        rule_intent: str,
        rule_entities: list[str],
    ) -> IntentResult:
        return IntentResult()


class OpenAIIntentAnalyzer:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.enabled = self.settings.enable_llm_intent_recognition and bool(self.settings.openai_api_key)

    def analyze(
        self,
        *,
        normalized_query: str,
        rule_intent: str,
        rule_entities: list[str],
    ) -> IntentResult:
        if not self.enabled:
            return IntentResult()

        response_text = self._request_intent(
            normalized_query=normalized_query,
            rule_intent=rule_intent,
            rule_entities=rule_entities,
        )
        return self._parse_result(response_text)

    def _request_intent(
        self,
        *,
        normalized_query: str,
        rule_intent: str,
        rule_entities: list[str],
    ) -> str:
        prompt = (
            "你是校园知识库查询理解器。"
            "请为用户问题识别最合适的 retrieval_intent，并抽取显式实体。"
            "retrieval_intent 只能是 location, process, time, contact, compare, policy, overview 之一。"
            "不要编造不存在的新实体，不要输出解释性文本。"
            "输出 JSON 对象，格式为 "
            '{"retrieval_intent":"process","entities":["图书馆","阅览座位"],"confidence":0.82,"needs_clarification":false}。'
        )
        user_payload = {
            "query": normalized_query,
            "rule_intent": rule_intent,
            "rule_entities": rule_entities,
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
            timeout=self.settings.llm_intent_timeout_seconds,
        )
        response.raise_for_status()
        payload = response.json()
        return payload.get("choices", [{}])[0].get("message", {}).get("content", "")

    def _parse_result(self, response_text: str) -> IntentResult:
        if not response_text:
            return IntentResult()
        try:
            payload = json.loads(response_text)
        except json.JSONDecodeError:
            start = response_text.find("{")
            end = response_text.rfind("}")
            if start == -1 or end == -1 or start >= end:
                return IntentResult()
            try:
                payload = json.loads(response_text[start : end + 1])
            except json.JSONDecodeError:
                return IntentResult()

        retrieval_intent = payload.get("retrieval_intent")
        if not isinstance(retrieval_intent, str) or retrieval_intent not in ALLOWED_INTENTS:
            retrieval_intent = None

        raw_entities = payload.get("entities", [])
        entities: list[str] = []
        if isinstance(raw_entities, list):
            for item in raw_entities:
                if isinstance(item, str):
                    cleaned = item.strip()
                    if cleaned and cleaned not in entities:
                        entities.append(cleaned)

        confidence = payload.get("confidence")
        if isinstance(confidence, (int, float)):
            confidence = float(confidence)
        else:
            confidence = None

        needs_clarification = bool(payload.get("needs_clarification", False))
        return IntentResult(
            retrieval_intent=retrieval_intent,
            entities=entities,
            confidence=confidence,
            needs_clarification=needs_clarification,
        )
