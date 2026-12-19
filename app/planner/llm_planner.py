from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any, Literal, Protocol

import httpx

from app.core.config import get_settings
from app.tools.registry import ToolRegistry
from app.tools.tool_selector import suggest_tool_call

PlannerAction = Literal["answer", "clarify", "retrieve_more", "execute_tool", "deny"]
QueryClarity = Literal["clear", "unclear"]
EvidenceSufficiency = Literal["none", "partial", "sufficient"]
EvidenceCoverage = Literal["none", "single_aspect", "multi_aspect", "complete"]


@dataclass(slots=True)
class PlannerAssessment:
    query_clarity: QueryClarity
    evidence_sufficiency: EvidenceSufficiency
    evidence_coverage: EvidenceCoverage
    tool_applicability: bool
    risk_block: bool
    confirmation_required: bool = False
    rationale: str = ""

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class PlannerDecision:
    decision: PlannerAction
    confidence: float
    reason: str
    assessment: PlannerAssessment | None = None
    planner_source: str = "rule"
    fallback_reason: str | None = None
    selected_evidence_ids: list[str] = field(default_factory=list)
    follow_up_query: str | None = None
    clarification_question: str | None = None
    tool_name: str | None = None
    tool_arguments: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


class Planner(Protocol):
    def plan(
        self,
        *,
        query: str,
        task_type: str,
        risk_level: str,
        needs_clarification: bool,
        clarification_question: str | None,
        query_analysis: dict[str, Any],
        evidence: list[dict[str, Any]],
        role: str,
        department: str | None,
        allow_retrieve_more: bool,
        available_tools: list[dict[str, Any]],
    ) -> PlannerDecision:
        ...


class RulePlanner:
    def plan(
        self,
        *,
        query: str,
        task_type: str,
        risk_level: str,
        needs_clarification: bool,
        clarification_question: str | None,
        query_analysis: dict[str, Any],
        evidence: list[dict[str, Any]],
        role: str,
        department: str | None,
        allow_retrieve_more: bool,
        available_tools: list[dict[str, Any]],
    ) -> PlannerDecision:
        requested_action = self._requested_action(query=query, task_type=task_type)
        assessment = self.assess(
            query=query,
            task_type=task_type,
            risk_level=risk_level,
            needs_clarification=needs_clarification,
            query_analysis=query_analysis,
            evidence=evidence,
            requested_action=requested_action,
        )
        selected_ids = [item.get("doc_id", "") for item in evidence[:3] if item.get("doc_id")]
        decision = self._decision_from_assessment(
            assessment,
            allow_retrieve_more=allow_retrieve_more,
            requested_action=requested_action,
        )

        if decision == "clarify":
            return PlannerDecision(
                decision="clarify",
                confidence=0.95 if needs_clarification else 0.72,
                reason=assessment.rationale or "当前问题仍需补充关键信息。",
                assessment=assessment,
                planner_source="rule",
                selected_evidence_ids=selected_ids[:1],
                clarification_question=clarification_question or "请补充更具体的对象、地点或时间范围。",
            )
        if decision == "deny":
            return PlannerDecision(
                decision="deny",
                confidence=0.82,
                reason=assessment.rationale or "当前请求存在明显风险阻断。",
                assessment=assessment,
                planner_source="rule",
                selected_evidence_ids=selected_ids[:1],
            )
        if decision == "execute_tool":
            selection = self._pick_tool_by_rule(query, query_analysis)
            return PlannerDecision(
                decision="execute_tool",
                confidence=0.78,
                reason=assessment.rationale or "当前问题更适合走工具执行。",
                assessment=assessment,
                planner_source="rule",
                selected_evidence_ids=selected_ids[:2],
                tool_name=selection.get("tool_name"),
                tool_arguments=selection.get("tool_arguments", {}),
            )
        if decision == "retrieve_more":
            return PlannerDecision(
                decision="retrieve_more",
                confidence=0.62,
                reason=assessment.rationale or "当前证据只覆盖了部分关键信息，继续检索一次更稳妥。",
                assessment=assessment,
                planner_source="rule",
                selected_evidence_ids=selected_ids[:1],
                follow_up_query=self._build_follow_up_query(query, query_analysis),
            )
        return PlannerDecision(
            decision="answer",
            confidence=0.78,
            reason=assessment.rationale or "当前证据已足以直接回答。",
            assessment=assessment,
            planner_source="rule",
            selected_evidence_ids=selected_ids,
        )

    def assess(
        self,
        *,
        query: str,
        task_type: str,
        risk_level: str,
        needs_clarification: bool,
        query_analysis: dict[str, Any],
        evidence: list[dict[str, Any]],
        requested_action: PlannerAction | None,
    ) -> PlannerAssessment:
        if risk_level == "high":
            return PlannerAssessment(
                query_clarity="clear",
                evidence_sufficiency="partial" if evidence else "none",
                evidence_coverage="single_aspect" if evidence else "none",
                tool_applicability=False,
                risk_block=True,
                rationale="请求风险等级过高，当前策略直接阻断。",
            )
        if needs_clarification:
            return PlannerAssessment(
                query_clarity="unclear",
                evidence_sufficiency="none",
                evidence_coverage="none",
                tool_applicability=False,
                risk_block=False,
                rationale="任务路由已判定问题不够明确，需要先澄清。",
            )

        top_score = float(evidence[0].get("score", 0.0)) if evidence else 0.0
        entity_count = len(query_analysis.get("entities", []))
        evidence_count = len(evidence)
        compare_like = query_analysis.get("retrieval_intent") == "compare" or task_type == "compare_sources"

        if evidence_count == 0:
            evidence_sufficiency = "none"
            evidence_coverage = "none"
        elif compare_like:
            evidence_sufficiency = "sufficient" if evidence_count >= 2 and top_score >= 0.45 else "partial"
            evidence_coverage = "complete" if evidence_count >= 2 else "single_aspect"
        elif evidence_count >= 1 and top_score >= 0.72:
            evidence_sufficiency = "sufficient"
            evidence_coverage = "complete" if entity_count <= 1 or evidence_count >= 2 else "single_aspect"
        elif evidence_count >= 1:
            evidence_sufficiency = "partial"
            evidence_coverage = "multi_aspect" if evidence_count >= 2 else "single_aspect"
        else:
            evidence_sufficiency = "none"
            evidence_coverage = "none"

        tool_applicability = requested_action == "execute_tool"
        rationale = self._assessment_rationale(
            evidence_sufficiency=evidence_sufficiency,
            evidence_coverage=evidence_coverage,
            tool_applicability=tool_applicability,
            requested_action=requested_action,
            compare_like=compare_like,
        )
        return PlannerAssessment(
            query_clarity="clear",
            evidence_sufficiency=evidence_sufficiency,
            evidence_coverage=evidence_coverage,
            tool_applicability=tool_applicability,
            risk_block=False,
            rationale=rationale,
        )

    def _requested_action(self, *, query: str, task_type: str) -> PlannerAction | None:
        if task_type == "action_request":
            return "execute_tool"
        selection = suggest_tool_call(query, {})
        if selection and selection.force_execute:
            return "execute_tool"
        return None

    def _assessment_rationale(
        self,
        *,
        evidence_sufficiency: EvidenceSufficiency,
        evidence_coverage: EvidenceCoverage,
        tool_applicability: bool,
        requested_action: PlannerAction | None,
        compare_like: bool,
    ) -> str:
        if tool_applicability and requested_action == "execute_tool":
            return "用户问题明显更适合调用工具，而不是仅返回说明文本。"
        if evidence_sufficiency == "none":
            return "当前没有拿到足够证据，先澄清比盲目回答更稳妥。"
        if evidence_sufficiency == "partial":
            return "当前证据只覆盖了部分信息，继续检索一次更有价值。"
        if compare_like and evidence_coverage != "complete":
            return "比较类问题需要多侧证据，当前覆盖仍不完整。"
        return "当前证据已覆盖问题核心，可以直接回答。"

    def _decision_from_assessment(
        self,
        assessment: PlannerAssessment,
        *,
        allow_retrieve_more: bool,
        requested_action: PlannerAction | None,
    ) -> PlannerAction:
        if assessment.risk_block:
            return "deny"
        if assessment.query_clarity == "unclear":
            return "clarify"
        if assessment.tool_applicability and requested_action == "execute_tool":
            return "execute_tool"
        if assessment.evidence_sufficiency == "none":
            return "clarify"
        if (
            assessment.evidence_sufficiency == "partial"
            or assessment.evidence_coverage in {"single_aspect", "multi_aspect"}
        ) and allow_retrieve_more:
            return "retrieve_more"
        return "answer"

    def _build_follow_up_query(self, query: str, query_analysis: dict[str, Any]) -> str:
        terms = query_analysis.get("boost_terms", [])[:2]
        entities = query_analysis.get("entities", [])[:2]
        parts = [query, *entities, *terms]
        return " ".join(part for part in parts if part)

    def _pick_tool_by_rule(self, query: str, query_analysis: dict[str, Any]) -> dict[str, Any]:
        selection = suggest_tool_call(query, query_analysis)
        if selection is None:
            return {"tool_name": "create_ticket_draft", "tool_arguments": {"title": "Agent-created task draft", "body": query}}
        return {"tool_name": selection.tool_name, "tool_arguments": selection.arguments}


class OpenAIPlanner:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.enabled = bool(self.settings.openai_api_key)
        self.fallback = RulePlanner()
        self.registry = ToolRegistry()

    def plan(
        self,
        *,
        query: str,
        task_type: str,
        risk_level: str,
        needs_clarification: bool,
        clarification_question: str | None,
        query_analysis: dict[str, Any],
        evidence: list[dict[str, Any]],
        role: str,
        department: str | None,
        allow_retrieve_more: bool,
        available_tools: list[dict[str, Any]],
    ) -> PlannerDecision:
        if risk_level == "high" or not self.enabled:
            return self.fallback.plan(
                query=query,
                task_type=task_type,
                risk_level=risk_level,
                needs_clarification=needs_clarification,
                clarification_question=clarification_question,
                query_analysis=query_analysis,
                evidence=evidence,
                role=role,
                department=department,
                allow_retrieve_more=allow_retrieve_more,
                available_tools=available_tools,
            )

        try:
            response_text = self._request_plan(
                query=query,
                task_type=task_type,
                risk_level=risk_level,
                needs_clarification=needs_clarification,
                clarification_question=clarification_question,
                query_analysis=query_analysis,
                evidence=evidence,
                role=role,
                department=department,
                allow_retrieve_more=allow_retrieve_more,
                available_tools=available_tools,
            )
        except httpx.TimeoutException:
            fallback_decision = self.fallback.plan(
                query=query,
                task_type=task_type,
                risk_level=risk_level,
                needs_clarification=needs_clarification,
                clarification_question=clarification_question,
                query_analysis=query_analysis,
                evidence=evidence,
                role=role,
                department=department,
                allow_retrieve_more=allow_retrieve_more,
                available_tools=available_tools,
            )
            fallback_decision.fallback_reason = "timeout"
            return fallback_decision
        except httpx.HTTPError:
            fallback_decision = self.fallback.plan(
                query=query,
                task_type=task_type,
                risk_level=risk_level,
                needs_clarification=needs_clarification,
                clarification_question=clarification_question,
                query_analysis=query_analysis,
                evidence=evidence,
                role=role,
                department=department,
                allow_retrieve_more=allow_retrieve_more,
                available_tools=available_tools,
            )
            fallback_decision.fallback_reason = "http_error"
            return fallback_decision
        parsed = self._parse_decision(response_text, allow_retrieve_more=allow_retrieve_more)
        if parsed is not None:
            return parsed
        fallback_decision = self.fallback.plan(
            query=query,
            task_type=task_type,
            risk_level=risk_level,
            needs_clarification=needs_clarification,
            clarification_question=clarification_question,
            query_analysis=query_analysis,
            evidence=evidence,
            role=role,
            department=department,
            allow_retrieve_more=allow_retrieve_more,
            available_tools=available_tools,
        )
        fallback_decision.fallback_reason = "parse_error"
        return fallback_decision

    def _request_plan(
        self,
        *,
        query: str,
        task_type: str,
        risk_level: str,
        needs_clarification: bool,
        clarification_question: str | None,
        query_analysis: dict[str, Any],
        evidence: list[dict[str, Any]],
        role: str,
        department: str | None,
        allow_retrieve_more: bool,
        available_tools: list[dict[str, Any]],
    ) -> str:
        prompt = (
            "你是校园知识库 Agent 的 planner。"
            "你必须先做结构化 assessment，再提出下一步动作。"
            "assessment 包含 query_clarity、evidence_sufficiency、evidence_coverage、tool_applicability、risk_block、rationale。"
            "可选 decision 只有: answer, clarify, retrieve_more, execute_tool, deny。"
            "如果 allow_retrieve_more 为 false，绝对不能建议 retrieve_more。"
            "query_clarity 只能是 clear 或 unclear。"
            "evidence_sufficiency 只能是 none、partial、sufficient。"
            "evidence_coverage 只能是 none、single_aspect、multi_aspect、complete。"
            "只有在证据明显不足且继续检索有价值时，才建议 retrieve_more，并提供单条中文 follow_up_query。"
            "如果建议 execute_tool，必须从 available_tools 中选择合法 tool_name，并输出符合 arguments_schema 的 tool_arguments。"
            "不要编造工具名；如果没有合适工具，就不要建议 execute_tool。"
            "输出 JSON 对象，格式为 "
            "{\"assessment\":{\"query_clarity\":\"clear\",\"evidence_sufficiency\":\"sufficient\","
            "\"evidence_coverage\":\"complete\",\"tool_applicability\":false,\"risk_block\":false,\"rationale\":\"...\"},"
            "\"decision\":\"answer\",\"confidence\":0.0,\"reason\":\"...\","
            "\"selected_evidence_ids\":[\"...\"],\"follow_up_query\":null,\"clarification_question\":null,"
            "\"tool_name\":null,\"tool_arguments\":{}}。"
        )
        summarized_evidence = [
            {
                "doc_id": item.get("doc_id"),
                "title": item.get("title"),
                "source": item.get("source"),
                "score": item.get("score"),
                "rerank_score": item.get("rerank_score"),
                "is_official": item.get("metadata", {}).get("is_official"),
                "freshness_days": item.get("freshness_days"),
                "snippet": item.get("snippet"),
            }
            for item in evidence[:5]
        ]
        user_payload = {
            "query": query,
            "task_type": task_type,
            "risk_level": risk_level,
            "needs_clarification": needs_clarification,
            "clarification_question": clarification_question,
            "query_analysis": query_analysis,
            "evidence": summarized_evidence,
            "available_tools": available_tools,
            "user_context": {"role": role, "department": department},
            "allow_retrieve_more": allow_retrieve_more,
        }
        response = httpx.post(
            f"{self.settings.openai_base_url.rstrip('/')}/chat/completions",
            headers={
                "Authorization": f"Bearer {self.settings.openai_api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": self.settings.openai_model,
                "temperature": 0.1,
                "messages": [
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
                ],
            },
            timeout=self.settings.llm_planner_timeout_seconds,
        )
        response.raise_for_status()
        payload = response.json()
        return payload.get("choices", [{}])[0].get("message", {}).get("content", "")

    def _parse_decision(self, response_text: str, *, allow_retrieve_more: bool) -> PlannerDecision | None:
        payload = self._extract_json(response_text)
        if payload is None:
            return None

        assessment = self._parse_assessment(payload.get("assessment"))
        if assessment is None:
            return None

        requested_decision = payload.get("decision")
        valid_decisions = {"answer", "clarify", "retrieve_more", "execute_tool", "deny"}
        if requested_decision not in valid_decisions:
            requested_decision = None

        confidence = payload.get("confidence", 0.0)
        try:
            confidence = float(confidence)
        except (TypeError, ValueError):
            confidence = 0.0
        confidence = max(0.0, min(confidence, 1.0))

        selected_evidence_ids = payload.get("selected_evidence_ids", [])
        if not isinstance(selected_evidence_ids, list):
            selected_evidence_ids = []
        selected_evidence_ids = [item for item in selected_evidence_ids if isinstance(item, str)]

        follow_up_query = payload.get("follow_up_query")
        if not isinstance(follow_up_query, str) or not follow_up_query.strip():
            follow_up_query = None
        else:
            follow_up_query = follow_up_query.strip()

        clarification_question = payload.get("clarification_question")
        if not isinstance(clarification_question, str) or not clarification_question.strip():
            clarification_question = None
        else:
            clarification_question = clarification_question.strip()

        tool_name = payload.get("tool_name")
        if not isinstance(tool_name, str) or not tool_name.strip():
            tool_name = None
        else:
            tool_name = tool_name.strip()

        tool_arguments = payload.get("tool_arguments", {})
        if not isinstance(tool_arguments, dict):
            tool_arguments = {}

        decision = self.fallback._decision_from_assessment(
            assessment,
            allow_retrieve_more=allow_retrieve_more,
            requested_action=requested_decision if requested_decision == "execute_tool" else None,
        )

        if decision == "execute_tool":
            valid, _ = self.registry.validate_selection(tool_name, tool_arguments)
            if not valid:
                return None
        else:
            tool_name = None
            tool_arguments = {}

        return PlannerDecision(
            decision=decision,
            confidence=confidence,
            reason=str(payload.get("reason", "")).strip() or "planner decision",
            assessment=assessment,
            planner_source="llm",
            selected_evidence_ids=selected_evidence_ids,
            follow_up_query=follow_up_query,
            clarification_question=clarification_question,
            tool_name=tool_name,
            tool_arguments=tool_arguments,
        )

    @staticmethod
    def _parse_assessment(payload: Any) -> PlannerAssessment | None:
        if not isinstance(payload, dict):
            return None
        query_clarity = payload.get("query_clarity")
        evidence_sufficiency = payload.get("evidence_sufficiency")
        evidence_coverage = payload.get("evidence_coverage")
        if query_clarity not in {"clear", "unclear"}:
            return None
        if evidence_sufficiency not in {"none", "partial", "sufficient"}:
            return None
        if evidence_coverage not in {"none", "single_aspect", "multi_aspect", "complete"}:
            return None
        return PlannerAssessment(
            query_clarity=query_clarity,
            evidence_sufficiency=evidence_sufficiency,
            evidence_coverage=evidence_coverage,
            tool_applicability=bool(payload.get("tool_applicability", False)),
            risk_block=bool(payload.get("risk_block", False)),
            confirmation_required=bool(payload.get("confirmation_required", False)),
            rationale=str(payload.get("rationale", "")).strip(),
        )

    @staticmethod
    def _extract_json(response_text: str) -> dict[str, Any] | None:
        if not response_text:
            return None
        try:
            return json.loads(response_text)
        except json.JSONDecodeError:
            start = response_text.find("{")
            end = response_text.rfind("}")
            if start == -1 or end == -1 or start >= end:
                return None
            try:
                return json.loads(response_text[start : end + 1])
            except json.JSONDecodeError:
                return None
