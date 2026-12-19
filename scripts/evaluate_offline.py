from app.eval.offline import run_offline_eval


def main() -> None:
    metrics = run_offline_eval("data/eval_dataset.jsonl")
    print(metrics)


if __name__ == "__main__":
    main()
