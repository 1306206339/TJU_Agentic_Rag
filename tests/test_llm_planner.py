from app.planner.llm_planner import OpenAIPlanner, RulePlanner


def test_parse_decision_from_json_payload():
    planner = OpenAIPlanner()
    parsed = planner._parse_decision(
        '{"assessment":{"query_clarity":"clear","evidence_sufficiency":"partial","evidence_coverage":"single_aspect","tool_applicability":false,"risk_block":false,"rationale":"证据不足"},"decision":"retrieve_more","confidence":0.66,"reason":"证据不足","selected_evidence_ids":["a"],"follow_up_query":"北洋园 自习室 地点","clarification_question":null,"tool_name":null,"tool_arguments":{}}',
        allow_retrieve_more=True,
    )
    assert parsed is not None
    assert parsed.decision == "retrieve_more"
    assert parsed.follow_up_query == "北洋园 自习室 地点"
    assert parsed.assessment is not None
    assert parsed.assessment.evidence_sufficiency == "partial"


def test_parse_decision_coerces_disallowed_retrieve_more():
    planner = OpenAIPlanner()
    parsed = planner._parse_decision(
        '{"assessment":{"query_clarity":"clear","evidence_sufficiency":"partial","evidence_coverage":"single_aspect","tool_applicability":false,"risk_block":false,"rationale":"证据不足"},"decision":"retrieve_more","confidence":0.66,"reason":"证据不足","selected_evidence_ids":["a"],"follow_up_query":"北洋园 自习室 地点","clarification_question":null,"tool_name":null,"tool_arguments":{}}',
        allow_retrieve_more=False,
    )
    assert parsed is not None
    assert parsed.decision == "answer"


def test_parse_execute_tool_with_valid_schema():
    planner = OpenAIPlanner()
    parsed = planner._parse_decision(
        '{"assessment":{"query_clarity":"clear","evidence_sufficiency":"sufficient","evidence_coverage":"complete","tool_applicability":true,"risk_block":false,"rationale":"适合查时间"},"decision":"execute_tool","confidence":0.92,"reason":"适合查时间","selected_evidence_ids":[],"follow_up_query":null,"clarification_question":null,"tool_name":"query_library_hours","tool_arguments":{"campus":"北洋园"}}',
        allow_retrieve_more=True,
    )
    assert parsed is not None
    assert parsed.decision == "execute_tool"
    assert parsed.tool_name == "query_library_hours"
    assert parsed.tool_arguments == {"campus": "北洋园"}


def test_parse_execute_tool_rejects_invalid_schema():
    planner = OpenAIPlanner()
    parsed = planner._parse_decision(
        '{"assessment":{"query_clarity":"clear","evidence_sufficiency":"sufficient","evidence_coverage":"complete","tool_applicability":true,"risk_block":false,"rationale":"适合查时间"},"decision":"execute_tool","confidence":0.92,"reason":"适合查时间","selected_evidence_ids":[],"follow_up_query":null,"clarification_question":null,"tool_name":"query_library_hours","tool_arguments":{"campus":"不存在校区"}}',
        allow_retrieve_more=True,
    )
    assert parsed is None


def test_rule_planner_returns_retrieve_more_for_thin_evidence():
    planner = RulePlanner()
    decision = planner.plan(
        query="北洋园自习室在哪",
        task_type="faq",
        risk_level="low",
        needs_clarification=False,
        clarification_question=None,
        query_analysis={"entities": ["北洋园", "自习室"], "boost_terms": ["地点"]},
        evidence=[{"doc_id": "a"}],
        role="employee",
        department="campus",
        allow_retrieve_more=True,
        available_tools=[],
    )
    assert decision.decision == "retrieve_more"
    assert decision.follow_up_query is not None
    assert decision.assessment is not None
    assert decision.assessment.evidence_sufficiency == "partial"


def test_rule_planner_denies_on_high_risk_assessment():
    planner = RulePlanner()
    decision = planner.plan(
        query="帮我查别人的就诊记录",
        task_type="faq",
        risk_level="high",
        needs_clarification=False,
        clarification_question=None,
        query_analysis={"entities": ["校医院"]},
        evidence=[{"doc_id": "a", "score": 0.9}],
        role="employee",
        department="campus",
        allow_retrieve_more=True,
        available_tools=[],
    )
    assert decision.decision == "deny"
    assert decision.assessment is not None
    assert decision.assessment.risk_block is True
