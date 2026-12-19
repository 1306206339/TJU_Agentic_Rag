from app.retrieval.query_strategy import second_stage_reason, should_trigger_second_stage


def test_second_stage_triggers_when_no_candidates():
    assert should_trigger_second_stage([]) is True
    assert second_stage_reason([]) == "no_candidates"


def test_second_stage_triggers_when_candidate_count_is_low():
    candidates = [{"score": 0.9}, {"score": 0.8}]
    assert should_trigger_second_stage(candidates) is True
    assert second_stage_reason(candidates) == "low_candidate_count"


def test_second_stage_triggers_when_top_score_is_weak():
    candidates = [{"score": 0.4}, {"score": 0.35}, {"score": 0.3}]
    assert should_trigger_second_stage(candidates) is True
    assert second_stage_reason(candidates) == "low_top_score"


def test_second_stage_skips_when_first_pass_is_strong():
    candidates = [{"score": 0.72}, {"score": 0.51}, {"score": 0.4}]
    assert should_trigger_second_stage(candidates) is False
