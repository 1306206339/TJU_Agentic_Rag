from app.tools.mcp_models import format_mcp_tool_result


def test_format_link_result():
    text = format_mcp_tool_result(
        {
            "result_type": "link",
            "title": "选课系统入口",
            "summary": "天津大学教育教学信息管理系统入口",
            "url": "https://classes.tju.edu.cn/",
            "payload": {"usage_hint": "建议登录后访问"},
        }
    )
    assert "入口链接" in text
    assert "https://classes.tju.edu.cn/" in text


def test_format_draft_result():
    text = format_mcp_tool_result(
        {
            "result_type": "draft",
            "title": "宿舍报修草稿",
            "payload": {
                "body": "报修事项：空调不制冷。",
                "service_url": "https://hq.tju.edu.cn/",
            },
            "next_step": "请确认后提交",
        }
    )
    assert "草稿内容" in text
    assert "提交入口" in text
