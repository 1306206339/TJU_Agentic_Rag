from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from urllib.parse import urlparse

from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.tjubot_wiki_common import (
    MANIFESTS_DIR,
    PARSED_DIR,
    clean_node_in_place,
    extract_author,
    extract_images,
    extract_last_edited_at,
    extract_out_links,
    extract_summary,
    extract_tags,
    extract_title,
    hash_text,
    normalize_whitespace,
    pick_main_content_node,
    render_markdown_from_node,
    slugify_url,
    write_jsonl,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Parse crawled TJU Bot wiki HTML into articles.jsonl.")
    parser.add_argument(
        "--crawl-state",
        type=Path,
        default=MANIFESTS_DIR / "crawl_state.json",
        help="Path to crawl_state.json.",
    )
    return parser.parse_args()


def build_article_record(url: str, raw_path: Path, crawl_time: str) -> dict[str, object]:
    html = raw_path.read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "html.parser")
    title = extract_title(soup)
    summary = extract_summary(soup)
    author = extract_author(soup)
    last_edited_at = extract_last_edited_at(soup)
    tags = extract_tags(soup)

    main_node = pick_main_content_node(soup)
    clean_node_in_place(main_node)
    content_markdown = render_markdown_from_node(main_node)
    content_text = normalize_whitespace(main_node.get_text("\n", strip=True))
    images = extract_images(main_node, url)
    out_links = extract_out_links(main_node, url)

    path_parts = [part for part in urlparse(url).path.split("/") if part]
    category = path_parts[0] if path_parts else "root"
    status = "ok" if content_text else "empty"
    return {
        "id": f"wiki_tjubot_{slugify_url(url)}",
        "url": url,
        "title": title,
        "source": "wiki.tjubot.cn",
        "category": category,
        "author": author,
        "last_edited_at": last_edited_at,
        "tags": tags,
        "summary": summary,
        "content_markdown": content_markdown,
        "content_text": content_text,
        "images": images,
        "out_links": out_links,
        "crawl_time": crawl_time,
        "content_hash": hash_text(content_text),
        "status": status,
    }


def main() -> None:
    args = parse_args()
    crawl_state = json.loads(args.crawl_state.read_text(encoding="utf-8"))
    rows: list[dict[str, object]] = []
    seen_hashes: set[str] = set()

    for url, state in crawl_state.items():
        if state.get("status") not in {"ok", "cached"}:
            rows.append(
                {
                    "id": f"wiki_tjubot_{slugify_url(url)}",
                    "url": url,
                    "title": "",
                    "source": "wiki.tjubot.cn",
                    "category": "unknown",
                    "author": None,
                    "last_edited_at": None,
                    "tags": [],
                    "summary": "",
                    "content_markdown": "",
                    "content_text": "",
                    "images": [],
                    "out_links": [],
                    "crawl_time": str(state.get("crawl_time", "")),
                    "content_hash": "",
                    "status": "fetch_error",
                }
            )
            continue

        raw_path = Path(str(state["raw_path"]))
        try:
            row = build_article_record(url, raw_path, str(state.get("crawl_time", "")))
            if row["content_hash"] and row["content_hash"] in seen_hashes:
                row["status"] = "duplicate"
            elif row["content_hash"]:
                seen_hashes.add(str(row["content_hash"]))
        except Exception:
            row = {
                "id": f"wiki_tjubot_{slugify_url(url)}",
                "url": url,
                "title": "",
                "source": "wiki.tjubot.cn",
                "category": "unknown",
                "author": None,
                "last_edited_at": None,
                "tags": [],
                "summary": "",
                "content_markdown": "",
                "content_text": "",
                "images": [],
                "out_links": [],
                "crawl_time": str(state.get("crawl_time", "")),
                "content_hash": "",
                "status": "parse_error",
            }
        rows.append(row)

    write_jsonl(PARSED_DIR / "articles.jsonl", rows)
    print(f"Wrote {len(rows)} article records to {PARSED_DIR / 'articles.jsonl'}.")


if __name__ == "__main__":
    main()
