from app.core.config import get_settings
from app.retrieval.query_rewriter import QueryRewriter
from app.retrieval.llm_intent import IntentResult


class StubMultiQueryGenerator:
    def __init__(self, queries: list[str] | None = None) -> None:
        self.queries = queries or []

    def generate(self, **_: object) -> list[str]:
        return list(self.queries)


class StubIntentAnalyzer:
    def __init__(self, result: IntentResult | None = None) -> None:
        self.result = result or IntentResult()

    def analyze(self, **_: object) -> IntentResult:
        return self.result


def test_analyze_keeps_original_query_in_expansions():
    rewriter = QueryRewriter(multi_query_generator=StubMultiQueryGenerator())
    query = "北洋园自习室在哪"
    analysis = rewriter.analyze(query)
    assert query in analysis.expanded_queries


def test_analyze_extracts_entities_and_filters():
    rewriter = QueryRewriter(multi_query_generator=StubMultiQueryGenerator())
    analysis = rewriter.analyze("北洋园自习室在哪")
    assert "北洋园" in analysis.entities
    assert "自习室" in analysis.entities
    assert analysis.retrieval_intent == "location"
    assert analysis.filters["campus"] == "北洋园"
    assert analysis.filters["category"] == "classrooms"
    assert analysis.filters["topic"] == "campus_facilities"


def test_analyze_adds_intent_boost_terms():
    rewriter = QueryRewriter(multi_query_generator=StubMultiQueryGenerator())
    analysis = rewriter.analyze("图书馆在哪")
    assert "地点" in analysis.boost_terms
    assert "位置" in analysis.boost_terms
    assert any("地点" in item for item in analysis.expanded_queries)


def test_analyze_adds_category_hints_for_course_queries():
    rewriter = QueryRewriter(multi_query_generator=StubMultiQueryGenerator())
    analysis = rewriter.analyze("选课什么时候开始")
    assert analysis.retrieval_intent == "time"
    assert any("courses" in item for item in analysis.expanded_queries)
    assert any("课表" in item for item in analysis.expanded_queries)
    assert any("开放时间" in item or "截止时间" in item for item in analysis.expanded_queries)


def test_analyze_merges_llm_multi_queries():
    llm_queries = ["北洋园校区自习空间位置", "北洋园空闲教室地点"]
    rewriter = QueryRewriter(multi_query_generator=StubMultiQueryGenerator(llm_queries))
    analysis = rewriter.analyze("北洋园自习室在哪", include_llm=True)
    assert analysis.llm_queries == llm_queries
    for query in llm_queries:
        assert query in analysis.expanded_queries


def test_enrich_with_llm_only_happens_in_second_stage():
    llm_queries = ["选课开始时间通知", "选课安排公告"]
    rewriter = QueryRewriter(multi_query_generator=StubMultiQueryGenerator(llm_queries))
    base_analysis = rewriter.analyze("选课什么时候开始", include_llm=False)
    enriched = rewriter.enrich_with_llm(base_analysis, reason="low_top_score")
    assert base_analysis.llm_queries == []
    assert enriched.llm_queries == llm_queries
    assert enriched.second_stage_triggered is True
    assert enriched.second_stage_reason == "low_top_score"


def test_policy_intent_wins_over_time_words():
    rewriter = QueryRewriter(multi_query_generator=StubMultiQueryGenerator())
    analysis = rewriter.analyze("宿舍自习室的开放规则是什么？")
    assert analysis.retrieval_intent == "policy"


def test_compare_queries_do_not_overconstrain_topic_filters():
    rewriter = QueryRewriter(multi_query_generator=StubMultiQueryGenerator())
    analysis = rewriter.analyze("保研和转专业有什么区别？")
    assert analysis.retrieval_intent == "compare"
    assert "topic" not in analysis.filters
    assert "category" not in analysis.filters


def test_process_queries_expand_service_terms():
    rewriter = QueryRewriter(multi_query_generator=StubMultiQueryGenerator())
    analysis = rewriter.analyze("图书馆阅览座位怎么预约？")
    assert analysis.retrieval_intent == "process"
    assert "入口" in analysis.boost_terms
    assert "系统" in analysis.boost_terms
    assert any("服务入口" in item or "系统入口" in item for item in analysis.expanded_queries)


def test_contact_intent_wins_over_generic_how_words():
    rewriter = QueryRewriter(multi_query_generator=StubMultiQueryGenerator())
    analysis = rewriter.analyze("校医院怎么联系？")
    assert analysis.retrieval_intent == "contact"


def test_specific_laundry_entity_avoids_generic_dorm_filter():
    rewriter = QueryRewriter(multi_query_generator=StubMultiQueryGenerator())
    analysis = rewriter.analyze("宿舍公共洗衣机怎么使用？")
    assert "category" not in analysis.filters
    assert analysis.filters.get("topic") == "campus_life"


def test_high_confidence_llm_intent_overrides_rule_intent(monkeypatch):
    monkeypatch.setenv("ENABLE_LLM_INTENT_RECOGNITION", "true")
    get_settings.cache_clear()
    rewriter = QueryRewriter(
        multi_query_generator=StubMultiQueryGenerator(),
        intent_analyzer=StubIntentAnalyzer(
            IntentResult(
                retrieval_intent="contact",
                entities=["校医院"],
                confidence=0.92,
            )
        ),
    )
    analysis = rewriter.analyze("校医院怎么联系？")
    assert analysis.rule_retrieval_intent == "contact" or analysis.rule_retrieval_intent == "process"
    assert analysis.retrieval_intent == "contact"
    assert analysis.intent_source == "llm"
    assert "校医院" in analysis.entities
    get_settings.cache_clear()


def test_low_confidence_llm_intent_falls_back_to_rule(monkeypatch):
    monkeypatch.setenv("ENABLE_LLM_INTENT_RECOGNITION", "true")
    get_settings.cache_clear()
    rewriter = QueryRewriter(
        multi_query_generator=StubMultiQueryGenerator(),
        intent_analyzer=StubIntentAnalyzer(
            IntentResult(
                retrieval_intent="time",
                entities=["图书馆"],
                confidence=0.4,
            )
        ),
    )
    analysis = rewriter.analyze("图书馆在哪")
    assert analysis.rule_retrieval_intent == "location"
    assert analysis.retrieval_intent == "location"
    assert analysis.intent_source == "rule"
    get_settings.cache_clear()


def test_policy_queries_recognize_management_measures():
    rewriter = QueryRewriter(multi_query_generator=StubMultiQueryGenerator())
    analysis = rewriter.analyze("图书馆读者服务管理办法主要讲什么？")
    assert analysis.retrieval_intent == "policy"


def test_compare_queries_expand_entity_specific_queries():
    rewriter = QueryRewriter(multi_query_generator=StubMultiQueryGenerator())
    analysis = rewriter.analyze("保研和转专业有什么区别？")
    assert any("推免 区别" == item for item in analysis.rule_queries)
    assert any("转专业 区别" == item for item in analysis.rule_queries)
