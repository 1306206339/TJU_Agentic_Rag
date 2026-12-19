from app.agent.answering import build_answer


class FakeAnswerGenerator:
    enabled = True

    def __init__(self, response: str) -> None:
        self.response = response

    def generate(self, *, query: str, task_type: str, evidence: list[dict]) -> str:
        return self.response


def test_answer_uses_only_selected_evidence():
    state = {
        "query": "北洋园自习室在哪",
        "task_type": "faq",
        "selected_evidence_ids": ["doc_2"],
        "evidence": [
            {
                "doc_id": "doc_1",
                "title": "未选中文档",
                "source": "wiki",
                "score": 0.95,
                "snippet": "这条不应出现在答案里",
            },
            {
                "doc_id": "doc_2",
                "title": "选中文档",
                "source": "wiki",
                "score": 0.88,
                "snippet": "这条应出现在答案里",
            },
        ],
    }

    result = build_answer(
        state,
        generator=FakeAnswerGenerator('{"answer":"根据选中文档，自习室位于教学楼。","used_evidence_ids":["doc_2"]}'),
    )

    assert "根据选中文档，自习室位于教学楼。" in result
    assert "参考证据：" in result
    assert "- doc_2: 选中文档" in result


def test_answer_refuses_without_selected_evidence():
    state = {
        "task_type": "faq",
        "selected_evidence_ids": [],
        "evidence": [
            {
                "doc_id": "doc_1",
                "title": "候选文档",
                "source": "wiki",
                "score": 0.95,
                "snippet": "候选内容",
            }
        ],
    }

    result = build_answer(state)

    assert "planner 明确选中的足够证据" in result


def test_answer_falls_back_when_generator_uses_unselected_evidence():
    state = {
        "query": "北洋园自习室在哪",
        "task_type": "faq",
        "selected_evidence_ids": ["doc_2"],
        "evidence": [
            {
                "doc_id": "doc_2",
                "title": "选中文档",
                "source": "wiki",
                "score": 0.88,
                "snippet": "这条应出现在答案里",
            },
        ],
    }

    result = build_answer(
        state,
        generator=FakeAnswerGenerator('{"answer":"我还参考了别的文档。","used_evidence_ids":["doc_3"]}'),
    )

    assert "选中文档" in result
    assert "我还参考了别的文档。" not in result
    assert "- doc_2: 选中文档" in result


def test_answer_handles_chitchat_without_evidence():
    state = {
        "query": "你好",
        "task_type": "chitchat",
        "selected_evidence_ids": [],
        "evidence": [],
    }

    result = build_answer(state)

    assert "你好" in result or "校园知识库助手" in result
    assert "planner 明确选中的足够证据" not in result
