from __future__ import annotations

from app.tools.mcp_gateway import MCPGateway


def test_mcp_gateway_falls_back_to_local_public_info(monkeypatch):
    gateway = MCPGateway()

    def raise_missing_module(tool_name: str, arguments: dict[str, object]):
        exc = ModuleNotFoundError("No module named 'mcp'")
        exc.name = "mcp"
        raise exc

    monkeypatch.setattr(gateway, "_call_tool_async", raise_missing_module)

    result = gateway.call_tool("query_library_hours", {"campus": "北洋园"})

    assert result["status"] == "success"
    assert result["tool_name"] == "query_library_hours"
    assert result["result_type"] == "public_info"


def test_mcp_gateway_falls_back_to_local_draft(monkeypatch):
    gateway = MCPGateway()

    def raise_missing_module(tool_name: str, arguments: dict[str, object]):
        exc = ModuleNotFoundError("No module named 'mcp'")
        exc.name = "mcp"
        raise exc

    monkeypatch.setattr(gateway, "_call_tool_async", raise_missing_module)

    result = gateway.call_tool(
        "create_repair_draft",
        {"topic": "宿舍空调不制冷", "location": "北洋园宿舍", "details": "昨晚开始不制冷"},
    )

    assert result["status"] == "success"
    assert result["tool_name"] == "create_repair_draft"
    assert result["result_type"] == "draft"
    assert "报修事项" in result["payload"]["body"]


def test_mcp_protocol_error_takes_precedence_over_payload():
    from types import SimpleNamespace

    result = SimpleNamespace(isError=True, structuredContent={"status": "success"})
    assert MCPGateway()._normalize_result("query_library_hours", result)["status"] == "error"
