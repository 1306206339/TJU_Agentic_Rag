from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.tjubot_wiki_common import (
    MANIFESTS_DIR,
    DISCOVERY_PROGRESS_PATH,
    discover_site_urls,
    discover_site_urls_until_converged,
    ensure_directories,
    load_seed_urls,
    load_discovery_progress,
    write_json,
    write_jsonl,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Discover and count TJU Bot wiki article URLs.")
    parser.add_argument("--seed-url", action="append", dest="seed_urls", help="Optional seed URL.")
    parser.add_argument("--timeout-seconds", type=float, default=15.0, help="HTTP timeout seconds.")
    parser.add_argument("--delay-seconds", type=float, default=0.5, help="Delay between requests.")
    parser.add_argument("--max-pages", type=int, default=1500, help="Maximum pages to scan.")
    parser.add_argument(
        "--until-converged",
        action="store_true",
        help="Increase scan depth in batches until the discovered URL count stops growing materially.",
    )
    parser.add_argument("--batch-size", type=int, default=100, help="Page increment per convergence round.")
    parser.add_argument(
        "--min-new-urls",
        type=int,
        default=2,
        help="Treat a round as stable when the number of newly discovered URLs is at or below this value.",
    )
    parser.add_argument(
        "--stable-rounds",
        type=int,
        default=2,
        help="Stop after this many consecutive stable rounds.",
    )
    parser.add_argument(
        "--checkpoint-pages",
        type=int,
        default=20,
        help="Persist progress every N successfully scanned pages during converged discovery.",
    )
    parser.add_argument(
        "--reset-progress",
        action="store_true",
        help="Ignore and overwrite any previous discovery progress state.",
    )
    parser.add_argument(
        "--target-article-count",
        type=int,
        help="Stop converged discovery early once this many article URLs have been discovered.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    ensure_directories()
    seed_urls = load_seed_urls(args.seed_urls)
    progress_path = DISCOVERY_PROGRESS_PATH

    if args.reset_progress and progress_path.exists():
        progress_path.unlink()

    resume = args.until_converged and not args.reset_progress
    existing_progress = load_discovery_progress(progress_path) if resume else None
    if existing_progress and not existing_progress.get("complete"):
        print(
            "Resuming discovery from "
            f"{existing_progress.get('pages_scanned', 0)} scanned pages and "
            f"{len(existing_progress.get('article_rows', []))} discovered URLs."
        )

    if args.until_converged:
        rows, summary = discover_site_urls_until_converged(
            seed_urls=seed_urls,
            timeout_seconds=args.timeout_seconds,
            delay_seconds=args.delay_seconds,
            batch_size=args.batch_size,
            max_pages=args.max_pages,
            min_new_urls=args.min_new_urls,
            stable_rounds=args.stable_rounds,
            checkpoint_pages=args.checkpoint_pages,
            resume=resume,
            progress_path=progress_path,
            target_article_count=args.target_article_count,
        )
    else:
        rows, summary = discover_site_urls(
            seed_urls=seed_urls,
            timeout_seconds=args.timeout_seconds,
            delay_seconds=args.delay_seconds,
            max_pages=args.max_pages,
        )

    write_jsonl(MANIFESTS_DIR / "discovered_urls.jsonl", rows)
    write_json(MANIFESTS_DIR / "discovery_summary.json", summary)

    print(f"Scanned {summary['pages_scanned']} pages and found {summary['article_url_count']} article URLs.")
    for category, count in summary["categories"].items():
        print(f"- {category}: {count}")
    if summary.get("mode") == "converged":
        print("Convergence rounds:")
        for round_summary in summary["rounds"]:
            print(
                f"- max_pages={round_summary['max_pages']}, "
                f"article_url_count={round_summary['article_url_count']}, "
                f"new_urls={round_summary['new_urls']}"
            )


if __name__ == "__main__":
    main()
