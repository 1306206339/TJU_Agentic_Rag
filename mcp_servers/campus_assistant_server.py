from __future__ import annotations

from pathlib import Path

try:
    from mcp.server.fastmcp import FastMCP
except ImportError as exc:  # pragma: no cover - runtime dependency
    raise SystemExit("The 'mcp' package is required. Install with `pip install \"mcp[cli]\"`.") from exc

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.tools.campus_catalog import load_campus_catalog
from app.tools.campus_mcp_backend import (
    create_repair_draft as create_repair_draft_backend,
    open_service_link as open_service_link_backend,
    query_free_classrooms as query_free_classrooms_backend,
    query_library_hours as query_library_hours_backend,
    query_service_contact as query_service_contact_backend,
    recommend_service_entry as recommend_service_entry_backend,
)

mcp = FastMCP("Campus Assistant MCP", json_response=True)


def _catalog() -> dict[str, Any]:
    return load_campus_catalog()


@mcp.resource("campus://directory/services")
def services_directory() -> str:
    import json
    return json.dumps(_catalog().get("service_links", []), ensure_ascii=False)


@mcp.resource("campus://directory/contacts")
def contacts_directory() -> str:
    import json
    return json.dumps(_catalog().get("contacts", []), ensure_ascii=False)


@mcp.resource("campus://library/hours/{campus}")
def library_hours_resource(campus: str) -> str:
    import json
    return json.dumps(_catalog().get("library_hours", {}).get(campus, {}), ensure_ascii=False)


@mcp.tool()
def query_library_hours(campus: str = "北洋园") -> dict[str, Any]:
    return query_library_hours_backend(campus=campus)


@mcp.tool()
def query_service_contact(department: str) -> dict[str, Any]:
    return query_service_contact_backend(department=department)


@mcp.tool()
def open_service_link(service: str, campus: str = "北洋园") -> dict[str, Any]:
    return open_service_link_backend(service=service, campus=campus)


@mcp.tool()
def recommend_service_entry(service: str, campus: str = "北洋园") -> dict[str, Any]:
    return recommend_service_entry_backend(service=service, campus=campus)


@mcp.tool()
def query_free_classrooms(campus: str = "北洋园") -> dict[str, Any]:
    return query_free_classrooms_backend(campus=campus)


@mcp.tool()
def create_repair_draft(topic: str, location: str = "北洋园宿舍", details: str = "") -> dict[str, Any]:
    return create_repair_draft_backend(topic=topic, location=location, details=details)


if __name__ == "__main__":
    mcp.run()
