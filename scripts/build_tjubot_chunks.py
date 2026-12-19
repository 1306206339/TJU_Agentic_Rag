from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.retrieval.metadata import normalize_document
from scripts.tjubot_wiki_common import CHUNKS_DIR, PARSED_DIR, iter_jsonl, split_section_aware_chunks, write_jsonl


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build chunk-level JSONL from TJU Bot wiki articles.")
    parser.add_argument(
        "--articles",
        type=Path,
        default=PARSED_DIR / "articles.jsonl",
        help="Path to articles.jsonl.",
    )
    parser.add_argument("--max-chars", type=int, default=800, help="Maximum characters per chunk.")
    parser.add_argument("--overlap-chars", type=int, default=120, help="Chunk overlap characters.")
    return parser.parse_args()


def compute_freshness_days(last_edited_at: str | None) -> int:
    if not last_edited_at:
        return 9999
    try:
        parsed = datetime.fromisoformat(last_edited_at.replace("Z", "+00:00"))
        return max((datetime.now(UTC) - parsed.astimezone(UTC)).days, 0)
    except ValueError:
        return 9999


def main() -> None:
    args = parse_args()
    rows = iter_jsonl(args.articles)
    chunks: list[dict[str, object]] = []

    for article in rows:
        if article.get("status") != "ok":
            continue
        text = str(article.get("content_text", "")).strip()
        if not text:
            continue

        article_chunks = split_section_aware_chunks(
            text,
            max_chars=args.max_chars,
            overlap_chars=args.overlap_chars,
        )
        for index, section_chunk in enumerate(article_chunks):
            chunk = normalize_document(
                {
                    "id": f"{article['id']}_{index:03d}",
                    "title": article["title"],
                    "source": article["source"],
                    "text": section_chunk.text,
                    "authority": 3,
                    "freshness_days": compute_freshness_days(article.get("last_edited_at")),
                    "department": "campus",
                    "doc_type": "wiki_article",
                    "source_url": article["url"],
                    "images": [item["url"] for item in article.get("images", [])],
                    "updated_at": article.get("last_edited_at"),
                    "created_at": article.get("crawl_time"),
                    "metadata": {
                        "article_id": article["id"],
                        "category": article["category"],
                        "tags": article.get("tags", []),
                        "author": article.get("author"),
                        "last_edited_at": article.get("last_edited_at"),
                        "summary": article.get("summary", ""),
                        "crawl_time": article.get("crawl_time"),
                        "chunk_index": index,
                        "chunk_total": len(article_chunks),
                        "section_title": section_chunk.section_title,
                        "section_path": section_chunk.section_path,
                        "section_level": section_chunk.section_level,
                        "chunk_index_in_section": section_chunk.chunk_index_in_section,
                        "chunk_total_in_section": section_chunk.chunk_total_in_section,
                    },
                }
            )
            chunks.append(chunk)

    write_jsonl(CHUNKS_DIR / "chunks.jsonl", chunks)
    print(f"Wrote {len(chunks)} chunks to {CHUNKS_DIR / 'chunks.jsonl'}.")


if __name__ == "__main__":
    main()
