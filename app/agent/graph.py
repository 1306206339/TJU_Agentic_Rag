from __future__ import annotations

from typing import Literal

from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from app.agent.answering import build_answer
from app.agent.state import AgentState
from app.core.models import AuditLog
from app.memory.context import resolve_query_with_history
from app.memory.service import MemoryService
from app.planner.llm_planner import OpenAIPlanner
from app.planner.router import route_task_with_llm
from app.retrieval.evidence import EvidenceRanker
from app.retrieval.query_rewriter import QueryRewriter
from app.retrieval.query_strategy import second_stage_reason, should_trigger_second_stage
from app.retrieval.retriever import Retriever
from app.security.guardrails import GuardrailService
from app.tools.confirmation import build_confirmation_id, build_tool_preview
from app.tools.mcp_models import format_mcp_tool_result
from app.tools.registry import ToolRegistry
from app.tools.tool_selector import suggest_tool_call


def load_memory(state: AgentState, *, db: Session) -> AgentState:
    memory = MemoryService()
    bundle = memory.load_memory_bundle(
        db=db,
        session_id=state["session_id"],
        user_id=state["user_id"],
        query=state.get("original_query", state.get("query", "")),
    )
    return bundle


def classify_task(state: AgentState) -> AgentState:
    routed = route_task_with_llm(state["query"])
    return {
        "task_type": routed.task_type,
        "task_route_source": routed.route_source,
        "task_route_confidence": routed.confidence,
        "task_route_fallback_reason": routed.fallback_reason,
        "risk_level": routed.risk_level,
        "needs_clarification": routed.needs_clarification,
        "clarification_question": routed.clarification_question,
    }


def route_after_classify(state: AgentState) -> Literal["answer", "rewrite_query"]:
    if state.get("task_type") == "chitchat":
        return "answer"
    return "rewrite_query"


def resolve_context(state: AgentState) -> AgentState:
    original_query = state.get("original_query") or state["query"]
    resolved_query, used_context, resolved_references = resolve_query_with_history(
        original_query,
        state.get("conversation_history", []),
        state.get("user_memory_profile", {}),
        state.get("memory_context", {}),
        state.get("active_task_memory", {}),
        state.get("episodic_memories", []),
    )
    return {
        "original_query": original_query,
        "query": resolved_query or original_query,
        "resolved_query": resolved_query or original_query,
        "resolved_references": resolved_references,
        "context_used": used_context,
    }


def rewrite_query(state: AgentState) -> AgentState:
    rewriter = QueryRewriter()
    analysis = rewriter.analyze(state["query"], include_llm=False)
    return {
        "planner_round": 0,
        "planner_history": [],
        "follow_up_queries": [],
        "second_retrieval_done": False,
        "query_analysis": analysis.as_dict(),
        "retrieval_intent": analysis.retrieval_intent,
        "extracted_entities": analysis.entities,
        "rule_queries": analysis.rule_queries,
        "llm_queries": analysis.llm_queries,
        "retrieval_filters": analysis.filters,
        "boost_terms": analysis.boost_terms,
        "rewritten_queries": analysis.expanded_queries,
    }


def retrieve_candidates(state: AgentState) -> AgentState:
    retriever = Retriever()
    rewritten_queries = state.get("rewritten_queries", [state["query"]])
    candidates = retriever.retrieve(
        rewritten_queries,
        department=state.get("department"),
        role=state.get("role", "employee"),
        filters=state.get("retrieval_filters"),
        boost_terms=state.get("boost_terms"),
        retrieval_intent=state.get("retrieval_intent"),
    )
    updates: AgentState = {"candidates": candidates}

    if should_trigger_second_stage(candidates):
        rewriter = QueryRewriter()
        if state.get("query_analysis"):
            analysis = rewriter.enrich_with_llm(
                rewriter.analyze(state["query"], include_llm=False),
                reason=second_stage_reason(candidates),
            )
            if analysis.llm_queries:
                second_pass_candidates = retriever.retrieve(
                    analysis.expanded_queries,
                    department=state.get("department"),
                    role=state.get("role", "employee"),
                    filters=analysis.filters,
                    boost_terms=analysis.boost_terms,
                    retrieval_intent=analysis.retrieval_intent,
                )
                updates.update(
                    {
                        "query_analysis": analysis.as_dict(),
                        "rule_queries": analysis.rule_queries,
                        "llm_queries": analysis.llm_queries,
                        "rewritten_queries": analysis.expanded_queries,
                        "candidates": second_pass_candidates,
                    }
                )
    return updates


def score_evidence(state: AgentState) -> AgentState:
    ranker = EvidenceRanker()
    evidence = ranker.rank(
        state.get("candidates", []),
        query=state.get("query", ""),
        retrieval_intent=state.get("retrieval_intent"),
    )
    return {"evidence": evidence[:5]}


def plan_next_action(state: AgentState) -> AgentState:
    planner = OpenAIPlanner()
    registry = ToolRegistry()
    allow_retrieve_more = not state.get("second_retrieval_done", False)
    decision = planner.plan(
        query=state["query"],
        task_type=state.get("task_type", "faq"),
        risk_level=state.get("risk_level", "low"),
        needs_clarification=state.get("needs_clarification", False),
        clarification_question=state.get("clarification_question"),
        query_analysis=state.get("query_analysis", {}),
        evidence=state.get("evidence", []),
        role=state.get("role", "employee"),
        department=state.get("department"),
        allow_retrieve_more=allow_retrieve_more,
        available_tools=registry.specs(),
    )
    next_action = decision.decision
    if next_action == "retrieve_more" and (not allow_retrieve_more or not decision.follow_up_query):
        next_action = "clarify"
    tool_name = decision.tool_name if next_action == "execute_tool" else None
    tool_arguments: dict[str, object] = dict(decision.tool_arguments) if next_action == "execute_tool" else {}

    valid_tool_selection = True
    if next_action == "execute_tool":
        valid_tool_selection, _ = registry.validate_selection(tool_name, tool_arguments)
    if next_action == "execute_tool" and not valid_tool_selection:
        selection = suggest_tool_call(state["query"], state.get("query_analysis", {}))
        if selection is not None:
            tool_name = selection.tool_name
            tool_arguments = selection.arguments
        else:
            next_action = "clarify"
    elif next_action == "answer":
        selection = suggest_tool_call(state["query"], state.get("query_analysis", {}))
        if selection is not None and selection.force_execute:
            next_action = "execute_tool"
            tool_name = selection.tool_name
            tool_arguments = selection.arguments
    planner_round = state.get("planner_round", 0) + 1
    history = list(state.get("planner_history", []))
    history.append(
        {
            "round": planner_round,
            **decision.as_dict(),
        }
    )
    update: AgentState = {
        "planner_round": planner_round,
        "planner_assessment": decision.assessment.as_dict() if decision.assessment else {},
        "planner_decision": decision.as_dict(),
        "planner_history": history,
        "planner_source": decision.planner_source,
        "planner_fallback_reason": decision.fallback_reason,
        "planner_confidence": decision.confidence,
        "planner_reason": decision.reason,
        "selected_evidence_ids": decision.selected_evidence_ids,
        "follow_up_query": decision.follow_up_query,
        "next_action": next_action,
        "tool_name": tool_name if next_action == "execute_tool" else None,
        "tool_arguments": tool_arguments if next_action == "execute_tool" else {},
        "confirmed_tool_call": state.get("confirmed_tool_call", False),
    }
    if next_action == "clarify" and decision.clarification_question:
        update["clarification_question"] = decision.clarification_question
    if next_action == "deny":
        update.update(
            allowed=False,
            denial_reason=decision.reason,
            final_answer="该请求未通过策略检查，无法执行。",
        )
    return update


def retrieve_more(state: AgentState) -> AgentState:
    follow_up_query = state.get("follow_up_query")
    if not follow_up_query:
        return {"next_action": "clarify", "second_retrieval_done": True}

    rewriter = QueryRewriter()
    retriever = Retriever()
    analysis = rewriter.analyze(follow_up_query, include_llm=False)
    rewritten_queries = analysis.expanded_queries
    candidates = retriever.retrieve(
        rewritten_queries,
        department=state.get("department"),
        role=state.get("role", "employee"),
        filters=analysis.filters,
        boost_terms=analysis.boost_terms,
        retrieval_intent=analysis.retrieval_intent,
    )
    follow_up_queries = list(state.get("follow_up_queries", []))
    follow_up_queries.append(follow_up_query)
    return {
        "second_retrieval_done": True,
        "follow_up_queries": follow_up_queries,
        "query_analysis": analysis.as_dict(),
        "retrieval_intent": analysis.retrieval_intent,
        "extracted_entities": analysis.entities,
        "rule_queries": analysis.rule_queries,
        "llm_queries": analysis.llm_queries,
        "retrieval_filters": analysis.filters,
        "boost_terms": analysis.boost_terms,
        "rewritten_queries": rewritten_queries,
        "candidates": candidates,
    }


def answer(state: AgentState) -> AgentState:
    return {"final_answer": build_answer(state)}


def clarify(state: AgentState) -> AgentState:
    question = state.get("clarification_question") or "请补充更具体的实体、时间范围或目标动作。"
    return {"final_answer": question}


def execute_tool(state: AgentState) -> AgentState:
    registry = ToolRegistry()
    guardrails = GuardrailService()
    tool_name = state.get("tool_name")
    valid_tool, validation_reason = registry.validate_selection(tool_name, state.get("tool_arguments", {}))
    if not valid_tool:
        return {
            "next_action": "deny",
            "allowed": False,
            "denial_reason": validation_reason,
            "final_answer": f"工具调用参数校验失败：{validation_reason}",
        }
    tool = registry.get(tool_name)

    if tool_name == "create_ticket_draft":
        preview_arguments = {
            "title": "Agent-created task draft",
            "body": state["query"],
            **state.get("tool_arguments", {}),
        }
    else:
        preview_arguments = dict(state.get("tool_arguments", {}))

    if tool_name in {"search_docs", "read_doc"}:
        preview_arguments.update(role=state.get("role", "employee"), department=state.get("department"))

    if tool.requires_confirmation and not state.get("confirmed_tool_call", False):
        confirmation_id = build_confirmation_id()
        preview = build_tool_preview(tool_name, preview_arguments)
        return {
            "allowed": True,
            "awaiting_confirmation": True,
            "requires_confirmation": True,
            "tool_arguments": preview_arguments,
            "confirmation_id": confirmation_id,
            "confirmation_preview": preview,
            "final_answer": preview,
        }

    decision = guardrails.check_tool_access(
        user_id=state["user_id"],
        role=state.get("role", "employee"),
        department=state.get("department"),
        task_type=state.get("task_type", "action_request"),
        tool_name=tool_name,
        risk_level=state.get("risk_level", "medium"),
        parameters={"query": state["query"], **preview_arguments},
    )

    if not decision.get("allow", False):
        return {
            "next_action": "deny",
            "allowed": False,
            "denial_reason": decision.get("reason", "tool execution denied"),
            "final_answer": f"工具调用被策略拒绝：{decision.get('reason', 'unknown reason')}",
        }

    try:
        result = tool.run(**preview_arguments)
    except Exception:
        result = {"status": "error", "tool_name": tool_name, "message": "工具调用异常"}
    if result.get("status") == "error" or result.get("result_type") == "error":
        return {
            "tool_result": result,
            "error": "tool_execution_failed",
            "final_answer": f"工具 {tool_name} 执行失败：{result.get('message') or result.get('summary') or '未返回结果'}",
        }
    if tool_name == "search_docs":
        formatted_result = "\n".join(
            f"{item['title']}（{item['source']}）：{item['snippet']}"
            for item in result.get("results", [])[:3]
        ) or "没有找到可访问的相关文档。"
    else:
        formatted_result = format_mcp_tool_result(result) if "result_type" in result else str(result)
    return {
        "allowed": True,
        "awaiting_confirmation": False,
        "requires_confirmation": tool.requires_confirmation,
        "confirmation_id": None,
        "confirmation_preview": None,
        "tool_result": result,
        "final_answer": f"已执行工具 {tool_name}。\n{formatted_result}",
    }


def verify_result(state: AgentState) -> AgentState:
    if state.get("error"):
        return {"verification_status": "failed"}
    if not state.get("allowed", True):
        return {"verification_status": "denied"}
    if state.get("awaiting_confirmation"):
        return {"verification_status": "pending"}
    if state.get("final_answer"):
        return {"verification_status": "verified"}
    return {"verification_status": "failed", "error": "empty final answer"}


def update_memory(state: AgentState, *, db: Session) -> AgentState:
    memory = MemoryService()
    memory.record_turn(db=db, state=state, source="confirm" if state.get("confirmed_tool_call") else "query")
    refreshed = memory.load_memory_bundle(
        db=db,
        session_id=state["session_id"],
        user_id=state["user_id"],
        query=state.get("original_query", state.get("query", "")),
    )
    return refreshed


def audit_log(state: AgentState, *, db: Session) -> AgentState:
    trace_payload = {
        "original_query": state.get("original_query"),
        "resolved_query": state.get("resolved_query", state.get("query")),
        "context_used": state.get("context_used", False),
        "conversation_history": state.get("conversation_history", [])[-3:],
        "user_memory_profile": state.get("user_memory_profile", {}),
        "semantic_memories": state.get("semantic_memories", []),
        "active_task_memory": state.get("active_task_memory", {}),
        "episodic_memories": state.get("episodic_memories", [])[:3],
        "memory_context": state.get("memory_context", {}),
        "resolved_references": state.get("resolved_references", {}),
        "task_type": state.get("task_type"),
        "task_route_source": state.get("task_route_source", "rule"),
        "task_route_confidence": state.get("task_route_confidence"),
        "task_route_fallback_reason": state.get("task_route_fallback_reason"),
        "risk_level": state.get("risk_level"),
        "retrieval_intent": state.get("retrieval_intent"),
        "extracted_entities": state.get("extracted_entities", []),
        "rule_queries": state.get("rule_queries", []),
        "llm_queries": state.get("llm_queries", []),
        "retrieval_filters": state.get("retrieval_filters", {}),
        "boost_terms": state.get("boost_terms", []),
        "rewritten_queries": state.get("rewritten_queries", []),
        "planner_round": state.get("planner_round", 0),
        "planner_assessment": state.get("planner_assessment", {}),
        "planner_decision": state.get("planner_decision", {}),
        "planner_history": state.get("planner_history", []),
        "planner_source": state.get("planner_source", "rule"),
        "planner_fallback_reason": state.get("planner_fallback_reason"),
        "planner_confidence": state.get("planner_confidence"),
        "planner_reason": state.get("planner_reason"),
        "selected_evidence_ids": state.get("selected_evidence_ids", []),
        "follow_up_query": state.get("follow_up_query"),
        "follow_up_queries": state.get("follow_up_queries", []),
        "awaiting_confirmation": state.get("awaiting_confirmation", False),
        "confirmation_id": state.get("confirmation_id"),
        "confirmation_preview": state.get("confirmation_preview"),
        "tool_result": state.get("tool_result"),
        "evidence": state.get("evidence", []),
        "denial_reason": state.get("denial_reason"),
        "allowed": state.get("allowed", True),
        "verification_status": state.get("verification_status"),
    }
    row = AuditLog(
        session_id=state["session_id"],
        user_id=state["user_id"],
        task_type=state.get("task_type", "unknown"),
        action=state.get("next_action", "answer"),
        allowed=state.get("allowed", True),
        query=state["query"],
        result_summary=state.get("final_answer", "")[:500],
        trace_payload=trace_payload,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {
        "audit_payload": {
            "audit_id": row.id,
            "query_analysis": state.get("query_analysis", {}),
            **trace_payload,
        }
    }


def route_after_decision(state: AgentState) -> Literal["clarify", "answer", "execute_tool", "deny", "retrieve_more"]:
    return state.get("next_action", "answer")


def build_graph(*, db: Session):
    graph = StateGraph(AgentState)
    graph.add_node("load_memory", lambda state: load_memory(state, db=db))
    graph.add_node("resolve_context", resolve_context)
    graph.add_node("classify_task", classify_task)
    graph.add_node("rewrite_query", rewrite_query)
    graph.add_node("retrieve_candidates", retrieve_candidates)
    graph.add_node("score_evidence", score_evidence)
    graph.add_node("plan_next_action", plan_next_action)
    graph.add_node("retrieve_more", retrieve_more)
    graph.add_node("clarify", clarify)
    graph.add_node("answer", answer)
    graph.add_node("execute_tool", execute_tool)
    graph.add_node("verify_result", verify_result)
    graph.add_node("update_memory", lambda state: update_memory(state, db=db))
    graph.add_node("audit_log", lambda state: audit_log(state, db=db))

    graph.add_conditional_edges(
        START,
        lambda state: "execute_tool" if state.get("confirmed_tool_call") else "load_memory",
        ["execute_tool", "load_memory"],
    )
    graph.add_edge("load_memory", "resolve_context")
    graph.add_edge("resolve_context", "classify_task")
    graph.add_conditional_edges(
        "classify_task",
        route_after_classify,
        {
            "answer": "answer",
            "rewrite_query": "rewrite_query",
        },
    )
    graph.add_edge("rewrite_query", "retrieve_candidates")
    graph.add_edge("retrieve_candidates", "score_evidence")
    graph.add_edge("score_evidence", "plan_next_action")
    graph.add_conditional_edges(
        "plan_next_action",
        route_after_decision,
        {
            "retrieve_more": "retrieve_more",
            "clarify": "clarify",
            "answer": "answer",
            "execute_tool": "execute_tool",
            "deny": "verify_result",
        },
    )
    graph.add_edge("retrieve_more", "score_evidence")
    graph.add_edge("clarify", "verify_result")
    graph.add_edge("answer", "verify_result")
    graph.add_edge("execute_tool", "verify_result")
    graph.add_edge("verify_result", "update_memory")
    graph.add_edge("update_memory", "audit_log")
    graph.add_edge("audit_log", END)
    return graph.compile()


def invoke_graph(state: AgentState, *, db: Session) -> AgentState:
    app = build_graph(db=db)
    return app.invoke(state)
