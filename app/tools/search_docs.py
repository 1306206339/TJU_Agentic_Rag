from __future__ import annotations

from typing import Any

from app.retrieval.retriever import Retriever
from app.tools.base import BaseTool


class SearchDocsTool(BaseTool):
    name = "search_docs"
    description = "Search relevant enterprise documents."
    risk_level = "low"

    def __init__(self) -> None:
        self.retriever = Retriever()

    def arguments_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "department": {"type": "string"},
            },
            "required": ["query"],
        }

    def run(self, **kwargs: Any) -> dict[str, Any]:
        query = kwargs["query"]
        department = kwargs.get("department")
        results = self.retriever.retrieve([query], department=department, role=kwargs.get("role", "employee"))
        return {"results": results}
