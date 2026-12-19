from __future__ import annotations

import json
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from datasets import Dataset
from openai import OpenAI
from ragas import evaluate
from ragas.llms import llm_factory
from ragas.run_config import RunConfig

with warnings.catch_warnings():
    warnings.filterwarnings("ignore", category=DeprecationWarning, module="ragas.metrics")
    from ragas.metrics import context_precision, context_recall, faithfulness

from app.agent.answering import AnswerGenerator, build_answer
from app.core.config import get_settings

ROOT = Path(__file__).resolve().parents[2]


@dataclass(slots=True)
class RagasEvalExample:
    query: str
    payload: dict[str, Any]


class _DisabledAnswerGenerator:
    enabled = False

    def generate(self, *, query: str, task_type: str, evidence: list[dict[str, Any]]) -> str:
        raise RuntimeError("disabled")


def _resolve_path(path: str | Path) -> Path:
    candidate = Path(path)
    if candidate.exists():
        return candidate
    repo_relative = ROOT / candidate
    if repo_relative.exists():
        return repo_relative
    return candidate


def _load_jsonl(path: str | Path, *, limit: int | None = None) -> list[RagasEvalExample]:
    rows: list[RagasEvalExample] = []
    for line in _resolve_path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        payload = json.loads(line)
        rows.append(RagasEvalExample(query=payload["query"], payload=payload))
        if limit is not None and len(rows) >= limit:
            break
    return rows


def _build_contexts(evidence: list[dict[str, Any]]) -> list[str]:
    contexts: list[str] = []
    for item in evidence:
        title = str(item.get("title") or "").strip()
        snippet = str(item.get("snippet") or "").strip()
        if title and snippet:
            contexts.append(f"{title}\n{snippet}")
        elif snippet:
            contexts.append(snippet)
        elif title:
            contexts.append(title)
    return contexts


def _build_dataset_rows(
    examples: list[RagasEvalExample],
    *,
    generator: AnswerGenerator | None = None,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for example in examples:
        payload = example.payload
        answer = build_answer(payload, generator=generator)
        rows.append(
            {
                "user_input": example.query,
                "response": answer,
                "retrieved_contexts": _build_contexts(payload.get("evidence", [])),
                "reference": payload.get("reference_answer", ""),
                "query_id": payload.get("query_id"),
            }
        )
    return rows


def _build_ragas_llm():
    settings = get_settings()
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is required for RAGAS evaluation.")
    client = OpenAI(api_key=settings.openai_api_key, base_url=settings.openai_base_url)
    return llm_factory(
        settings.openai_model,
        client=client,
        max_completion_tokens=2048,
        reasoning_effort="low",
    )


def evaluate_ragas_answer(
    dataset_path: str | Path = "data/eval/answer_eval.jsonl",
    *,
    limit: int | None = None,
    metric_names: list[str] | None = None,
    use_answer_llm: bool = True,
) -> dict[str, Any]:
    examples = _load_jsonl(dataset_path, limit=limit)
    generator = None if use_answer_llm else _DisabledAnswerGenerator()
    rows = _build_dataset_rows(examples, generator=generator)
    dataset = Dataset.from_list(rows)
    llm = _build_ragas_llm()

    metric_catalog = {
        "faithfulness": faithfulness,
        "context_precision": context_precision,
        "context_recall": context_recall,
    }
    selected_metric_names = metric_names or ["faithfulness", "context_precision", "context_recall"]
    selected_metrics = []
    for name in selected_metric_names:
        metric = metric_catalog.get(name)
        if metric is None:
            raise ValueError(f"Unsupported RAGAS metric: {name}")
        metric.llm = llm
        selected_metrics.append(metric)

    result = evaluate(
        dataset,
        metrics=selected_metrics,
        run_config=RunConfig(timeout=60, max_retries=2, max_wait=10, max_workers=4),
        show_progress=True,
    )
    frame = result.to_pandas()
    means = frame.mean(numeric_only=True).to_dict()
    return {
        "examples": len(rows),
        "metrics": {
            name: float(means.get(name, 0.0))
            for name in selected_metric_names
        },
    }
