from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.graph import build_graph, invoke_graph
from app.core.database import get_db
from app.core.models import TaskSession
from app.core.schemas import ConfirmRequest, HealthResponse, QueryRequest, QueryResponse

router = APIRouter()


def _persist_session_state(db: Session, payload: dict) -> None:
    row = db.execute(select(TaskSession).where(TaskSession.session_id == payload["session_id"])).scalar_one_or_none()
    snapshot = dict(payload)
    if row is None:
        row = TaskSession(session_id=payload["session_id"], user_id=payload["user_id"], state_snapshot=snapshot)
        db.add(row)
    else:
        row.user_id = payload["user_id"]
        row.state_snapshot = snapshot
    db.commit()


def _build_response(session_id: str, result: dict) -> QueryResponse:
    action = result.get("next_action", "answer")
    if action == "execute_tool":
        action = "tool"
    return QueryResponse(
        session_id=session_id,
        task_type=result.get("task_type", "unknown"),
        risk_level=result.get("risk_level", "low"),
        action=action,
        answer=result.get("final_answer", ""),
        evidence=result.get("evidence", []),
        trace=result.get("audit_payload", {}),
        tool_result=result.get("tool_result", {}) or {},
        awaiting_confirmation=result.get("awaiting_confirmation", False),
        confirmation_id=result.get("confirmation_id"),
        confirmation_preview=result.get("confirmation_preview"),
    )


@router.get("/healthz", response_model=HealthResponse, tags=["system"])
def healthcheck() -> HealthResponse:
    return HealthResponse()


@router.post("/query", response_model=QueryResponse, tags=["agent"])
def query_agent(payload: QueryRequest, db: Session = Depends(get_db)) -> QueryResponse:
    result = invoke_graph(
        {
            "query": payload.query,
            "original_query": payload.query,
            "session_id": payload.session_id,
            "user_id": payload.user.user_id,
            "role": payload.user.role,
            "department": payload.user.department,
            "confirmed_tool_call": False,
        },
        db=db,
    )
    _persist_session_state(db, result)
    return _build_response(payload.session_id, result)


@router.post("/confirm", response_model=QueryResponse, tags=["agent"])
def confirm_tool(payload: ConfirmRequest, db: Session = Depends(get_db)) -> QueryResponse:
    row = db.execute(select(TaskSession).where(TaskSession.session_id == payload.session_id)).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="session not found")

    state = dict(row.state_snapshot or {})
    if state.get("confirmation_id") != payload.confirmation_id:
        raise HTTPException(status_code=400, detail="invalid confirmation id")
    if not state.get("awaiting_confirmation"):
        raise HTTPException(status_code=400, detail="no pending confirmation")
    if state.get("user_id") != payload.user.user_id:
        raise HTTPException(status_code=403, detail="confirmation user mismatch")

    result = invoke_graph(
        {
            **state,
            "confirmed_tool_call": True,
            "awaiting_confirmation": False,
            "confirmation_preview": None,
            "confirmation_id": None,
        },
        db=db,
    )
    _persist_session_state(db, result)
    return _build_response(payload.session_id, result)


@router.get("/graph", tags=["agent"])
def graph_description(db: Session = Depends(get_db)) -> dict:
    graph = build_graph(db=db)
    graph_obj = graph.get_graph()
    return {"nodes": list(graph_obj.nodes), "edges": list(graph_obj.edges)}


@router.get("/debug", response_class=HTMLResponse, tags=["agent"])
def debug_console() -> str:
    html_path = Path(__file__).resolve().parent / "debug.html"
    return html_path.read_text(encoding="utf-8")


@router.get("/chat", response_class=HTMLResponse, tags=["agent"])
def chat_console() -> str:
    html_path = Path(__file__).resolve().parent / "chat.html"
    return html_path.read_text(encoding="utf-8")
