from app.retrieval.demo_corpus import DEMO_DOCUMENTS
from app.retrieval.chroma_store import ChromaStore


def main() -> None:
    store = ChromaStore()
    store.upsert_documents(DEMO_DOCUMENTS)
    print(f"Seeded {len(DEMO_DOCUMENTS)} demo documents into Chroma.")


if __name__ == "__main__":
    main()
