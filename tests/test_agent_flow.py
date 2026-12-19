from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.agent import graph
from app.api.routes import router
from app.core.config import get_settings
from app.core.database import Base, get_db
from app.memory.service import MemoryService
from app.retrieval.retriever import Retriever
from app.security.opa_client import OPAClient
from app.tools.create_repair_draft import CreateRepairDraftTool
from app.tools.read_doc import ReadDocTool

USER = {"user_id": "u1", "role": "student", "department": "campus"}
REQUEST = {"user": USER, "session_id": "shared", "query": "帮我生成报修草稿，宿舍空调坏了"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path}/test.db")
    Base.metadata.create_all(engine)

    def session():
        with Session(engine) as db:
            yield db

    settings = get_settings()
    monkeypatch.setattr(settings, "openai_api_key", None)
    monkeypatch.setattr(settings, "redis_url", None)
    monkeypatch.setattr(Retriever, "retrieve", lambda *args, **kwargs: [])
    monkeypatch.setattr(OPAClient, "evaluate", staticmethod(OPAClient._local_policy))
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = session
    with TestClient(app) as test_client:
        yield test_client
    engine.dispose()


def test_confirmation_resumes_exact_preview_once(client, monkeypatch):
    run = Mock(return_value={"status": "success", "title": "完成", "result_type": "draft"})
    monkeypatch.setattr(CreateRepairDraftTool, "run", run)
    preview = client.post("/query", json=REQUEST).json()
    assert preview["awaiting_confirmation"] and preview["trace"]["verification_status"] == "pending"
    run.assert_not_called()
    args = preview["trace"]["planner_decision"]["tool_arguments"]
    confirm = dict(session_id="shared", user=USER, confirmation_id=preview["confirmation_id"])
    other = dict(USER, user_id="u2")
    other_preview = client.post("/query", json=dict(REQUEST, user=other)).json()
    assert other_preview["confirmation_id"] != preview["confirmation_id"]
    assert client.post("/confirm", json=dict(confirm, user=other)).status_code == 400
    assert client.post("/confirm", json=dict(confirm, user=dict(USER, role="manager"))).status_code == 403
    monkeypatch.setattr(graph, "plan_next_action", lambda state: pytest.fail("replanned"))
    result = client.post("/confirm", json=confirm).json()
    assert result["trace"]["verification_status"] == "verified"
    assert not result["trace"]["active_task_memory"]
    assert not result["confirmation_id"]
    assert client.post("/confirm", json=confirm).status_code == 400
    run.assert_called_once_with(**args)


def test_error_is_not_verified(client, monkeypatch):
    monkeypatch.setattr(CreateRepairDraftTool, "run", Mock(return_value={"status": "error"}))
    preview = client.post("/query", json=REQUEST).json()
    result = client.post("/confirm", json={
        "user": USER, "session_id": "shared", "confirmation_id": preview["confirmation_id"],
    }).json()
    assert result["trace"]["verification_status"] == "failed"
    assert "失败" in result["answer"]


def test_rejection_has_auditable_answer(client, monkeypatch):
    monkeypatch.setattr(graph, "classify_task", lambda state: {"risk_level": "high", "task_type": "faq"})
    result = client.post("/query", json=REQUEST).json()
    assert result["action"] == "deny" and result["answer"]
    assert result["trace"]["allowed"] is False
    assert result["trace"]["verification_status"] == "denied"


def test_local_policy():
    policy = OPAClient._local_policy
    assert not policy({"tool_name": "unknown"})["allow"]
    assert not policy({"tool_name": "create_ticket_draft", "role": "employee"})["allow"]
    assert policy({"tool_name": "create_ticket_draft", "role": "manager"})["allow"]


def test_cache_isolation_and_outage():
    memory = MemoryService()
    memory._redis = Mock()
    memory._redis.get.side_effect = OSError()
    memory._redis.set.side_effect = OSError()
    assert memory._short_term_key("a:b", "c") != memory._short_term_key("a", "b:c")
    assert memory.load_short_term(user_id="u", session_id="s") == []
    memory.save_short_term(user_id="u", session_id="s", history=[])


@pytest.mark.parametrize("failed", ["store", "bm25"])
def test_retrieval_survives_one_failed_index_and_enforces_acl(failed):
    retriever = Retriever()
    row = dict(doc_id="1", title="title", source="wiki", snippet="snippet", score=1,
               metadata={"department": "finance", "metadata": {
                   "allowed_roles": ["manager"], "allowed_departments": ["sales"]}})
    retriever.store = Mock()
    retriever.bm25 = Mock()
    for name in ["store", "bm25"]:
        search = getattr(retriever, name).search
        if name == failed:
            search.side_effect = OSError()
        else:
            search.return_value = [row]
    assert retriever.retrieve(["q"], role="manager", department="sales")[0]["doc_id"] == "1"
    assert not retriever.retrieve(["q"], role="employee", department="sales")
    assert not retriever.retrieve(["q"], role="manager", department="campus")


def test_direct_read_respects_acl():
    tool = ReadDocTool()
    assert tool.run(doc_id="doc_travel_policy_2026", role="employee", department="finance")["text"]
    assert not tool.run(doc_id="doc_travel_policy_2026", role="student", department="campus")["text"]


def test_stale_preview_cannot_execute_new_action(client, monkeypatch):
    run = Mock()
    monkeypatch.setattr(CreateRepairDraftTool, "run", run)
    preview = client.post("/query", json=REQUEST).json()
    replacement = client.post("/query", json=REQUEST).json()
    assert replacement["confirmation_id"] != preview["confirmation_id"]
    result = client.post("/confirm", json={
        "user": USER, "session_id": "shared", "confirmation_id": preview["confirmation_id"],
    })
    assert result.status_code == 400
    run.assert_not_called()


def test_directory_miss_searches_documents_instead_of_creating_a_ticket(client):
    response = client.post("/query", json=dict(REQUEST, query="校医院怎么联系？")).json()
    assert response["action"] == "tool"
    assert response["trace"]["planner_decision"]["tool_name"] == "search_docs"
    assert response["tool_result"] == {"results": []}
    assert not response["awaiting_confirmation"]


def test_concurrent_confirmation_runs_once(client, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    entered, release = Event(), Event()

    def wait_for_retry(**kwargs):
        entered.set()
        assert release.wait(5)
        return {"status": "success", "result_type": "draft"}

    run = Mock(side_effect=wait_for_retry)
    monkeypatch.setattr(CreateRepairDraftTool, "run", run)
    preview = client.post("/query", json=REQUEST).json()
    payload = dict(session_id="shared", user=USER, confirmation_id=preview["confirmation_id"])
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(client.post, "/confirm", json=payload)
        try:
            assert entered.wait(5)
            assert client.post("/confirm", json=payload).status_code in {400, 409}
        finally:
            release.set()
        assert first.result().json()["trace"]["verification_status"] == "verified"
    run.assert_called_once()
