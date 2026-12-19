from app.retrieval.evidence import EvidenceRanker


class FakeReranker:
    def score(self, query: str, candidates: list[dict]) -> list[float]:
        assert query == "北洋园自习室在哪"
        return [0.1, 0.95]


def test_evidence_ranker_uses_model_rerank_scores():
    ranker = EvidenceRanker(reranker=FakeReranker())
    candidates = [
        {
            "doc_id": "a",
            "title": "图书馆说明",
            "snippet": "图书馆开放介绍",
            "source": "wiki",
            "score": 0.8,
            "authority": 2,
            "freshness_days": 90,
            "metadata": {},
        },
        {
            "doc_id": "b",
            "title": "北洋园自习室地点",
            "snippet": "北洋园教学楼自习室位置",
            "source": "wiki",
            "score": 0.4,
            "authority": 2,
            "freshness_days": 90,
            "metadata": {},
        },
    ]

    ranked = ranker.rank(candidates, query="北洋园自习室在哪", retrieval_intent="location")

    assert ranked[0]["doc_id"] == "b"
    assert ranked[0]["rerank_score"] > ranked[1]["rerank_score"]


def test_evidence_ranker_falls_back_without_query():
    ranker = EvidenceRanker(reranker=FakeReranker())
    candidates = [
        {
            "doc_id": "a",
            "title": "更新通知",
            "snippet": "最新安排",
            "source": "wiki",
            "score": 0.7,
            "authority": 5,
            "freshness_days": 1,
            "metadata": {"is_official": True},
        },
        {
            "doc_id": "b",
            "title": "旧FAQ",
            "snippet": "历史说明",
            "source": "wiki",
            "score": 0.6,
            "authority": 1,
            "freshness_days": 400,
            "metadata": {},
        },
    ]

    ranked = ranker.rank(candidates, retrieval_intent="time")

    assert ranked[0]["doc_id"] == "a"
    assert "rerank_score" not in ranked[0]
