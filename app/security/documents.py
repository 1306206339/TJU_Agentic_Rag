from typing import Any


def can_read_document(metadata: dict[str, Any], role: str, department: str | None) -> bool:
    """Apply document ACLs before fusion, relaxation or tool output."""
    nested = metadata.get("metadata") or {}
    if not isinstance(nested, dict):
        return False
    if metadata.get("access_level", nested.get("access_level")) == "public":
        return True
    roles = metadata.get("allowed_roles", nested.get("allowed_roles"))
    departments = metadata.get("allowed_departments", nested.get("allowed_departments"))
    return (
        isinstance(roles, list)
        and role in roles
        and isinstance(departments, list)
        and department in departments
    )
