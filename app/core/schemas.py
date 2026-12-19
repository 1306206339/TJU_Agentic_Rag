from typing import Any, Literal

from pydantic import BaseModel, Field


class UserContext(BaseModel):
    user_id: str
    role: str = "employee"
    department: str | None = None
    groups: list[str] = Field(default_factory=list)


class QueryRequest(BaseModel):
    query: str
    session_id: str
    user: UserContext
    metadata: dict[str, Any] = Field(default_factory=dict)


class EvidenceItem(BaseModel):
    doc_id: str
    title: str
    snippet: str
    source: str
    score: float
    authority: int = 1
    freshness_days: int = 9999
    metadata: dict[str, Any] = Field(default_factory=dict)


class QueryResponse(BaseModel):
    session_id: str
    task_type: str
    risk_level: str
    action: Literal["answer", "clarify", "tool", "deny"]
    answer: str
    evidence: list[EvidenceItem] = Field(default_factory=list)
    trace: dict[str, Any] = Field(default_factory=dict)
    tool_result: dict[str, Any] = Field(default_factory=dict)
    awaiting_confirmation: bool = False
    confirmation_id: str | None = None
    confirmation_preview: str | None = None


class ConfirmRequest(BaseModel):
    session_id: str
    confirmation_id: str
    user: UserContext


class ToolCallResult(BaseModel):
    tool_name: str
    status: Literal["success", "denied", "error", "approval_required"]
    payload: dict[str, Any] = Field(default_factory=dict)
    message: str = ""


class HealthResponse(BaseModel):
    status: str = "ok"
