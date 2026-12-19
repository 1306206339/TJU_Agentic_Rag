from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any


DATA_PATH = Path(__file__).resolve().parents[2] / "data" / "campus_services.json"
SYNCED_DATA_PATH = Path(__file__).resolve().parents[2] / "data" / "campus_public_data.json"


@lru_cache(maxsize=1)
def load_campus_catalog() -> dict[str, Any]:
    base = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    if not SYNCED_DATA_PATH.exists():
        return base
    synced = json.loads(SYNCED_DATA_PATH.read_text(encoding="utf-8"))
    merged = dict(base)
    for key, value in synced.items():
        if isinstance(value, dict):
            merged[key] = {**base.get(key, {}), **value}
        else:
            merged[key] = value
    return merged


def match_service(query: str) -> dict[str, Any] | None:
    normalized = query.lower()
    catalog = load_campus_catalog()
    for entry in catalog.get("service_links", []):
        terms = [entry.get("service", ""), *entry.get("aliases", [])]
        if any(term and term.lower() in normalized for term in terms):
            return entry
    return None


def detect_campus(query: str) -> str:
    if "卫津路" in query:
        return "卫津路"
    if "六里台" in query:
        return "六里台"
    return "北洋园"


def match_contact(query: str) -> dict[str, Any] | None:
    normalized = query.lower()
    for entry in load_campus_catalog().get("contacts", []):
        department = entry.get("department", "")
        if department and department.lower() in normalized:
            return entry
    return None
