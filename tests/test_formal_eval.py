from app.eval.formal import evaluate_answer, evaluate_planner, evaluate_rerank, evaluate_retrieval


def test_retrieval_eval_returns_article_level_metrics():
    metrics = evaluate_retrieval("data/eval/retrieval_eval.jsonl")
    assert metrics["examples"] == 60
    assert 0.0 <= metrics["article_hit_at_3"] <= 1.0
    assert 0.0 <= metrics["article_mrr"] <= 1.0


def test_planner_eval_returns_accuracy():
    metrics = evaluate_planner("data/eval/planner_eval.jsonl")
    assert metrics["examples"] == 60
    assert 0.0 <= metrics["accuracy"] <= 1.0
    assert "answer" in metrics["by_action"]


def test_answer_eval_returns_citation_metrics():
    metrics = evaluate_answer("data/eval/answer_eval.jsonl")
    assert metrics["examples"] == 60
    assert 0.0 <= metrics["citation_coverage"] <= 1.0
    assert 0.0 <= metrics["faithfulness_rate"] <= 1.0


def test_rerank_eval_returns_ndcg_metrics():
    metrics = evaluate_rerank("data/eval/rerank_eval.jsonl")
    assert metrics["examples"] == 60
    assert 0.0 <= metrics["ndcg_at_5"] <= 1.0
    assert 0.0 <= metrics["mrr"] <= 1.0
