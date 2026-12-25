"""Read-only source selection for the memory shelf. No agent state is persisted."""

import re
from itertools import zip_longest

from app.retrieval.evidence import EvidenceRanker
from app.retrieval.llm_intent import NullIntentAnalyzer
from app.retrieval.query_rewriter import QueryRewriter
from app.retrieval.retriever import Retriever
from app.tools.campus_mcp_backend import TOOL_HANDLERS
from app.tools.mcp_models import format_mcp_tool_result
from app.tools.tool_selector import suggest_tool_call

PUBLIC_TOOLS = {
    "query_library_hours",
    "query_service_contact",
    "open_service_link",
    "recommend_service_entry",
    "query_free_classrooms",
}


def campus_evidence(query: str) -> list[dict]:
    # Never send the question to a remote intent model behind the AI opt-in.
    analysis = QueryRewriter(intent_analyzer=NullIntentAnalyzer()).analyze(query)
    selection = suggest_tool_call(query, analysis.as_dict())
    if selection and selection.tool_name in PUBLIC_TOOLS:
        data = TOOL_HANDLERS[selection.tool_name](**selection.arguments)
        if data.get("status") == "success":
            return [
                {
                    "doc_id": "C1",
                    "kind": "campus",
                    "title": data["title"],
                    "snippet": format_mcp_tool_result(data),
                    "source": "校园公开服务目录",
                    "url": data.get("source_url") or data.get("url"),
                    "score": 1.0,
                }
            ]

    # Market signups do not establish a campus affiliation.
    rows = Retriever().retrieve(
        analysis.rule_queries,
        role="public",
        department=None,
        filters=analysis.filters,
        boost_terms=analysis.boost_terms,
        retrieval_intent=analysis.retrieval_intent,
    )
    terms = re.findall(r"(?=([\u3400-\u9fff]{2}))", query.lower())
    terms.extend(re.findall(r"[a-z0-9]+", query.lower()))
    public = []
    for row in rows:
        metadata = row.get("metadata", {})
        if metadata.get("access_level") != "public":
            continue
        # Avoid displaying arbitrary top-k hits for a completely unrelated query.
        text = (row["title"] + row["snippet"]).lower()
        if not any(t and t in text for t in terms + analysis.entities):
            continue
        public.append(row)
    if not public:
        return []
    ranked = EvidenceRanker().rank(public, query=query, retrieval_intent=analysis.retrieval_intent)
    return [
        {
            "doc_id": f"C{n}",
            "kind": "campus",
            "title": row["title"],
            "source": row["source"],
            "snippet": row["snippet"],
            "url": row["metadata"].get("source_url"),
            "score": row["score"],
        }
        for n, row in enumerate(ranked[:5], 1)
    ]


def plan_sources(query: str, mode: str, memories: list[dict]) -> dict:
    if mode == "auto":
        campus_terms = (
            "天大",
            "天津大学",
            "校区",
            "北洋园",
            "卫津路",
            "校园",
            "教务",
            "选课",
            "图书馆",
            "自习室",
            "宿舍",
            "学校",
            "校历",
            "保研",
            "转专业",
            "校医院",
            "奖学金",
            "校车",
            "食堂",
        )
        if not memories:
            mode = "campus"
        elif any(term in query for term in campus_terms) or any(
            term in query for term in QueryRewriter.ALIAS_GROUPS
        ):
            mode = "both"
        else:
            mode = "memory"
    if mode == "campus":
        memories = []
    campus = campus_evidence(query) if mode in {"campus", "both"} else []
    selected = [e for pair in zip_longest(memories, campus) for e in pair if e][:5]
    return {"route": mode, "evidence": selected}
