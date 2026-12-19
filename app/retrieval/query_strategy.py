from __future__ import annotations


def should_trigger_second_stage(candidates: list[dict]) -> bool:
    if not candidates:
        return True
    if len(candidates) < 3:
        return True
    top_score = float(candidates[0].get("score", 0.0))
    return top_score < 0.45


def second_stage_reason(candidates: list[dict]) -> str:
    if not candidates:
        return "no_candidates"
    if len(candidates) < 3:
        return "low_candidate_count"
    return "low_top_score"
