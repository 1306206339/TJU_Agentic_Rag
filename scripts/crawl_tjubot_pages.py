from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.tjubot_wiki_common import (
    MANIFESTS_DIR,
    RAW_DIR,
    canonicalize_url,
    ensure_directories,
    fetch_url,
    iter_jsonl,
    now_iso,
    slugify_url,
    write_json,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fetch raw TJU Bot wiki article pages.")
    parser.add_argument(
        "--manifest",
        type=Path,
        default=MANIFESTS_DIR / "discovered_urls.jsonl",
        help="Path to discovered article manifest.",
    )
    parser.add_argument("--timeout-seconds", type=float, default=15.0, help="HTTP timeout seconds.")
    parser.add_argument("--delay-seconds", type=float, default=0.5, help="Delay between requests.")
    parser.add_argument("--overwrite", action="store_true", help="Refetch pages even if raw HTML exists.")
    parser.add_argument(
        "--checkpoint-pages",
        type=int,
        default=20,
        help="Persist crawl_state.json every N processed URLs.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    ensure_directories()
    if not args.manifest.exists():
        raise SystemExit(f"Manifest not found: {args.manifest}")

    crawl_state_path = MANIFESTS_DIR / "crawl_state.json"
    if crawl_state_path.exists() and not args.overwrite:
        import json

        state: dict[str, dict[str, str | int]] = json.loads(crawl_state_path.read_text(encoding="utf-8"))
    else:
        state = {}

    processed_since_checkpoint = 0
    for row in iter_jsonl(args.manifest):
        url = canonicalize_url(row["url"])
        if not url:
            continue

        existing = state.get(url)
        if existing and existing.get("status") in {"ok", "cached"} and not args.overwrite:
            continue

        slug = slugify_url(url)
        raw_path = RAW_DIR / f"{slug}.html"
        if raw_path.exists() and not args.overwrite:
            state[url] = {
                "status": "cached",
                "raw_path": str(raw_path),
                "url": url,
            }
        else:
            try:
                result = fetch_url(url, timeout_seconds=args.timeout_seconds)
                raw_path.write_text(result.text, encoding="utf-8")
                state[url] = {
                    "status": "ok",
                    "url": url,
                    "final_url": result.url,
                    "status_code": result.status_code,
                    "raw_path": str(raw_path),
                    "crawl_time": result.fetched_at,
                }
            except Exception as exc:
                state[url] = {
                    "status": "fetch_error",
                    "url": url,
                    "error": str(exc),
                    "crawl_time": now_iso(),
                }

        processed_since_checkpoint += 1
        if processed_since_checkpoint >= args.checkpoint_pages:
            write_json(crawl_state_path, state)
            processed_since_checkpoint = 0
        if args.delay_seconds > 0:
            time.sleep(args.delay_seconds)

    write_json(crawl_state_path, state)
    ok_count = sum(1 for item in state.values() if item["status"] in {"ok", "cached"})
    error_count = sum(1 for item in state.values() if item["status"] == "fetch_error")
    print(f"Fetched {ok_count} pages; {error_count} pages failed.")


if __name__ == "__main__":
    main()
