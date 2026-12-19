from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.retrieval.metadata import normalize_document

try:
    from rank_bm25 import BM25Okapi
except ImportError:  # pragma: no cover - optional dependency fallback
    BM25Okapi = None


def tokenize(text: str) -> list[str]:
    lowered = text.lower()
    latin_tokens = re.findall(r"[a-z0-9_]+", lowered)
    cjk_tokens = re.findall(r"[\u4e00-\u9fff]", lowered)
    return latin_tokens + cjk_tokens


class HybridBm25Index:
    def __init__(self, chunks_path: str | None = None) -> None:
        settings = get_settings()
        self.chunks_path = Path(chunks_path or settings.retrieval_chunks_path)
        self.documents = self._load_documents()
        self.tokens = [tokenize(doc["text"]) for doc in self.documents]
        self._bm25 = BM25Okapi(self.tokens) if BM25Okapi is not None and any(self.tokens) else None

    def _load_documents(self) -> list[dict[str, Any]]:
        if not self.chunks_path.exists():
            return []
        rows: list[dict[str, Any]] = []
        for line in self.chunks_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append(normalize_document(json.loads(line)))
        return rows

    def search(self, query: str, limit: int, filters: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        if not self.documents:
            return []
        query_tokens = tokenize(query)
        if not query_tokens:
            return []
        filters = filters or {}

        filtered_docs = self._filter_documents(filters)
        if not filtered_docs:
            return []
        if filtered_docs is self.documents:
            filtered_tokens = self.tokens
            index = self._bm25
        else:
            filtered_tokens = [tokenize(doc["text"]) for doc in filtered_docs]
            index = BM25Okapi(filtered_tokens) if BM25Okapi and any(filtered_tokens) else None

        if index is not None:
            scores = index.get_scores(query_tokens)
        else:
            scores = [self._fallback_score(query_tokens, doc_tokens) for doc_tokens in filtered_tokens]

        ranked = sorted(
            zip(filtered_docs, scores, strict=False),
            key=lambda item: item[1],
            reverse=True,
        )[:limit]
        max_score = max((score for _, score in ranked), default=1.0) or 1.0

        results = []
        for doc, score in ranked:
            results.append(
                {
                    "doc_id": doc["id"],
                    "title": doc["title"],
                    "snippet": doc["text"][:300],
                    "source": doc["source"],
                    "score": float(score / max_score),
                    "authority": int(doc.get("authority", 1)),
                    "freshness_days": int(doc.get("freshness_days", 9999)),
                    "metadata": doc,
                }
            )
        return results

    def _filter_documents(self, filters: dict[str, Any]) -> list[dict[str, Any]]:
        if not filters:
            return self.documents

        filtered: list[dict[str, Any]] = []
        campus_alias = {"北洋园": "peiyang", "卫津路": "weijin", "六里台": "liulitai"}.get(
            str(filters.get("campus", "")),
            str(filters.get("campus", "")),
        )

        for doc in self.documents:
            metadata = doc.get("metadata", {})
            campuses = metadata.get("campuses", [])
            if filters.get("campus") and campus_alias not in campuses and filters["campus"] not in campuses:
                continue
            if filters.get("topic") and metadata.get("topic") != filters["topic"]:
                continue
            if filters.get("category") and metadata.get("category") != filters["category"]:
                continue
            if filters.get("doc_type") and doc.get("doc_type") != filters["doc_type"]:
                continue
            filtered.append(doc)
        return filtered

    @staticmethod
    def _fallback_score(query_tokens: list[str], doc_tokens: list[str]) -> float:
        if not doc_tokens:
            return 0.0
        query_set = set(query_tokens)
        overlap = sum(1 for token in doc_tokens if token in query_set)
        length_penalty = 1.0 + math.log(len(doc_tokens) + 1)
        return overlap / length_penalty
