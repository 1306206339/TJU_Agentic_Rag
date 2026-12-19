from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.agent.answering import build_answer
from app.planner.llm_planner import OpenAIPlanner, RulePlanner
from app.retrieval.evidence import EvidenceRanker
from app.retrieval.query_rewriter import QueryRewriter
from app.retrieval.retriever import Retriever
from app.tools.registry import ToolRegistry

ROOT = Path(__file__).resolve().parents[2]


@dataclass(slots=True)
class EvalExample:
    query: str
    payload: dict[str, Any]


def _resolve_path(path: str | Path) -> Path:
    candidate = Path(path)
    if candidate.exists():
        return candidate
    repo_relative = ROOT / candidate
    if repo_relative.exists():
        return repo_relative
    return candidate


def _load_jsonl(path: str | Path) -> list[EvalExample]:
    rows: list[EvalExample] = []
    for line in _resolve_path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        payload = json.loads(line)
        rows.append(EvalExample(query=payload["query"], payload=payload))
    return rows


def evaluate_retrieval(dataset_path: str | Path) -> dict[str, Any]:
    retriever = Retriever()
    rewriter = QueryRewriter()
    total = 0
    hit_at_3 = 0
    hit_at_5 = 0
    recall_at_3 = 0.0
    recall_at_5 = 0.0
    mrr = 0.0
    article_hit_at_3 = 0
    article_hit_at_5 = 0
    article_recall_at_3 = 0.0
    article_recall_at_5 = 0.0
    article_mrr = 0.0
    for example in _load_jsonl(dataset_path):
        analysis = rewriter.analyze(example.query)
        candidates = retriever.retrieve(
            analysis.expanded_queries,
            department=example.payload.get("department"),
            filters=analysis.filters,
            boost_terms=analysis.boost_terms,
            retrieval_intent=analysis.retrieval_intent,
        )
        total += 1
        gold_ids = example.payload.get("gold_doc_ids", [])
        gold_article_prefixes = example.payload.get("gold_article_prefixes", [])
        primary_gold = example.payload.get("primary_gold_doc_id") or (gold_ids[0] if gold_ids else None)
        ids = [item.get("doc_id") for item in candidates]
        article_ids = [_doc_prefix(item.get("doc_id")) for item in candidates]
        if any(gold in ids[:3] for gold in gold_ids):
            hit_at_3 += 1
        if any(gold in ids[:5] for gold in gold_ids):
            hit_at_5 += 1
        if gold_ids:
            recall_at_3 += len(set(ids[:3]).intersection(gold_ids)) / len(gold_ids)
            recall_at_5 += len(set(ids[:5]).intersection(gold_ids)) / len(gold_ids)
        if primary_gold and primary_gold in ids:
            rank = ids.index(primary_gold) + 1
            mrr += 1.0 / rank
        if any(prefix in article_ids[:3] for prefix in gold_article_prefixes):
            article_hit_at_3 += 1
        if any(prefix in article_ids[:5] for prefix in gold_article_prefixes):
            article_hit_at_5 += 1
        if gold_article_prefixes:
            article_recall_at_3 += len(set(article_ids[:3]).intersection(gold_article_prefixes)) / len(gold_article_prefixes)
            article_recall_at_5 += len(set(article_ids[:5]).intersection(gold_article_prefixes)) / len(gold_article_prefixes)
            primary_prefix = _doc_prefix(primary_gold)
            if primary_prefix and primary_prefix in article_ids:
                article_rank = article_ids.index(primary_prefix) + 1
                article_mrr += 1.0 / article_rank
    return {
        "examples": total,
        "hit_at_3": hit_at_3 / max(total, 1),
        "hit_at_5": hit_at_5 / max(total, 1),
        "recall_at_3": recall_at_3 / max(total, 1),
        "recall_at_5": recall_at_5 / max(total, 1),
        "mrr": mrr / max(total, 1),
        "article_hit_at_3": article_hit_at_3 / max(total, 1),
        "article_hit_at_5": article_hit_at_5 / max(total, 1),
        "article_recall_at_3": article_recall_at_3 / max(total, 1),
        "article_recall_at_5": article_recall_at_5 / max(total, 1),
        "article_mrr": article_mrr / max(total, 1),
    }


def evaluate_rerank(dataset_path: str | Path) -> dict[str, Any]:
    ranker = EvidenceRanker(reranker=None)
    total = 0
    hit_at_1 = 0
    hit_at_3 = 0
    mrr = 0.0
    ndcg_at_5 = 0.0
    ndcg_at_10 = 0.0
    for example in _load_jsonl(dataset_path):
        candidates = [
            {
                "doc_id": item["doc_id"],
                "title": item.get("title", item["doc_id"]),
                "snippet": item.get("snippet", item["doc_id"]),
                "source": item.get("source", "eval"),
                "score": float(item.get("score", max(0.05, 1.0 - (index * 0.1)))),
                "authority": int(item.get("authority", 3)),
                "freshness_days": int(item.get("freshness_days", 30)),
                "metadata": item.get("metadata", {}),
            }
            for index, item in enumerate(example.payload.get("candidates", []))
        ]
        ranked = ranker.rank(
            candidates,
            query=example.query,
            retrieval_intent=example.payload.get("query_type"),
        )
        total += 1
        labels = {item["doc_id"]: int(item["label"]) for item in example.payload.get("candidates", [])}
        ids = [item.get("doc_id") for item in ranked if item.get("doc_id")]
        if ids and labels.get(ids[0], 0) >= 2:
            hit_at_1 += 1
        if any(labels.get(doc_id, 0) >= 2 for doc_id in ids[:3]):
            hit_at_3 += 1
        relevant_ranks = [index + 1 for index, doc_id in enumerate(ids) if labels.get(doc_id, 0) >= 2]
        if relevant_ranks:
            mrr += 1.0 / relevant_ranks[0]
        ordered_labels = [labels.get(doc_id, 0) for doc_id in ids]
        ideal_labels = sorted(labels.values(), reverse=True)
        ndcg_at_5 += _ndcg(ordered_labels[:5], ideal_labels[:5])
        ndcg_at_10 += _ndcg(ordered_labels[:10], ideal_labels[:10])
    return {
        "examples": total,
        "hit_at_1": hit_at_1 / max(total, 1),
        "hit_at_3": hit_at_3 / max(total, 1),
        "mrr": mrr / max(total, 1),
        "ndcg_at_5": ndcg_at_5 / max(total, 1),
        "ndcg_at_10": ndcg_at_10 / max(total, 1),
    }


def evaluate_planner(dataset_path: str | Path) -> dict[str, Any]:
    planner = OpenAIPlanner()
    fallback = RulePlanner()
    registry = ToolRegistry()
    total = 0
    correct = 0
    by_action: dict[str, dict[str, int]] = {}
    for example in _load_jsonl(dataset_path):
        kwargs = {
            "query": example.query,
            "task_type": example.payload.get("task_type", "faq"),
            "risk_level": example.payload.get("risk_level", "low"),
            "needs_clarification": example.payload.get("needs_clarification", False),
            "clarification_question": example.payload.get("clarification_question"),
            "query_analysis": example.payload.get("query_analysis", {}),
            "evidence": example.payload.get("evidence", []),
            "role": example.payload.get("role", "employee"),
            "department": example.payload.get("department"),
            "allow_retrieve_more": example.payload.get("allow_retrieve_more", True),
            "available_tools": registry.specs(),
        }
        try:
            decision = planner.plan(**kwargs)
        except Exception:
            decision = fallback.plan(**kwargs)
        total += 1
        expected = example.payload.get("expected_decision")
        by_action.setdefault(expected, {"total": 0, "correct": 0})
        by_action[expected]["total"] += 1
        if decision.decision == expected:
            correct += 1
            by_action[expected]["correct"] += 1
    return {
        "examples": total,
        "accuracy": correct / max(total, 1),
        "by_action": {
            action: values["correct"] / max(values["total"], 1)
            for action, values in sorted(by_action.items())
        },
    }


def evaluate_answer(dataset_path: str | Path) -> dict[str, Any]:
    total = 0
    citation_ok = 0
    fact_ok = 0
    completeness_ok = 0
    no_overcite_ok = 0
    faithfulness_ok = 0
    for example in _load_jsonl(dataset_path):
        answer = build_answer(example.payload)
        total += 1
        allowed_ids = set(example.payload.get("allowed_citations", []))
        citation_ids = _extract_citation_ids(answer)
        required_facts = example.payload.get("required_facts", [])
        fact_covered = all(fact in answer for fact in required_facts)
        no_overcite = citation_ids.issubset(allowed_ids)
        if allowed_ids and allowed_ids.issubset(citation_ids):
            citation_ok += 1
        elif not allowed_ids and not citation_ids:
            citation_ok += 1
        if fact_covered:
            fact_ok += 1
        if no_overcite:
            no_overcite_ok += 1
        if example.payload.get("expected_complete", False):
            if fact_covered:
                completeness_ok += 1
        elif answer.strip():
            completeness_ok += 1

        observed_faithful = 1 if (fact_covered and no_overcite) else 0
        if observed_faithful == int(example.payload.get("faithfulness_label", 1)):
            faithfulness_ok += 1
    return {
        "examples": total,
        "citation_coverage": citation_ok / max(total, 1),
        "fact_coverage": fact_ok / max(total, 1),
        "no_overcite_rate": no_overcite_ok / max(total, 1),
        "completeness_rate": completeness_ok / max(total, 1),
        "faithfulness_rate": faithfulness_ok / max(total, 1),
    }


def run_formal_eval(
    data_dir: str | Path = "data/eval",
    *,
    include_ragas: bool = False,
    ragas_limit: int | None = None,
    ragas_metrics: list[str] | None = None,
    ragas_use_answer_llm: bool = True,
) -> dict[str, Any]:
    data_dir = Path(data_dir)
    metrics = {
        "retrieval": evaluate_retrieval(data_dir / "retrieval_eval.jsonl"),
        "rerank": evaluate_rerank(data_dir / "rerank_eval.jsonl"),
        "planner": evaluate_planner(data_dir / "planner_eval.jsonl"),
        "answer": evaluate_answer(data_dir / "answer_eval.jsonl"),
    }
    if include_ragas:
        try:
            from app.eval.ragas_eval import evaluate_ragas_answer

            metrics["ragas"] = evaluate_ragas_answer(
                data_dir / "answer_eval.jsonl",
                limit=ragas_limit,
                metric_names=ragas_metrics,
                use_answer_llm=ragas_use_answer_llm,
            )
        except Exception as exc:
            metrics["ragas"] = {
                "status": "error",
                "message": str(exc),
                "examples": ragas_limit or 0,
            }
    return metrics


def _dcg(labels: list[int]) -> float:
    return sum(((2**label) - 1) / math.log2(index + 2) for index, label in enumerate(labels))


def _ndcg(labels: list[int], ideal_labels: list[int]) -> float:
    ideal = _dcg(ideal_labels)
    if ideal == 0:
        return 0.0
    return _dcg(labels) / ideal


def _extract_citation_ids(answer: str) -> set[str]:
    if "参考证据：" not in answer:
        return set()
    _, citation_block = answer.split("参考证据：", 1)
    return set(re.findall(r"^- ([^:]+):", citation_block, flags=re.MULTILINE))


def _doc_prefix(doc_id: str | None) -> str | None:
    if not doc_id:
        return None
    return doc_id.rsplit("_", 1)[0]
