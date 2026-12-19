from app.retrieval.metadata import build_chroma_metadata, normalize_document


def test_normalize_document_fills_core_metadata():
    document = normalize_document(
        {
            "id": "doc_001",
            "title": "卫津路校区自习室",
            "source": "wiki.tjubot.cn",
            "text": "卫津路校区教学楼和图书馆提供自习空间。",
            "doc_type": "wiki_article",
            "department": "campus",
            "metadata": {
                "category": "classrooms",
                "tags": ["卫津路校区", "自习室"],
                "author": "测试作者",
                "last_edited_at": "2022-09-08 22:58",
                "crawl_time": "2025-01-01T08:30:00+00:00",
            },
        }
    )

    assert document["language"] == "zh"
    assert document["access_level"] == "internal"
    assert document["allowed_roles"] == ["student", "staff"]
    assert document["allowed_departments"] == ["campus"]
    assert document["metadata"]["topic"] == "campus_facilities"
    assert document["metadata"]["subtopic"] == "classroom"
    assert "weijin" in document["metadata"]["campuses"]
    assert document["metadata"]["author"] == "测试作者"
    assert document["updated_at"] is not None


def test_build_chroma_metadata_flattens_filterable_fields():
    chroma_metadata = build_chroma_metadata(
        {
            "id": "doc_002",
            "title": "差旅制度",
            "source": "policy_center",
            "text": "正式制度。",
            "authority": 5,
            "department": "finance",
            "doc_type": "policy",
            "access_level": "internal",
            "allowed_roles": ["employee", "manager"],
            "allowed_departments": ["finance", "sales"],
            "metadata": {
                "topic": "travel",
                "subtopic": "hotel_reimbursement",
                "entity_names": ["差旅制度"],
            },
        }
    )

    assert chroma_metadata["authority_level"] == "very_high"
    assert chroma_metadata["access_level"] == "internal"
    assert chroma_metadata["topic"] == "travel"
    assert chroma_metadata["subtopic"] == "hotel_reimbursement"
    assert chroma_metadata["primary_campus"] == ""
    assert "employee" in chroma_metadata["allowed_roles_json"]
    assert "finance" in chroma_metadata["allowed_departments_json"]


def test_build_chroma_metadata_includes_primary_campus():
    chroma_metadata = build_chroma_metadata(
        {
            "id": "doc_003",
            "title": "北洋园自习室",
            "source": "wiki",
            "text": "北洋园校区自习室。",
            "metadata": {
                "campuses": ["peiyang", "weijin"],
                "category": "classrooms",
            },
        }
    )
    assert chroma_metadata["primary_campus"] == "peiyang"
