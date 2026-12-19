from __future__ import annotations

import logging
import math
from functools import lru_cache
from typing import Protocol

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class CandidateReranker(Protocol):
    def score(self, query: str, candidates: list[dict]) -> list[float]:
        ...


class BGEReranker:
    def __init__(
        self,
        *,
        model_name: str | None = None,
        max_length: int | None = None,
        device: str | None = None,
    ) -> None:
        settings = get_settings()
        self.model_name = model_name or settings.reranker_model_name
        self.max_length = max_length or settings.reranker_max_length
        self.device = device if device is not None else settings.reranker_device
        self._model = self._load_model()

    def _load_model(self):
        try:
            from sentence_transformers import CrossEncoder
        except ImportError:
            logger.warning("sentence-transformers is not installed; reranker disabled")
            return None

        kwargs = {"max_length": self.max_length}
        if self.device:
            kwargs["device"] = self.device

        try:
            return CrossEncoder(self.model_name, **kwargs)
        except Exception as exc:  # pragma: no cover - model loading depends on runtime environment
            logger.warning("failed to load reranker model %s: %s", self.model_name, exc)
            return None

    def available(self) -> bool:
        return self._model is not None

    def score(self, query: str, candidates: list[dict]) -> list[float]:
        if not self._model or not candidates:
            return [0.0] * len(candidates)

        pairs = [(query, self._format_candidate(item)) for item in candidates]
        raw_scores = self._model.predict(pairs)
        return [self._normalize_score(score) for score in raw_scores]

    def _format_candidate(self, item: dict) -> str:
        metadata = item.get("metadata", {})
        nested = metadata.get("metadata", {})
        tags = metadata.get("tags") or nested.get("tags") or []
        entity_names = nested.get("entity_names") or []
        campuses = nested.get("campuses") or []
        lines = [
            f"Title: {item.get('title', '')}",
            f"Source: {item.get('source', '')}",
            f"Snippet: {item.get('snippet', '')}",
            f"Topic: {nested.get('topic', metadata.get('topic', ''))}",
            f"Category: {nested.get('category', metadata.get('category', ''))}",
            f"Campus: {metadata.get('primary_campus', '') or ', '.join(campuses)}",
            f"Tags: {', '.join(tags)}",
            f"Entities: {', '.join(entity_names)}",
            f"Content: {item.get('text', '')}",
        ]
        return "\n".join(line for line in lines if not line.endswith(": "))

    @staticmethod
    def _normalize_score(score: float) -> float:
        return 1.0 / (1.0 + math.exp(-float(score)))


@lru_cache(maxsize=1)
def get_default_reranker() -> CandidateReranker | None:
    settings = get_settings()
    if not settings.enable_model_reranker:
        return None
    reranker = BGEReranker()
    return reranker if reranker.available() else None


class EvidenceRanker:
    def __init__(self, reranker: CandidateReranker | None = None) -> None:
        self.reranker = reranker if reranker is not None else get_default_reranker()
        self.settings = get_settings()

    def rank(
        self,
        candidates: list[dict],
        *,
        query: str = "",
        retrieval_intent: str | None = None,
    ) -> list[dict]:
        rerank_scores = self._rerank_scores(candidates, query)
        ranked = []
        for index, item in enumerate(candidates):
            retrieval_score = float(item.get("score", 0.0))
            relevance = rerank_scores[index] if rerank_scores[index] > 0 else retrieval_score
            authority = min(int(item.get("authority", 1)), 5) / 5.0
            freshness_days = max(int(item.get("freshness_days", 9999)), 0)
            freshness = max(0.0, 1.0 - (freshness_days / 365.0))
            permission_fit = 1.0
            final_score = self._final_score(
                retrieval_score=retrieval_score,
                relevance=relevance,
                authority=authority,
                freshness=freshness,
                permission_fit=permission_fit,
                retrieval_intent=retrieval_intent,
                item=item,
            )
            new_item = dict(item)
            new_item["score"] = round(final_score, 4)
            if rerank_scores[index] > 0:
                new_item["rerank_score"] = round(rerank_scores[index], 4)
                new_item["rerank_model"] = self.settings.reranker_model_name
            ranked.append(new_item)
        return sorted(ranked, key=lambda item: item["score"], reverse=True)

    def _rerank_scores(self, candidates: list[dict], query: str) -> list[float]:
        if not self.reranker or not query:
            return [0.0] * len(candidates)

        top_n = min(self.settings.reranker_top_n, len(candidates))
        reranked = self.reranker.score(query, candidates[:top_n])
        if len(reranked) < top_n:
            reranked = [*reranked, *([0.0] * (top_n - len(reranked)))]
        return [*reranked, *([0.0] * (len(candidates) - top_n))]

    def _final_score(
        self,
        *,
        retrieval_score: float,
        relevance: float,
        authority: float,
        freshness: float,
        permission_fit: float,
        retrieval_intent: str | None,
        item: dict,
    ) -> float:
        if self.reranker and relevance > 0:
            model_weight = min(max(self.settings.reranker_model_weight, 0.0), 1.0)
            relevance = (model_weight * relevance) + ((1.0 - model_weight) * retrieval_score)

        final_score = (0.55 * relevance) + (0.20 * authority) + (0.15 * freshness) + (0.10 * permission_fit)

        if retrieval_intent == "time" and item.get("metadata", {}).get("is_official"):
            final_score += 0.03
        if retrieval_intent == "location" and "地点" in item.get("title", ""):
            final_score += 0.02
        if retrieval_intent == "process" and any(
            term in item.get("snippet", "") for term in ("流程", "步骤", "申请", "办理")
        ):
            final_score += 0.02
        if retrieval_intent == "compare" and item.get("doc_type") == "wiki_article":
            final_score += 0.01

        return final_score
