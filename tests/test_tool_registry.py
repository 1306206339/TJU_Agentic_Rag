from app.tools.registry import ToolRegistry


def test_registry_validates_known_tool_arguments():
    registry = ToolRegistry()
    valid, reason = registry.validate_selection("query_library_hours", {"campus": "北洋园"})
    assert valid is True
    assert reason == ""


def test_registry_rejects_invalid_enum_argument():
    registry = ToolRegistry()
    valid, reason = registry.validate_selection("query_library_hours", {"campus": "未知校区"})
    assert valid is False
    assert reason == "invalid_enum:campus"


def test_registry_rejects_missing_required_argument():
    registry = ToolRegistry()
    valid, reason = registry.validate_selection("query_service_contact", {})
    assert valid is False
    assert reason == "missing_required:department"
