from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.database import Base
from app.memory.service import MemoryService


def test_memory_service_loads_long_term_turns_when_redis_unavailable():
    engine = create_engine("sqlite:///:memory:", future=True)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    Base.metadata.create_all(bind=engine)

    service = MemoryService()
    db = TestingSessionLocal()
    try:
        service.record_turn(
            db=db,
            state={
                "session_id": "s1",
                "user_id": "u1",
                "original_query": "北洋园图书馆今天开到几点",
                "resolved_query": "北洋园 图书馆 时间",
                "query": "北洋园 图书馆 时间",
                "final_answer": "北洋园图书馆开放到 22:00",
                "next_action": "tool",
                "query_analysis": {
                    "retrieval_intent": "time",
                    "entities": ["北洋园", "图书馆"],
                },
                "tool_name": "query_library_hours",
                "tool_arguments": {"campus": "北洋园"},
                "tool_result": {"summary": "查询到开放时间"},
            },
            source="query",
        )
        history, profile = service.load_context(db=db, session_id="s1", user_id="u1")
        assert len(history) == 1
        assert history[0]["resolved_query"] == "北洋园 图书馆 时间"
        assert "图书馆" in profile.get("top_entities", [])
        bundle = service.load_memory_bundle(db=db, session_id="s1", user_id="u1", query="电话呢")
        assert bundle["memory_context"]["preferred_campus"] == "北洋园"
        assert bundle["episodic_memories"]
    finally:
        db.close()


def test_memory_service_persists_active_task_memory():
    engine = create_engine("sqlite:///:memory:", future=True)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    Base.metadata.create_all(bind=engine)

    service = MemoryService()
    db = TestingSessionLocal()
    try:
        service.record_turn(
            db=db,
            state={
                "session_id": "s2",
                "user_id": "u2",
                "original_query": "帮我生成宿舍空调报修内容",
                "resolved_query": "宿舍 空调 报修",
                "query": "宿舍 空调 报修",
                "final_answer": "请确认是否执行 create_repair_draft",
                "next_action": "execute_tool",
                "awaiting_confirmation": True,
                "tool_name": "create_repair_draft",
                "query_analysis": {
                    "retrieval_intent": "process",
                    "entities": ["宿舍", "北洋园"],
                },
            },
            source="query",
        )
        active_task = service.load_active_task_memory(db=db, session_id="s2", user_id="u2")
        assert active_task["memory_key"] == "active_task"
        assert active_task["value_json"]["awaiting_confirmation"] is True
        assert active_task["value_json"]["tool_name"] == "create_repair_draft"
    finally:
        db.close()
