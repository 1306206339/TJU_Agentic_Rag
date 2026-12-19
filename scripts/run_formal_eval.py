from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.eval.formal import run_formal_eval


def main() -> None:
    parser = argparse.ArgumentParser(description="Run formal evaluation.")
    parser.add_argument("--data-dir", default="data/eval", help="Evaluation data directory.")
    parser.add_argument("--with-ragas", action="store_true", help="Include supplemental RAGAS metrics.")
    parser.add_argument("--ragas-limit", type=int, default=None, help="Optional limit for RAGAS examples.")
    parser.add_argument(
        "--ragas-metrics",
        nargs="+",
        default=None,
        help="Subset of RAGAS metrics: faithfulness context_precision context_recall",
    )
    parser.add_argument(
        "--ragas-no-answer-llm",
        action="store_true",
        help="Use template answer instead of answer LLM when building RAGAS dataset.",
    )
    args = parser.parse_args()

    metrics = run_formal_eval(
        args.data_dir,
        include_ragas=args.with_ragas,
        ragas_limit=args.ragas_limit,
        ragas_metrics=args.ragas_metrics,
        ragas_use_answer_llm=not args.ragas_no_answer_llm,
    )
    print(json.dumps(metrics, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
