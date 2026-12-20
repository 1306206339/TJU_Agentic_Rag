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
