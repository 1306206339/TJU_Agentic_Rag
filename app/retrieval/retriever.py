from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from functools import cached_property, lru_cache
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.retrieval.bm25_index import HybridBm25Index
from app.retrieval.chroma_store import ChromaStore
from app.security.documents import can_read_document


logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _load_sparse_index(path: str, modified_ns: int) -> HybridBm25Index:
    return HybridBm25Index(path)


@dataclass(frozen=True, slots=True)
class RetrievalTemplate:
    dense_weight: float
    sparse_weight: float
    max_queries: int
    limit_multiplier: float
    boost_multiplier: float


class Retriever:
    TEMPLATES = {
        "location": RetrievalTemplate(0.45, 0.55, 4, 1.0, 1.2),
        "time": RetrievalTemplate(0.40, 0.60, 5, 1.25, 1.1),
        "process": RetrievalTemplate(0.50, 0.50, 5, 1.25, 1.15),
        "policy": RetrievalTemplate(0.35, 0.65, 5, 1.25, 1.2),
        "compare": RetrievalTemplate(0.55, 0.45, 6, 1.5, 1.0),
        "default": RetrievalTemplate(0.60, 0.40, 4, 1.0, 1.0),
    }

    def __init__(self) -> None:
        self.settings = get_settings()

    @cached_property
    def store(self) -> ChromaStore:
        return ChromaStore()

    @cached_property
    def bm25(self) -> HybridBm25Index:
        path = Path(self.settings.retrieval_chunks_path)
        return _load_sparse_index(str(path.resolve()), path.stat().st_mtime_ns if path.exists() else 0)

    def retrieve(
        self,
        queries: list[str],
        department: str | None = None,
        filters: dict[str, Any] | None = None,
        boost_terms: list[str] | None = None,
        retrieval_intent: str | None = None,
        role: str | None = None,
    ) -> list[dict[str, Any]]:
        merged: dict[str, dict[str, Any]] = {}
        filters = filters or {}
        boost_terms = boost_terms or []
        template = self._resolve_template(retrieval_intent)
        selected_queries = queries[: template.max_queries] if queries else []
        if retrieval_intent == "compare":
            selected_queries = self._expand_compare_queries(selected_queries)
        limit = max(1, int(self.settings.hybrid_candidate_limit * template.limit_multiplier))

        # The owning department is a search filter only for unscoped offline calls.
        owner = department if role is None else None
        for query in selected_queries:
            try:
                dense_rows = self.store.search(query=query, limit=limit, department=owner, filters=filters)
            except Exception:
                logger.warning("Dense retrieval unavailable", exc_info=True)
                dense_rows = []
            try:
                sparse_rows = self.bm25.search(query=query, limit=limit, filters=filters)
            except Exception:
                logger.warning("Sparse retrieval unavailable", exc_info=True)
                sparse_rows = []
            if role is not None:
                dense_rows = [row for row in dense_rows if can_read_document(row["metadata"], role, department)]
                sparse_rows = [row for row in sparse_rows if can_read_document(row["metadata"], role, department)]
            for row in self._merge_hybrid_results(query, dense_rows, sparse_rows, template=template):
                existing = merged.get(row["doc_id"])
                if existing is None:
                    merged[row["doc_id"]] = row
                    continue
                existing["score"] = round(float(existing["score"]) + float(row["score"]), 4)
                existing["metadata"] = self._merge_metadata(existing.get("metadata", {}), row.get("metadata", {}))
                if float(row["score"]) > float(existing.get("best_rrf_score", 0.0)):
                    existing["title"] = row["title"]
                    existing["snippet"] = row["snippet"]
                    existing["source"] = row["source"]
                    existing["authority"] = row["authority"]
                    existing["freshness_days"] = row["freshness_days"]
                    existing["best_rrf_score"] = float(row["score"])

        filtered = self._filter_with_fallback(
            list(merged.values()),
            department=owner,
            filters=filters,
            retrieval_intent=retrieval_intent,
        )
        boosted = [
            self._apply_boosts(
                item,
                boost_terms=boost_terms,
                retrieval_intent=retrieval_intent,
                template=template,
                query_text=selected_queries[0] if selected_queries else "",
            )
            for item in filtered
        ]
        if retrieval_intent in {"process", "contact", "policy"}:
            boosted = self._merge_article_chunks(boosted, query_text=selected_queries[0] if selected_queries else "")
        return sorted(boosted, key=lambda item: item["score"], reverse=True)[: self.settings.default_top_k]

    def _expand_compare_queries(self, queries: list[str]) -> list[str]:
        expanded = list(queries)
        for query in queries[:2]:
            subject = re.sub(r"^(?:请|帮我)?(?:比较|对比)(?:一下)?", "", query.strip())
            subject = re.split(r"(?:有何|有什么|有哪些|的)?(?:区别|差异|不同|异同|对比)|[？?，,]", subject)[0]
            entities = re.split(r"和|与|跟|及|、|\bvs\.?\b", subject, flags=re.I)
            if len(entities) >= 2:
                for entity in entities[:3]:
                    entity = entity.strip()
                    if entity:
                        expanded.extend([entity, f"{entity} 规定"])
        deduped: list[str] = []
        for query in expanded:
            if query and query not in deduped:
                deduped.append(query)
        return deduped[: self.TEMPLATES["compare"].max_queries + 4]

    def _merge_hybrid_results(
        self,
        query: str,
        dense_rows: list[dict[str, Any]],
        sparse_rows: list[dict[str, Any]],
        *,
        template: RetrievalTemplate,
    ) -> list[dict[str, Any]]:
        merged: dict[str, dict[str, Any]] = {}
        rrf_k = max(1, int(self.settings.hybrid_rrf_k))

        self._apply_rrf_list(
            merged,
            rows=dense_rows,
            modality="dense_ann",
            query=query,
            weight=template.dense_weight,
            rrf_k=rrf_k,
        )
        self._apply_rrf_list(
            merged,
            rows=sparse_rows,
            modality="bm25",
            query=query,
            weight=template.sparse_weight,
            rrf_k=rrf_k,
        )
        return list(merged.values())

    def _apply_rrf_list(
        self,
        merged: dict[str, dict[str, Any]],
        *,
        rows: list[dict[str, Any]],
        modality: str,
        query: str,
        weight: float,
        rrf_k: int,
    ) -> None:
        for rank, row in enumerate(rows, start=1):
            doc_id = row["doc_id"]
            rrf_score = weight / (rrf_k + rank)
            metadata = {
                **row.get("metadata", {}),
                "retrieval_mode": modality,
                "retrieval_fusion": "rrf",
                "retrieval_query": query,
                "raw_retrieval_score": row.get("score", 0.0),
                "rrf_rank": rank,
                "rrf_modality_weight": weight,
            }
            existing = merged.get(doc_id)
            if existing is None:
                merged[doc_id] = {
                    **row,
                    "score": round(rrf_score, 6),
                    "best_rrf_score": rrf_score,
                    "metadata": metadata,
                }
                continue

            existing["score"] = round(float(existing["score"]) + rrf_score, 6)
            existing["metadata"] = self._merge_metadata(existing.get("metadata", {}), metadata)
            if rrf_score > float(existing.get("best_rrf_score", 0.0)):
                existing["title"] = row["title"]
                existing["snippet"] = row["snippet"]
                existing["source"] = row["source"]
                existing["authority"] = row["authority"]
                existing["freshness_days"] = row["freshness_days"]
                existing["best_rrf_score"] = rrf_score

    def _merge_metadata(self, base: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
        merged = {**base, **incoming}
        sources = set(base.get("rrf_sources", []))
        base_mode = base.get("retrieval_mode")
        if base_mode:
            sources.add(base_mode)
        incoming_mode = incoming.get("retrieval_mode")
        if incoming_mode:
            sources.add(incoming_mode)
        if sources:
            merged["rrf_sources"] = sorted(sources)
        return merged

    def _matches_filters(
        self,
        item: dict[str, Any],
        *,
        department: str | None,
        filters: dict[str, Any],
    ) -> bool:
        metadata = item.get("metadata", {})
        nested_metadata = metadata.get("metadata", {}) if isinstance(metadata, dict) else {}

        if department and item.get("metadata", {}).get("department") not in {department, ""}:
            return False

        campus = filters.get("campus")
        if campus:
            campuses = nested_metadata.get("campuses", [])
            if isinstance(campuses, list):
                campus_alias = {"北洋园": "peiyang", "卫津路": "weijin", "六里台": "liulitai"}.get(campus, campus)
                if campus_alias not in campuses and campus not in campuses:
                    return False

        for key in ("topic", "category", "doc_type"):
            expected = filters.get(key)
            if expected is None:
                continue
            actual = nested_metadata.get(key) if key in {"topic", "category"} else metadata.get(key)
            if actual != expected:
                return False

        return True

    def _filter_with_fallback(
        self,
        items: list[dict[str, Any]],
        *,
        department: str | None,
        filters: dict[str, Any],
        retrieval_intent: str | None,
    ) -> list[dict[str, Any]]:
        candidates = [item for item in items if self._matches_filters(item, department=department, filters=filters)]
        if candidates or not filters:
            return candidates

        for relaxed_filters in self._relaxed_filters(filters, retrieval_intent=retrieval_intent):
            candidates = [
                item
                for item in items
                if self._matches_filters(item, department=department, filters=relaxed_filters)
            ]
            if candidates:
                return candidates
        return []

    def _relaxed_filters(
        self,
        filters: dict[str, Any],
        *,
        retrieval_intent: str | None,
    ) -> list[dict[str, Any]]:
        if not filters:
            return []
        relaxed: list[dict[str, Any]] = []
        campus_only = {key: filters[key] for key in ("campus",) if key in filters}
        topic_only = {key: filters[key] for key in ("topic", "category") if key in filters}

        if retrieval_intent == "compare":
            if campus_only:
                relaxed.append(campus_only)
            relaxed.append({})
            return relaxed

        if "campus" in filters and ("topic" in filters or "category" in filters):
            relaxed.append(campus_only)
        if topic_only:
            relaxed.append(topic_only)
        relaxed.append({})
        deduped: list[dict[str, Any]] = []
        seen: set[tuple[tuple[str, Any], ...]] = set()
        for item in relaxed:
            key = tuple(sorted(item.items()))
            if key in seen:
                continue
            seen.add(key)
            deduped.append(item)
        return deduped

    def _apply_boosts(
        self,
        item: dict[str, Any],
        *,
        boost_terms: list[str],
        retrieval_intent: str | None,
        template: RetrievalTemplate,
        query_text: str = "",
    ) -> dict[str, Any]:
        if not boost_terms:
            return self._apply_intent_template(
                item,
                retrieval_intent=retrieval_intent,
                template=template,
                query_text=query_text,
                boost_terms=boost_terms,
            )

        haystack = " ".join(
            [
                str(item.get("title", "")),
                str(item.get("snippet", "")),
                str(item.get("source", "")),
                str(item.get("metadata", {})),
            ]
        ).lower()
        matched = sum(1 for term in boost_terms if term.lower() in haystack)
        boosted = dict(item)
        if matched > 0:
            boosted["score"] = round(
                float(item.get("score", 0.0)) + (0.03 * matched * template.boost_multiplier),
                4,
            )
        else:
            boosted["score"] = round(float(item.get("score", 0.0)), 4)
        return self._apply_intent_template(
            boosted,
            retrieval_intent=retrieval_intent,
            template=template,
            query_text=query_text,
            boost_terms=boost_terms,
        )

    def _apply_intent_template(
        self,
        item: dict[str, Any],
        *,
        retrieval_intent: str | None,
        template: RetrievalTemplate,
        query_text: str = "",
        boost_terms: list[str] | None = None,
    ) -> dict[str, Any]:
        boosted = dict(item)
        score = float(boosted.get("score", 0.0))
        metadata = boosted.get("metadata", {})
        nested_metadata = metadata.get("metadata", {}) if isinstance(metadata, dict) else {}
        title = str(boosted.get("title", ""))
        snippet = str(boosted.get("snippet", ""))
        section_title = str(metadata.get("section_title") or nested_metadata.get("section_title") or "")
        entity_names = nested_metadata.get("entity_names") or []
        content = f"{title} {section_title} {snippet}"

        if retrieval_intent == "location":
            if metadata.get("category") == "classrooms" or nested_metadata.get("category") == "classrooms":
                score += 0.04
            if metadata.get("primary_campus"):
                score += 0.02
            if any(entity and entity in title for entity in entity_names):
                score += 0.03
        elif retrieval_intent == "time":
            if metadata.get("is_official") is True:
                score += 0.03
            freshness_days = int(boosted.get("freshness_days", 9999))
            score += max(0.0, 0.05 - min(freshness_days, 365) / 7300.0)
        elif retrieval_intent == "process":
            if any(term in content for term in ("流程", "步骤", "申请", "办理", "入口", "系统", "服务", "指南", "小程序")):
                score += 0.05
        elif retrieval_intent == "contact":
            if any(term in content for term in ("电话", "联系方式", "联系", "咨询", "热线")):
                score += 0.06
        elif retrieval_intent == "policy":
            if any(term in content for term in ("办法", "管理办法", "规定", "规则", "守则")):
                score += 0.06
        elif retrieval_intent == "compare":
            if metadata.get("doc_type") in {"wiki_article", "policy", "notice"}:
                score += 0.02

        if any(entity and entity in title for entity in entity_names):
            score += 0.03
        long_entities = [entity for entity in entity_names if isinstance(entity, str) and len(entity) >= 4]
        if any(entity in query_text and entity in title for entity in long_entities):
            score += 0.06
        if any(entity in query_text and entity in snippet for entity in long_entities):
            score += 0.03
        boost_terms = boost_terms or []
        if section_title and any(term for term in boost_terms if len(term) >= 2 and term in section_title):
            score += 0.03
        if retrieval_intent in {"location", "process", "contact"} and any(term in title for term in ("入口", "系统", "服务", "电话", "联系方式")):
            score += 0.02
        score = self._apply_query_specific_adjustments(score, query_text=query_text, title=title, snippet=snippet)

        boosted["score"] = round(score, 4)
        return boosted

    def _apply_query_specific_adjustments(
        self,
        score: float,
        *,
        query_text: str,
        title: str,
        snippet: str,
    ) -> float:
        haystack = f"{title} {snippet}"
        query_years = re.findall(r"20\d{2}", query_text)
        doc_years = re.findall(r"20\d{2}", haystack)
        if query_years:
            if any(year in haystack for year in query_years):
                score += 0.04
            elif doc_years:
                score -= 0.03

        exclusions = {
            "党组织关系": ["团组织关系"],
            "团组织关系": ["党组织关系"],
            "体检复查": ["报到流程"],
            "档案": ["报到材料"],
        }
        for positive, negatives in exclusions.items():
            if positive in query_text:
                if positive in haystack:
                    score += 0.03
                if any(term in haystack for term in negatives):
                    score -= 0.04
        focus_terms = re.findall(r"[\u4e00-\u9fffA-Za-z0-9]{2,12}(?:图书馆|餐厅|健身房|课表|选修课目录|校医院)", query_text)
        for term in focus_terms:
            if term in title:
                score += 0.05
            elif term in snippet:
                score += 0.02
        return score

    def _merge_article_chunks(self, items: list[dict[str, Any]], *, query_text: str) -> list[dict[str, Any]]:
        grouped: dict[str, list[dict[str, Any]]] = {}
        for item in items:
            metadata = item.get("metadata", {})
            nested_metadata = metadata.get("metadata", {}) if isinstance(metadata, dict) else {}
            article_id = str(metadata.get("article_id") or nested_metadata.get("article_id") or self._doc_prefix(item.get("doc_id")))
            grouped.setdefault(article_id, []).append(item)

        merged_items: list[dict[str, Any]] = []
        for article_id, rows in grouped.items():
            representative = max(rows, key=lambda row: self._representative_score(row, query_text=query_text))
            total_score = max(float(row.get("score", 0.0)) for row in rows)
            if len(rows) > 1:
                total_score += 0.2 * sum(float(row.get("score", 0.0)) for row in rows if row is not representative)
            item = dict(representative)
            item["score"] = round(total_score, 4)
            metadata = dict(item.get("metadata", {}))
            metadata["article_id"] = article_id
            metadata["article_chunk_count"] = len(rows)
            metadata["article_chunk_ids"] = [row.get("doc_id") for row in rows]
            item["metadata"] = metadata
            merged_items.append(item)
        return merged_items

    def _representative_score(self, item: dict[str, Any], *, query_text: str) -> float:
        metadata = item.get("metadata", {})
        nested_metadata = metadata.get("metadata", {}) if isinstance(metadata, dict) else {}
        title = str(item.get("title", ""))
        snippet = str(item.get("snippet", ""))
        section_title = str(metadata.get("section_title") or nested_metadata.get("section_title") or "")
        score = float(item.get("score", 0.0))
        text = f"{title} {section_title} {snippet}"
        if any(term in text for term in ("步骤", "流程", "入口", "系统", "指南", "小程序")):
            score += 0.05
        if any(term in text for term in ("电话", "联系方式", "联系", "咨询", "热线")):
            score += 0.04
        if any(term in text for term in ("办法", "管理办法", "规定", "规则", "守则")):
            score += 0.04
        if section_title and any(term in section_title for term in ("流程", "方式", "办理", "入口", "预约", "联系", "时间", "地点")):
            score += 0.04
        query_years = re.findall(r"20\d{2}", query_text)
        if any(year in text for year in query_years):
            score += 0.03
        return score

    @staticmethod
    def _doc_prefix(doc_id: str | None) -> str:
        if not doc_id:
            return ""
        return str(doc_id).rsplit("_", 1)[0]

    def _resolve_template(self, retrieval_intent: str | None) -> RetrievalTemplate:
        if retrieval_intent and retrieval_intent in self.TEMPLATES:
            return self.TEMPLATES[retrieval_intent]
        return self.TEMPLATES["default"]
