from app.planner.router import RoutedTask, route_task, route_task_with_llm


def test_route_compare():
    routed = route_task("比较制度和FAQ差异")
    assert routed.task_type == "compare_sources"
    assert routed.risk_level == "low"


def test_route_action():
    routed = route_task("帮我创建一个工单")
    assert routed.task_type == "action_request"


def test_route_chitchat():
    routed = route_task("你是什么模型")
    assert routed.task_type == "chitchat"
    assert routed.needs_clarification is False


def test_route_task_with_llm_accepts_high_confidence_llm_route():
    class FakeAnalyzer:
        def analyze(self, *, normalized_query: str, rule_route: RoutedTask) -> RoutedTask:
            assert normalized_query == "你是什么模型"
            assert rule_route.task_type == "chitchat"
            return RoutedTask(
                task_type="chitchat",
                risk_level="low",
                needs_clarification=False,
                route_source="llm",
                confidence=0.95,
            )

    routed = route_task_with_llm("你是什么模型", analyzer=FakeAnalyzer())
    assert routed.task_type == "chitchat"
    assert routed.route_source == "llm"
    assert routed.fallback_reason is None


def test_route_task_with_llm_falls_back_on_low_confidence():
    class FakeAnalyzer:
        def analyze(self, *, normalized_query: str, rule_route: RoutedTask) -> RoutedTask:
            return RoutedTask(
                task_type="faq",
                risk_level="low",
                needs_clarification=False,
                route_source="llm",
                confidence=0.2,
            )

    routed = route_task_with_llm("你是什么模型", analyzer=FakeAnalyzer())
    assert routed.task_type == "chitchat"
    assert routed.route_source == "rule"
    assert routed.fallback_reason == "low_confidence"


def test_route_task_with_llm_falls_back_on_timeout():
    class FakeHttpTimeoutAnalyzer:
        def analyze(self, *, normalized_query: str, rule_route: RoutedTask) -> RoutedTask:
            import httpx

            raise httpx.ReadTimeout("timed out")

    routed = route_task_with_llm("你是什么模型", analyzer=FakeHttpTimeoutAnalyzer())
    assert routed.task_type == "chitchat"
    assert routed.route_source == "rule"
    assert routed.fallback_reason == "timeout"
