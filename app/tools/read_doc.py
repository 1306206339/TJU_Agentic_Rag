from __future__ import annotations

from typing import Any

from app.retrieval.demo_corpus import DEMO_DOCUMENTS
from app.security.documents import can_read_document
from app.tools.base import BaseTool


class ReadDocTool(BaseTool):
    name = "read_doc"
    description = "Read a document body by ID."
    risk_level = "low"

    def arguments_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {"doc_id": {"type": "string"}},
            "required": ["doc_id"],
        }

    def run(self, **kwargs: Any) -> dict[str, Any]:
        doc_id = kwargs["doc_id"]
        for doc in DEMO_DOCUMENTS:
            if doc["id"] == doc_id and can_read_document(
                doc, kwargs.get("role", "employee"), kwargs.get("department")
            ):
                return {"doc_id": doc_id, "text": doc["text"], "title": doc["title"]}
        return {"doc_id": doc_id, "text": "", "title": "unknown"}
