from __future__ import annotations

from typing import Any

from app.tools.create_repair_draft import CreateRepairDraftTool
from app.tools.create_ticket_draft import CreateTicketDraftTool
from app.tools.open_service_link import OpenServiceLinkTool
from app.tools.query_free_classrooms import QueryFreeClassroomsTool
from app.tools.query_library_hours import QueryLibraryHoursTool
from app.tools.query_service_contact import QueryServiceContactTool
from app.tools.read_doc import ReadDocTool
from app.tools.recommend_service_entry import RecommendServiceEntryTool
from app.tools.search_docs import SearchDocsTool


class ToolRegistry:
    def __init__(self) -> None:
        self._tools = {
            "search_docs": SearchDocsTool(),
            "read_doc": ReadDocTool(),
            "create_ticket_draft": CreateTicketDraftTool(),
            "query_library_hours": QueryLibraryHoursTool(),
            "query_service_contact": QueryServiceContactTool(),
            "open_service_link": OpenServiceLinkTool(),
            "recommend_service_entry": RecommendServiceEntryTool(),
            "query_free_classrooms": QueryFreeClassroomsTool(),
            "create_repair_draft": CreateRepairDraftTool(),
        }

    def get(self, name: str):
        return self._tools[name]

    def names(self) -> list[str]:
        return list(self._tools.keys())

    def specs(self) -> list[dict[str, Any]]:
        return [tool.spec() for tool in self._tools.values()]

    def validate_selection(self, tool_name: str | None, arguments: dict[str, Any] | None) -> tuple[bool, str]:
        if not tool_name:
            return False, "missing_tool_name"
        tool = self._tools.get(tool_name)
        if tool is None:
            return False, "unknown_tool"
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict):
            return False, "invalid_arguments"
        return self._validate_schema(tool.arguments_schema(), arguments)

    def _validate_schema(self, schema: dict[str, Any], arguments: dict[str, Any]) -> tuple[bool, str]:
        if schema.get("type") != "object":
            return True, ""

        required = schema.get("required", [])
        for field in required:
            value = arguments.get(field)
            if not isinstance(value, str) or not value.strip():
                return False, f"missing_required:{field}"

        properties = schema.get("properties", {})
        for key, value in arguments.items():
            definition = properties.get(key)
            if definition is None:
                return False, f"unknown_argument:{key}"
            expected_type = definition.get("type")
            if expected_type == "string" and not isinstance(value, str):
                return False, f"invalid_type:{key}"
            allowed_values = definition.get("enum")
            if allowed_values and value not in allowed_values:
                return False, f"invalid_enum:{key}"
        return True, ""
