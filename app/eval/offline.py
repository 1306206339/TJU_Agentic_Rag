from __future__ import annotations

import json
from pathlib import Path

from app.retrieval.evidence import EvidenceRanker
from app.retrieval.query_rewriter import QueryRewriter
from app.retrieval.retriever import Retriever


def run_offline_eval(dataset_path: str) -> dict:
    retriever = Retriever()
    rewriter = QueryRewriter()
    ranker = EvidenceRanker()

    total = 0
    hit_at_3 = 0

    for line in Path(dataset_path).read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        analysis = rewriter.analyze(row["query"])
        candidates = retriever.retrieve(
            analysis.expanded_queries,
            department=row.get("department"),
            filters=analysis.filters,
            boost_terms=analysis.boost_terms,
            retrieval_intent=analysis.retrieval_intent,
        )
        ranked = ranker.rank(
            candidates,
            query=row["query"],
            retrieval_intent=analysis.retrieval_intent,
        )[:3]
        total += 1
        if row["gold_doc_id"] in {item["doc_id"] for item in ranked}:
            hit_at_3 += 1

    return {"examples": total, "hit_at_3": hit_at_3, "hit_rate": hit_at_3 / max(total, 1)}
