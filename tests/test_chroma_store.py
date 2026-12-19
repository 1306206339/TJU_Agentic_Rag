from app.retrieval.chroma_store import ChromaStore


class StubCollection:
    def __init__(self) -> None:
        self.calls = []

    def upsert(self, **kwargs):
        self.calls.append(kwargs)


def test_upsert_documents_batches_by_client_limit():
    store = ChromaStore.__new__(ChromaStore)
    store.client = type("Client", (), {"get_max_batch_size": lambda self: 2})()
    store.embedder = type(
        "Embedder",
        (),
        {"embed_documents": lambda self, texts: [[float(len(text))] for text in texts]},
    )()
    collection = StubCollection()
    store.get_collection = lambda: collection

    docs = [
        {"id": "a", "title": "A", "text": "one", "source": "wiki"},
        {"id": "b", "title": "B", "text": "two", "source": "wiki"},
        {"id": "c", "title": "C", "text": "three", "source": "wiki"},
    ]
    store.upsert_documents(docs)

    assert len(collection.calls) == 2
    assert collection.calls[0]["ids"] == ["a", "b"]
    assert collection.calls[1]["ids"] == ["c"]
