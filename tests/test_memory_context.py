from app.memory.context import resolve_query_with_history


def test_resolve_follow_up_time_query_with_campus_switch():
    resolved, used, references = resolve_query_with_history(
        "那卫津路呢",
        [
            {
                "user_query": "北洋园图书馆今天开到几点",
                "resolved_query": "北洋园 图书馆 时间",
                "query_analysis": {
                    "retrieval_intent": "time",
                    "entities": ["北洋园", "图书馆"],
                },
            }
        ],
    )
    assert used is True
    assert resolved == "卫津路 图书馆 时间"
    assert references["entities"] == ["图书馆"]


def test_resolve_follow_up_contact_query():
    resolved, used, references = resolve_query_with_history(
        "电话呢",
        [
            {
                "user_query": "校医院怎么联系",
                "resolved_query": "校医院 联系方式",
                "query_analysis": {
                    "retrieval_intent": "contact",
                    "entities": ["校医院"],
                },
            }
        ],
    )
    assert used is True
    assert resolved == "校医院 联系方式"
    assert references["entities"] == ["校医院"]


def test_resolve_confirmation_follow_up_uses_active_task_memory():
    resolved, used, references = resolve_query_with_history(
        "确认提交",
        [],
        {},
        {"preferred_campus": "北洋园"},
        {
            "summary": "当前待确认动作：create_repair_draft，问题为“宿舍空调报修”",
            "entities": ["宿舍", "空调"],
            "campus": "北洋园",
        },
        [],
    )
    assert used is True
    assert "宿舍" in resolved
    assert references["campus"] == "北洋园"
