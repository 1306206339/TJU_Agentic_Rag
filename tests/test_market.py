from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from unittest.mock import Mock

import pytest
from docx import Document
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import Base, get_db
from app.core.models import AuditLog, ConversationTurn, TaskSession
from app.market.routes import router

CREDENTIALS = {"name": "student", "password": "demo-password"}
BODY = "TCP握手要经过三个步骤。"
BUY = {"price": 30, "version": 1}


@pytest.fixture
def market(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/shop.db")
    Base.metadata.create_all(engine)

    def db():
        with Session(engine, autoflush=False) as session:
            yield session

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = db
    with TestClient(app) as client:
        yield client, engine
    engine.dispose()


def register(client, name):
    r = client.post("/market/register", json={**CREDENTIALS, "name": name})
    assert r.status_code == 201, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}


def upload(client, seller, price=30, filename="a.md", content=BODY, ai=False):
    return client.post(
        "/market/packs",
        headers=seller,
        data={"title": "课程笔记", "description": "专业课", "price": price, "ai": ai},
        files={"file": (filename, content)},
    )


def catalog(client, member):
    return client.get("/market/catalog", headers=member).json()


def publish(client, seller, price=30):
    pid = upload(client, seller, price).json()["id"]
    path = "/market/packs/" + pid
    assert client.put(
        path + "/listing", json={"listed": True, "version": 1}, headers=seller
    ).is_success
    return path, pid


def test_market_auth(market):
    c, _ = market
    assert c.get("/market/catalog").status_code in {401, 403}
    headers = register(c, "student")
    assert c.post("/market/register", json=CREDENTIALS).status_code == 409
    assert (
        c.post("/market/login", json={**CREDENTIALS, "password": "wrong-pass"}).status_code == 401
    )
    assert c.post("/market/logout", headers=headers).is_success
    assert c.get("/market/catalog", headers=headers).status_code == 401
    assert c.post("/market/login", json=CREDENTIALS).json()["token"]


def test_license_and_version(market):
    c, engine = market
    seller, buyer = register(c, "seller"), register(c, "buyer")
    pid = upload(c, seller).json()["id"]
    path = "/market/packs/" + pid
    assert not catalog(c, buyer)["packs"]
    assert c.post(path + "/buy", headers=buyer, json=BUY).status_code == 409
    listing = {"listed": True, "version": 1}
    assert c.put(path + "/listing", headers=buyer, json=listing).status_code == 403
    assert c.put(path + "/listing", headers=seller, json=listing).is_success
    assert BODY not in str(catalog(c, buyer))
    query = {"query": "TCP", "hits": [{"pack_id": pid, "version": 1, "index": 0}]}
    assert c.post("/market/ask", headers=buyer, json=query).status_code == 403
    assert c.get(path, headers=buyer).status_code == 403
    assert c.post(path + "/buy", headers=seller, json=BUY).status_code == 409
    assert c.post(path + "/buy", headers=buyer, json=dict(BUY, price=0)).status_code == 409
    assert c.post(path + "/buy", headers=buyer, json=BUY).is_success
    assert c.get(path, headers=buyer).json()["facts"][0]["text"] == BODY
    assert BODY in c.post("/market/ask", headers=buyer, json=query).json()["answer"]
    assert not c.post("/market/ask", headers=buyer, json=dict(query, hits=[])).json()["evidence"]
    assert c.put(
        path, headers=seller, data={"version": 1}, files={"file": ("v2.txt", "新版资料")}
    ).is_success
    assert not catalog(c, buyer)["packs"][0]["listed"]
    assert c.get(path, headers=buyer).json()["version"] == 2
    assert c.post("/market/ask", headers=buyer, json=query).status_code == 409
    with Session(engine) as db:
        for table in [AuditLog, ConversationTurn, TaskSession]:
            assert db.scalar(select(table)) is None


def test_purchase_concurrency_and_insufficient_balance(market):
    c, _ = market
    seller, buyer = register(c, "seller"), register(c, "buyer")
    path, _ = publish(c, seller)
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(
            pool.map(lambda _: c.post(path + "/buy", headers=buyer, json=BUY).status_code, range(2))
        )
    assert sorted(statuses) == [200, 409]
    expensive, _ = publish(c, seller, 80)
    assert c.post(expensive + "/buy", headers=buyer, json=dict(BUY, price=80)).status_code == 409
    assert c.get(expensive, headers=buyer).status_code == 403
    assert catalog(c, seller)["me"]["credits"] == 130
    assert catalog(c, buyer)["me"]["credits"] == 70
    assert len(catalog(c, buyer)["orders"]) == 1


def test_parsing_and_ai_source_checks(market, monkeypatch):
    c, _ = market
    seller = register(c, "seller")
    assert upload(c, seller, filename="x.exe").status_code == 415
    assert upload(c, seller, content=" ").status_code == 422
    assert upload(c, seller, filename="x.pdf").status_code == 422
    assert upload(c, seller, content="a" * 40001).status_code == 413
    doc = Document()
    doc.add_paragraph(BODY)
    data = BytesIO()
    doc.save(data)
    assert upload(c, seller, filename="复习.docx", content=data.getvalue()).status_code == 201
    assert upload(c, seller, ai=True).status_code == 503
    monkeypatch.setattr(get_settings(), "openai_api_key", "demo")
    model = Mock()
    monkeypatch.setattr("app.market.extract.httpx.Client", lambda **kw: model)
    model.__enter__ = Mock(return_value=model)
    model.__exit__ = Mock(return_value=False)
    content = '{"facts":[{"index":0,"topic":"TCP","quote":"虚构内容"}]}'
    response = model.post.return_value
    response.json.return_value = {"choices": [{"message": {"content": content}}]}
    assert upload(c, seller, ai=True).status_code == 502
    response.json.return_value = {
        "choices": [{"message": {"content": content.replace("虚构内容", "三个步骤")}}]
    }
    assert upload(c, seller, ai=True).json()["count"] == 1


def test_discard_only_unsold_unlisted_packs(market):
    c, _ = market
    author, buyer = register(c, "author"), register(c, "buyer")
    path, _ = publish(c, author)
    assert c.delete(path + "?version=1", headers=author).status_code == 409
    assert c.post(path + "/buy", headers=buyer, json=BUY).is_success
    c.put(path + "/listing", headers=author, json={"listed": False, "version": 1})
    assert c.delete(path + "?version=1", headers=author).status_code == 409
    draft = upload(c, author).json()["id"]
    url = f"/market/packs/{draft}?version=1"
    assert c.delete(url, headers=buyer).status_code == 403
    assert c.delete(url, headers=author).is_success
    assert c.get("/market/packs/" + draft, headers=author).status_code == 404


def test_multi_pack_ai_uses_authorized_sources(market, monkeypatch):
    c, _ = market
    author = register(c, "author")
    hits = [
        {"pack_id": upload(c, author, content=text).json()["id"], "version": 1, "index": 0}
        for text in ["可靠传输", "拥塞控制"]
    ]
    assert len(c.post("/market/ask", headers=author, json={"hits": hits}).json()["evidence"]) == 2
    monkeypatch.setattr(get_settings(), "openai_api_key", "test")
    monkeypatch.setattr(
        "app.agent.answering.OpenAIAnswerGenerator.generate",
        lambda self, **kwargs: '{"answer":"可靠传输和拥塞控制","used_evidence_ids":["M1","M2"]}',
    )
    data = c.post(
        "/market/ask", headers=author, json={"query": "TCP", "ai": True, "hits": hits}
    ).json()
    assert "M1" in data["answer"] and "M2" in data["answer"]


def test_categories_buyer_review_and_anonymous_display(market):
    client, _ = market
    seller = register(client, "seller")
    buyer = register(client, "buyer")
    other = register(client, "other")
    data = {"category": "考试复习", "price": 30, "title": "复习", "description": "资料"}
    pid = client.post(
        "/market/packs", headers=seller, data=data, files={"file": ("note.txt", BODY)}
    ).json()["id"]
    path = "/market/packs/" + pid
    assert client.get(path + "/reviews", headers=buyer).status_code == 403
    client.put(path + "/listing", headers=seller, json={"version": 1, "listed": True})
    assert catalog(client, buyer)["packs"][0]["category"] == "考试复习"
    payload = {"stars": 4, "comment": "很实用", "version": 1}
    for member in [seller, buyer]:
        assert client.put(path + "/review", headers=member, json=payload).status_code == 403
    assert client.post(path + "/buy", headers=buyer, json=BUY).is_success
    assert (
        client.put(path + "/review", headers=buyer, json=dict(payload, stars=6)).status_code == 422
    )
    assert (
        client.put(path + "/review", headers=buyer, json=dict(payload, version=2)).status_code
        == 409
    )
    for n in (3, 4):
        assert client.put(path + "/review", headers=buyer, json=dict(payload, stars=n)).is_success
    assert client.get(path + "/reviews", headers=other).json() == [payload]
    public = catalog(client, other)["packs"][0]
    assert (public["reviews"], public["rating"], public["my_review"]) == (1, 4, None)
    assert catalog(client, buyer)["packs"][0]["my_review"]["comment"] == "很实用"


def test_market_source_planner_and_licenses(market, monkeypatch):
    client, engine = market
    seller = register(client, "author")
    buyer = register(client, "reader")
    path, pid = publish(client, seller)
    private = upload(client, buyer, content="图书馆笔记").json()["id"]
    hits = [{"pack_id": pack, "version": 1, "index": 0} for pack in [pid, private]]

    def ask(mode, query="北洋园图书馆开放时间", items=hits):
        return client.post(
            "/market/ask", headers=buyer, json={"mode": mode, "query": query, "hits": items}
        )

    assert ask("auto").status_code == 403
    assert ask("both").status_code == 403
    assert ask("campus", "").status_code == 422
    assert ask("unsupported").status_code == 422
    client.post(path + "/buy", headers=buyer, json=BUY)
    monkeypatch.setattr(get_settings(), "enable_llm_intent_recognition", True)
    monkeypatch.setattr(
        "app.retrieval.llm_intent.OpenAIIntentAnalyzer.analyze",
        lambda *args, **kwargs: pytest.fail("unexpected remote analysis"),
    )
    assert ask("auto", "TCP原理").json()["route"] == "memory"
    assert ask("auto", items=[]).json()["route"] == "campus"
    for mode in ("auto", "both"):
        response = ask(mode).json()
        assert response["route"] == "both"
        assert [e["kind"] for e in response["evidence"]] == ["purchased", "campus", "private"]
        assert "[C1]" in response["answer"] and "[M1]" in response["answer"]
    campus = ask("campus").json()
    assert BODY not in str(campus) and len(campus["evidence"]) == 1
    assert len(ask("memory", "").json()["evidence"]) == 2
    with Session(engine) as db:
        for table in [AuditLog, ConversationTurn, TaskSession]:
            assert db.scalar(select(table)) is None


def test_campus_search_excludes_nonpublic_docs(market, monkeypatch):
    client, _ = market
    reader = register(client, "reader")

    def search(self, *args, **kwargs):
        assert kwargs["role"] == "public" and kwargs["department"] is None
        return [
            {
                "doc_id": level,
                "title": "报到指南",
                "source": "wiki",
                "snippet": level,
                "score": 0.8,
                "metadata": {"access_level": level},
            }
            for level in ["internal", "public"]
        ]

    monkeypatch.setattr("app.planner.market.Retriever.retrieve", search)
    response = client.post(
        "/market/ask", headers=reader, json={"query": "新生报到流程", "mode": "campus"}
    ).json()
    assert len(response["evidence"]) == 1
    assert "public" in response["answer"] and "internal" not in str(response)


def test_browser_assets_whitelist(market):
    c, _ = market
    assert c.get("/market/semantic/worker.js").is_success
    assert c.get("/market/semantic/unknown.json").status_code == 404


def test_preview_requires_author_opt_in_and_is_version_bound(market):
    c, _ = market
    seller, reader = register(c, "writer"), register(c, "reader")
    pid = upload(c, seller).json()["id"]
    path = "/market/packs/" + pid

    def listing(member, sample="", version=1, listed=True):
        return c.put(
            path + "/listing",
            headers=member,
            json={"sample": sample, "version": version, "listed": listed},
        )

    assert listing(reader, "TCP").status_code == 403
    assert listing(seller, "不在原文").status_code == 422
    assert listing(seller, BODY).status_code == 422
    assert not catalog(c, reader)["packs"]
    assert listing(seller, "TCP").is_success
    assert catalog(c, reader)["packs"][0]["sample"] == "TCP"
    assert BODY not in str(catalog(c, reader))
    assert c.get(path, headers=reader).status_code == 403
    assert listing(seller, listed=False).is_success
    assert listing(seller).is_success
    assert catalog(c, reader)["packs"][0]["sample"] is None
    assert listing(seller, "TCP").is_success
    assert c.put(
        path, headers=seller, data={"version": 1}, files={"file": ("n.txt", "第二版未公开的资料")}
    ).is_success
    assert listing(seller, version=2).is_success
    assert catalog(c, reader)["packs"][0]["sample"] is None


def test_edit_unlisted_details_keeps_previous_order_and_catches_stale_price(market):
    c, _ = market
    seller, reader, newcomer = register(c, "seller"), register(c, "reader"), register(c, "newcomer")
    path, _ = publish(c, seller)
    details = {
        "version": 1,
        "title": "新版标题",
        "price": 40,
        "description": "介绍",
        "category": "考试复习",
    }

    def change(member=seller):
        return c.put(path + "/details", headers=member, json=details)

    assert change().status_code == 409
    assert c.post(path + "/buy", headers=reader, json=BUY).is_success
    c.put(path + "/listing", headers=seller, json={"version": 1, "listed": False})
    assert change(reader).status_code == 403
    assert change().is_success
    assert catalog(c, reader)["orders"][0]["amount"] == 30
    assert c.get(path, headers=reader).json()["facts"][0]["text"] == BODY
    c.put(path + "/listing", headers=seller, json={"version": 1, "listed": True})
    pack = catalog(c, newcomer)["packs"][0]
    assert (pack["title"], pack["category"], pack["price"], pack["version"]) == (
        "新版标题",
        "考试复习",
        40,
        1,
    )
    assert c.post(path + "/buy", headers=newcomer, json=BUY).status_code == 409
    assert catalog(c, newcomer)["me"]["credits"] == 100


def test_moderation_and_seller_stats(market, monkeypatch):
    c, _ = market
    admin, seller, buyer = [register(c, name) for name in ("moderator", "seller", "buyer")]
    uid = catalog(c, admin)["me"]["id"]
    monkeypatch.setattr(get_settings(), "market_admin_id", uid)
    path, pid = publish(c, seller)
    assert c.get("/market/admin", headers=buyer).status_code == 403
    assert c.put(path + "/report", headers=buyer, json={"reason": "内容有误"}).is_success
    assert c.post(path + "/buy", headers=buyer, json=BUY).is_success
    assert catalog(c, seller)["packs"][0]["sold"] == 1
    data = c.get("/market/admin", headers=admin).json()
    assert data["credits"] == 30 and data["orders"] == 1
    assert "password" not in str(data) and BODY not in str(data)
    assert data["packs"][0]["flags"] == ["内容有误"]
    check = f"/market/admin/packs/{pid}?version=1"

    def decide(url, blocked=True, headers=admin):
        return c.put(url, headers=headers, json={"blocked": blocked})

    assert decide(check, headers=seller).status_code == 403
    assert decide(check).is_success
    assert not catalog(c, seller)["packs"][0]["listed"]
    assert c.get(path, headers=buyer).is_success
    listing = {"listed": True, "version": 1}
    assert c.put(path + "/listing", headers=seller, json=listing).status_code == 409
    assert decide(check, False).is_success
    assert c.put(path + "/listing", headers=seller, json=listing).is_success
    assert c.get("/market/admin", headers=admin).json()["packs"][0]["flags"] == []
    member = "/market/admin/members/"
    assert decide(member + uid).status_code == 409
    url = member + catalog(c, buyer)["me"]["id"]
    assert decide(url).is_success
    assert c.get("/market/catalog", headers=buyer).status_code == 401
    credentials = {**CREDENTIALS, "name": "buyer"}
    assert c.post("/market/login", json=credentials).status_code == 403
    assert decide(url, False).is_success
    assert c.post("/market/login", json=credentials).is_success


def test_one_retry_and_bad_citation(market, monkeypatch):
    c, _ = market
    user = register(c, "reader")
    search = Mock(
        side_effect=[
            [],
            [{"doc_id": "C1", "snippet": "东门", "title": "地点", "source": "查询", "score": 1}],
        ]
    )
    monkeypatch.setattr("app.planner.market.campus_evidence", search)
    monkeypatch.setattr(get_settings(), "openai_api_key", "test")
    monkeypatch.setattr("app.market.routes.build_answer", lambda _: "错引 [C8] 参考证据：")
    response = c.post(
        "/market/ask", headers=user, json={"query": "请问饭堂？", "mode": "campus", "ai": True}
    ).json()
    assert search.call_count == 2 and search.call_args.args == ("食堂",)
    assert response["answer"] == "[C1] 东门"
    assert "引用异常" in response["steps"][-1]
