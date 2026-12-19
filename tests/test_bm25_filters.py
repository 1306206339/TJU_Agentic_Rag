from app.retrieval.bm25_index import HybridBm25Index


def test_bm25_filter_documents_by_metadata():
    index = HybridBm25Index()
    index.documents = [
        {
            "id": "a",
            "text": "北洋园自习室位置",
            "doc_type": "wiki_article",
            "metadata": {"campuses": ["peiyang"], "topic": "campus_facilities", "category": "classrooms"},
        },
        {
            "id": "b",
            "text": "卫津路图书馆开放时间",
            "doc_type": "wiki_article",
            "metadata": {"campuses": ["weijin"], "topic": "campus_resources", "category": "library"},
        },
    ]

    filtered = index._filter_documents({"campus": "北洋园", "topic": "campus_facilities", "category": "classrooms"})
    assert [doc["id"] for doc in filtered] == ["a"]
