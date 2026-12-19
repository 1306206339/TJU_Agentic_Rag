from __future__ import annotations

import json
from typing import Any, Protocol

import httpx

from app.core.config import get_settings


class MultiQueryGenerator(Protocol):
    def generate(
        self,
        *,
        normalized_query: str,
        retrieval_intent: str,
        entities: list[str],
        filters: dict[str, Any],
        boost_terms: list[str],
    ) -> list[str]: ...


class OpenAIMultiQueryGenerator:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.enabled = self.settings.enable_llm_multi_query and bool(self.settings.openai_api_key)

    def generate(
        self,
        *,
        normalized_query: str,
        retrieval_intent: str,
        entities: list[str],
        filters: dict[str, Any],
        boost_terms: list[str],
    ) -> list[str]:
        if not self.enabled or not self._should_generate(normalized_query, retrieval_intent):
            return []

        response_text = self._request_queries(
            normalized_query=normalized_query,
            retrieval_intent=retrieval_intent,
            entities=entities,
            filters=filters,
            boost_terms=boost_terms,
        )
        return self._parse_queries(response_text)

    def _should_generate(self, normalized_query: str, retrieval_intent: str) -> bool:
        if retrieval_intent in {"process", "time", "compare", "overview", "policy"}:
            return True
        return len(normalized_query) >= 12

    def _request_queries(
        self,
        *,
        normalized_query: str,
        retrieval_intent: str,
        entities: list[str],
        filters: dict[str, Any],
        boost_terms: list[str],
    ) -> str:
        prompt = (
            "你是校园知识库检索查询扩展器。"
            "请基于给定问题生成最多"
            f"{self.settings.llm_multi_query_max_queries}"
            "条中文检索查询。"
            "必须保留原始实体，不得编造新校区、新系统或新政策名称。"
            "输出 JSON 对象，格式为 {\"queries\": [\"...\", \"...\"]}。"
        )
        user_payload = {
            "query": normalized_query,
            "retrieval_intent": retrieval_intent,
            "entities": entities,
            "filters": filters,
            "boost_terms": boost_terms,
        }

        response = httpx.post(
            f"{self.settings.openai_base_url.rstrip('/')}/chat/completions",
            headers={
                "Authorization": f"Bearer {self.settings.openai_api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": self.settings.openai_model,
                "temperature": 0.2,
                "messages": [
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
                ],
            },
            timeout=self.settings.llm_multi_query_timeout_seconds,
        )
        response.raise_for_status()
        payload = response.json()
        return (
            payload.get("choices", [{}])[0]
            .get("message", {})
            .get("content", "")
        )

    def _parse_queries(self, response_text: str) -> list[str]:
        if not response_text:
            return []

        parsed_queries: list[str] = []
        try:
            payload = json.loads(response_text)
        except json.JSONDecodeError:
            start = response_text.find("{")
            end = response_text.rfind("}")
            if start == -1 or end == -1 or start >= end:
                return []
            try:
                payload = json.loads(response_text[start : end + 1])
            except json.JSONDecodeError:
                return []

        queries = payload.get("queries", [])
        if not isinstance(queries, list):
            return []
        for query in queries[: self.settings.llm_multi_query_max_queries]:
            if isinstance(query, str):
                cleaned = query.strip()
                if cleaned and cleaned not in parsed_queries:
                    parsed_queries.append(cleaned)
        return parsed_queries
