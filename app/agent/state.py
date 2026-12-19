from __future__ import annotations

from typing import Any, Literal
from typing_extensions import TypedDict


class AgentState(TypedDict, total=False):
    query: str
    original_query: str
    resolved_query: str
    session_id: str
    user_id: str
    role: str
    department: str | None
    conversation_history: list[dict[str, Any]]
    user_memory_profile: dict[str, Any]
    semantic_memories: list[dict[str, Any]]
    active_task_memory: dict[str, Any]
    episodic_memories: list[dict[str, Any]]
    memory_context: dict[str, Any]
    resolved_references: dict[str, Any]
    context_used: bool

    task_type: str
    task_route_source: str
    task_route_confidence: float | None
    task_route_fallback_reason: str | None
    risk_level: str
    needs_clarification: bool
    clarification_question: str | None
    query_analysis: dict[str, Any]
    retrieval_intent: str
    extracted_entities: list[str]
    rule_queries: list[str]
    llm_queries: list[str]
    retrieval_filters: dict[str, Any]
    boost_terms: list[str]
    rewritten_queries: list[str]
    planner_round: int
    planner_assessment: dict[str, Any]
    planner_decision: dict[str, Any]
    planner_history: list[dict[str, Any]]
    planner_source: str
    planner_fallback_reason: str | None
    planner_confidence: float
    planner_reason: str
    selected_evidence_ids: list[str]
    follow_up_query: str | None
    follow_up_queries: list[str]
    second_retrieval_done: bool

    candidates: list[dict[str, Any]]
    evidence: list[dict[str, Any]]

    next_action: Literal["clarify", "answer", "execute_tool", "deny", "retrieve_more"]
    tool_name: str | None
    tool_arguments: dict[str, Any]
    tool_result: dict[str, Any] | None
    awaiting_confirmation: bool
    requires_confirmation: bool
    confirmation_id: str | None
    confirmation_preview: str | None
    confirmed_tool_call: bool
    allowed: bool
    denial_reason: str | None

    final_answer: str
    verification_status: str
    audit_payload: dict[str, Any]
    error: str | None
