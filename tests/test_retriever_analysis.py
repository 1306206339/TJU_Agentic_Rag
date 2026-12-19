from app.retrieval.retriever import Retriever


def test_retriever_applies_filters_and_boost_terms():
    retriever = Retriever()
    candidates = [
        {
            "doc_id": "a",
            "title": "北洋园自习室地点",
            "snippet": "北洋园校区自习室位置说明",
            "source": "wiki",
            "score": 0.4,
            "metadata": {
                "department": "campus",
                "doc_type": "wiki_article",
                "metadata": {
                    "campuses": ["peiyang"],
                    "topic": "campus_facilities",
                    "category": "classrooms",
                },
            },
        },
        {
            "doc_id": "b",
            "title": "卫津路图书馆",
            "snippet": "卫津路图书馆介绍",
            "source": "wiki",
            "score": 0.8,
            "metadata": {
                "department": "campus",
                "doc_type": "wiki_article",
                "metadata": {
                    "campuses": ["weijin"],
                    "topic": "campus_resources",
                    "category": "library",
                },
            },
        },
    ]

    filtered = [
        item
        for item in candidates
        if retriever._matches_filters(
            item,
            department="campus",
            filters={"campus": "北洋园", "topic": "campus_facilities", "category": "classrooms"},
        )
    ]
    boosted = [
        retriever._apply_boosts(
            item,
            boost_terms=["地点", "位置"],
            retrieval_intent="location",
            template=retriever._resolve_template("location"),
        )
        for item in filtered
    ]

    assert [item["doc_id"] for item in filtered] == ["a"]
    assert boosted[0]["score"] > filtered[0]["score"]


def test_retriever_resolves_location_template():
    retriever = Retriever()
    template = retriever._resolve_template("location")
    assert template.sparse_weight > template.dense_weight
    assert template.max_queries == 4


def test_retriever_applies_time_template_bonus():
    retriever = Retriever()
    item = {
        "doc_id": "notice_1",
        "title": "选课通知",
        "snippet": "最新选课安排",
        "score": 0.4,
        "freshness_days": 10,
        "metadata": {
            "is_official": True,
            "metadata": {"category": "courses"},
        },
    }
    boosted = retriever._apply_boosts(
        item,
        boost_terms=["通知"],
        retrieval_intent="time",
        template=retriever._resolve_template("time"),
    )
    assert boosted["score"] > item["score"]


def test_retriever_merges_dense_and_sparse_with_rrf():
    retriever = Retriever()
    template = retriever._resolve_template("default")

    dense_rows = [
        {
            "doc_id": "shared",
            "title": "共享文档",
            "snippet": "dense 命中",
            "source": "wiki",
            "score": 0.91,
            "authority": 3,
            "freshness_days": 10,
            "metadata": {"department": "campus"},
        },
        {
            "doc_id": "dense_only",
            "title": "仅 dense",
            "snippet": "dense only",
            "source": "wiki",
            "score": 0.89,
            "authority": 3,
            "freshness_days": 10,
            "metadata": {"department": "campus"},
        },
    ]
    sparse_rows = [
        {
            "doc_id": "shared",
            "title": "共享文档",
            "snippet": "bm25 命中",
            "source": "wiki",
            "score": 0.88,
            "authority": 3,
            "freshness_days": 10,
            "metadata": {"department": "campus"},
        },
        {
            "doc_id": "sparse_only",
            "title": "仅 sparse",
            "snippet": "bm25 only",
            "source": "wiki",
            "score": 0.86,
            "authority": 3,
            "freshness_days": 10,
            "metadata": {"department": "campus"},
        },
    ]

    merged = retriever._merge_hybrid_results("测试 query", dense_rows, sparse_rows, template=template)
    ranked = sorted(merged, key=lambda item: item["score"], reverse=True)

    assert ranked[0]["doc_id"] == "shared"
    assert ranked[0]["metadata"]["retrieval_fusion"] == "rrf"
    assert ranked[0]["metadata"]["rrf_sources"] == ["bm25", "dense_ann"]


def test_retriever_relaxes_filters_when_no_candidates_match():
    retriever = Retriever()
    candidates = [
        {
            "doc_id": "canteen_1",
            "title": "北洋园校区食堂",
            "snippet": "北洋园校区食堂介绍",
            "source": "wiki",
            "score": 0.4,
            "metadata": {
                "department": "campus",
                "doc_type": "wiki_article",
                "metadata": {
                    "campuses": ["peiyang"],
                    "topic": "campus_life",
                    "category": "canteen",
                },
            },
        },
    ]

    filtered = retriever._filter_with_fallback(
        candidates,
        department="campus",
        filters={"campus": "北洋园", "topic": "broken_topic", "category": "broken_category"},
        retrieval_intent="overview",
    )

    assert [item["doc_id"] for item in filtered] == ["canteen_1"]


def test_compare_filter_relaxation_drops_topic_constraints():
    retriever = Retriever()
    relaxed = retriever._relaxed_filters(
        {"topic": "graduate_affairs", "category": "postgraduate"},
        retrieval_intent="compare",
    )

    assert {} in relaxed


def test_location_boosts_exact_entity_titles():
    retriever = Retriever()
    item = {
        "doc_id": "library_1",
        "title": "北洋园校区郑东图书馆",
        "snippet": "郑东图书馆简介",
        "score": 0.4,
        "metadata": {
            "primary_campus": "peiyang",
            "metadata": {
                "category": "library",
                "entity_names": ["郑东图书馆"],
            },
        },
    }
    boosted = retriever._apply_boosts(
        item,
        boost_terms=["郑东图书馆", "地点"],
        retrieval_intent="location",
        template=retriever._resolve_template("location"),
    )

    assert boosted["score"] > item["score"]


def test_query_specific_adjustments_boost_year_and_penalize_wrong_entity():
    retriever = Retriever()
    boosted = retriever._apply_query_specific_adjustments(
        0.4,
        query_text="2025 级新生体检复查怎么安排？",
        title="2024 级新生报到流程",
        snippet="报到流程安排",
    )
    assert boosted < 0.4


def test_process_article_merge_combines_same_article_chunks():
    retriever = Retriever()
    rows = [
        {
            "doc_id": "article_a_000",
            "title": "图书馆阅览座位预约服务",
            "snippet": "概述与分布",
            "score": 0.3,
            "metadata": {"article_id": "article_a"},
        },
        {
            "doc_id": "article_a_001",
            "title": "图书馆阅览座位预约服务",
            "snippet": "服务入口与操作步骤",
            "score": 0.29,
            "metadata": {"article_id": "article_a", "section_title": "入口"},
        },
        {
            "doc_id": "article_b_000",
            "title": "其他页面",
            "snippet": "说明",
            "score": 0.28,
            "metadata": {"article_id": "article_b"},
        },
    ]

    merged = retriever._merge_article_chunks(rows, query_text="图书馆阅览座位怎么预约？")
    assert len(merged) == 2
    top = sorted(merged, key=lambda item: item["score"], reverse=True)[0]
    assert top["metadata"]["article_chunk_count"] == 2
    assert top["doc_id"] == "article_a_001"


def test_section_title_contributes_to_boosts():
    retriever = Retriever()
    item = {
        "doc_id": "service_1",
        "title": "图书馆阅览座位预约服务",
        "snippet": "请查看说明",
        "score": 0.35,
        "metadata": {
            "section_title": "预约入口",
            "metadata": {"entity_names": []},
        },
    }
    boosted = retriever._apply_boosts(
        item,
        boost_terms=["预约", "入口"],
        retrieval_intent="process",
        template=retriever._resolve_template("process"),
        query_text="图书馆阅览座位怎么预约？",
    )
    assert boosted["score"] > item["score"]


def test_contact_intent_boosts_contact_sections():
    retriever = Retriever()
    item = {
        "doc_id": "hospital_1",
        "title": "校医院",
        "snippet": "请查看校医院联系方式",
        "score": 0.3,
        "metadata": {
            "section_title": "联系方式",
            "metadata": {"entity_names": ["校医院"]},
        },
    }
    boosted = retriever._apply_boosts(
        item,
        boost_terms=["联系方式", "电话"],
        retrieval_intent="contact",
        template=retriever._resolve_template("default"),
        query_text="校医院怎么联系？",
    )
    assert boosted["score"] > item["score"]


def test_policy_intent_boosts_management_rule_pages():
    retriever = Retriever()
    item = {
        "doc_id": "policy_1",
        "title": "本科生选课管理办法",
        "snippet": "本办法规定了本科生选课的基本规则",
        "score": 0.3,
        "metadata": {"metadata": {"entity_names": ["本科生选课管理办法"]}},
    }
    boosted = retriever._apply_boosts(
        item,
        boost_terms=["管理办法", "规定"],
        retrieval_intent="policy",
        template=retriever._resolve_template("default"),
        query_text="本科生选课管理办法主要规定了什么？",
    )
    assert boosted["score"] > item["score"]


def test_compare_queries_expand_into_entity_subqueries():
    retriever = Retriever()
    expanded = retriever._expand_compare_queries(["保研和转专业有什么区别？"])
    assert any("保研" == item or "推免" == item for item in expanded)


def test_comparison_preserves_both_sides_and_original():
    query = "请对比一下保研与转专业的区别"
    expanded = Retriever()._expand_compare_queries([query])
    assert expanded[0] == query
    assert {"保研", "转专业"} <= set(expanded)
