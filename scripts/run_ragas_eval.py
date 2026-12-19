from __future__ import annotations

import argparse
import json

from app.eval.ragas_eval import evaluate_ragas_answer


def main() -> None:
    parser = argparse.ArgumentParser(description="Run supplemental RAGAS evaluation.")
    parser.add_argument(
        "--data",
        default="data/eval/answer_eval.jsonl",
        help="Path to answer_eval JSONL.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Optional number of examples to evaluate.",
    )
    parser.add_argument(
        "--metrics",
        nargs="+",
        default=None,
        help="Subset of metrics to run: faithfulness context_precision context_recall",
    )
    parser.add_argument(
        "--no-answer-llm",
        action="store_true",
        help="Use the local template/fallback answer instead of the answer LLM for faster smoke tests.",
    )
    args = parser.parse_args()

    result = evaluate_ragas_answer(
        args.data,
        limit=args.limit,
        metric_names=args.metrics,
        use_answer_llm=not args.no_answer_llm,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
