from app.tools.tool_selector import suggest_tool_call


def test_selector_picks_library_hours_tool():
    selection = suggest_tool_call("北洋园图书馆今天开到几点", {"retrieval_intent": "time"})
    assert selection is not None
    assert selection.tool_name == "query_library_hours"
    assert selection.force_execute is True


def test_selector_picks_open_service_link():
    selection = suggest_tool_call("选课系统入口在哪", {"retrieval_intent": "location"})
    assert selection is not None
    assert selection.tool_name == "open_service_link"


def test_selector_picks_repair_draft_tool():
    selection = suggest_tool_call("帮我生成宿舍空调报修内容", {"retrieval_intent": "process"})
    assert selection is not None
    assert selection.tool_name == "create_repair_draft"


def test_service_mentions_do_not_override_policy_or_process_questions():
    for query in ("图书馆读者服务管理办法主要讲什么？", "选课系统怎么登录？", "图书馆门禁怎么进？"):
        assert suggest_tool_call(query, {}) is None
    assert suggest_tool_call("选课系统怎么进？", {}).tool_name == "recommend_service_entry"
