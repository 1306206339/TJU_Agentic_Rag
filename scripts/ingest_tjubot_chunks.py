from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.retrieval.chroma_store import ChromaStore
from app.retrieval.metadata import normalize_document


def load_chunks(path: Path) -> list[dict[str, object]]:
    return [normalize_document(json.loads(line)) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def main() -> None:
    chunks_path = Path("data/wiki_tjubot/chunks/chunks.jsonl")
    if not chunks_path.exists():
        raise SystemExit(f"Chunks file not found: {chunks_path}")

    documents = load_chunks(chunks_path)
    store = ChromaStore()
    store.upsert_documents(documents)
    print(f"Ingested {len(documents)} wiki chunks into Chroma.")


if __name__ == "__main__":
    main()
