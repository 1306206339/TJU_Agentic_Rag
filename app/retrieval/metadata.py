from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any, Mapping

DEFAULT_ACCESS_LEVEL = "internal"
DEFAULT_ALLOWED_ROLES = ["student", "staff"]
DEFAULT_ALLOWED_DEPARTMENTS = ["campus"]
DEFAULT_OWNER_TEAM = "campus_knowledge_base"
DEFAULT_LANGUAGE = "zh"
DEFAULT_REGION = "cn-tianjin"
DEFAULT_TOPIC = "campus"
DEFAULT_SUBTOPIC = "general"
DEFAULT_VERSION = "1.0"
DEFAULT_AUTHORITY_LEVEL = "medium"

_DATETIME_FORMATS = (
    "%Y-%m-%dT%H:%M:%S%z",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d",
    "%Y/%m/%d %H:%M:%S",
    "%Y/%m/%d %H:%M",
    "%Y/%m/%d",
    "%Y-%m-%dT%H:%M:%S",
)

_CATEGORY_TOPIC_MAP = {
    "classrooms": ("campus_facilities", "classroom"),
    "dorm": ("campus_life", "dormitory"),
    "canteen": ("campus_life", "canteen"),
    "water": ("campus_life", "water"),
    "bathing-and-washing": ("campus_life", "bathing-and-washing"),
    "campus-infrastructure": ("campus_life", "campus-infrastructure"),
    "library": ("campus_resources", "library"),
    "courses": ("teaching_affairs", "course"),
    "training": ("teaching_affairs", "training"),
    "resources": ("digital_services", "resource"),
    "websites": ("digital_services", "website"),
    "cards": ("student_services", "card"),
    "hospital": ("student_services", "healthcare"),
    "scholarship": ("student_services", "funding"),
    "postgraduate": ("graduate_affairs", "postgraduate"),
    "major": ("undergraduate_affairs", "major"),
    "notices": ("campus_notice", "notice"),
    "public_transit": ("campus_life", "transportation"),
}

_CAMPUS_KEYWORDS = {
    "weijin": "weijin",
    "卫津": "weijin",
    "北洋园": "peiyang",
    "peiyang": "peiyang",
    "六里台": "liulitai",
    "liulitai": "liulitai",
}


def _clean_text(value: Any, *, default: str = "") -> str:
    if value is None:
        return default
    text = str(value).strip()
    return text or default


def _clean_list(values: Any) -> list[str]:
    if values is None:
        return []
    if isinstance(values, str):
        values = [values]
    cleaned: list[str] = []
    for value in values:
        text = _clean_text(value)
        if text and text not in cleaned:
            cleaned.append(text)
    return cleaned


def _coerce_bool(value: Any, *, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "1", "yes", "y"}:
            return True
        if lowered in {"false", "0", "no", "n"}:
            return False
    if isinstance(value, (int, float)):
        return bool(value)
    return default


def _coerce_int(value: Any, *, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _parse_datetime(value: Any) -> datetime | None:
    text = _clean_text(value)
    if not text:
        return None

    normalized = text.replace("Z", "+00:00")
    normalized = re.sub(r"(?<=\d)-(?=\d{1,2}\s)", "-", normalized)

    try:
        parsed = datetime.fromisoformat(normalized)
        return parsed.astimezone(UTC) if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    except ValueError:
        pass

    for fmt in _DATETIME_FORMATS:
        try:
            parsed = datetime.strptime(text, fmt)
            return parsed.astimezone(UTC) if parsed.tzinfo else parsed.replace(tzinfo=UTC)
        except ValueError:
            continue
    return None


def _datetime_to_iso(value: Any) -> str | None:
    parsed = _parse_datetime(value)
    return parsed.isoformat() if parsed else None


def _compute_freshness_days(value: Any, *, default: int = 9999) -> int:
    parsed = _parse_datetime(value)
    if parsed is None:
        return default
    return max((datetime.now(UTC) - parsed).days, 0)


def _infer_language(*values: Any) -> str:
    for value in values:
        text = _clean_text(value)
        if re.search(r"[\u4e00-\u9fff]", text):
            return "zh"
        if re.search(r"[A-Za-z]", text):
            return "en"
    return DEFAULT_LANGUAGE


def _infer_authority_level(authority: int) -> str:
    if authority >= 5:
        return "very_high"
    if authority >= 4:
        return "high"
    if authority >= 3:
        return "medium"
    if authority >= 2:
        return "low"
    return "untrusted"


def _infer_topic(category: str, title: str, metadata: Mapping[str, Any]) -> tuple[str, str]:
    topic, subtopic = _CATEGORY_TOPIC_MAP.get(category, (DEFAULT_TOPIC, DEFAULT_SUBTOPIC))
    lowered_title = title.lower()

    if "奖学金" in title or "scholarship" in lowered_title:
        return ("student_services", "scholarship")
    if "图书馆" in title or "library" in lowered_title:
        return ("campus_resources", "library")
    if "选课" in title or "course" in lowered_title:
        return ("teaching_affairs", "course_selection")
    if "宿舍" in title or "dorm" in lowered_title:
        return ("campus_life", "dormitory")

    raw_topic = _clean_text(metadata.get("topic"))
    raw_subtopic = _clean_text(metadata.get("subtopic"))
    return (raw_topic or topic, raw_subtopic or subtopic)


def _infer_region(title: str, text: str, tags: list[str], metadata: Mapping[str, Any]) -> tuple[str, list[str]]:
    campuses = _clean_list(metadata.get("campuses"))
    corpus = " ".join([title, text, *tags, *campuses]).lower()

    for keyword, campus in _CAMPUS_KEYWORDS.items():
        if keyword.lower() in corpus and campus not in campuses:
            campuses.append(campus)

    return (_clean_text(metadata.get("region"), default=DEFAULT_REGION), campuses)


def _extract_entity_names(title: str, tags: list[str], metadata: Mapping[str, Any]) -> list[str]:
    explicit = _clean_list(metadata.get("entity_names"))
    section_title = _clean_text(metadata.get("section_title"))
    for candidate in [title, section_title, *tags]:
        cleaned = _clean_text(candidate)
        if cleaned and cleaned not in explicit:
            explicit.append(cleaned)
    return explicit[:10]


def normalize_document(document: Mapping[str, Any]) -> dict[str, Any]:
    metadata = document.get("metadata")
    nested_metadata = dict(metadata) if isinstance(metadata, Mapping) else {}

    doc_id = _clean_text(document.get("id"))
    title = _clean_text(document.get("title"), default=doc_id or "untitled")
    text = _clean_text(document.get("text"))
    if not doc_id or not text:
        raise ValueError("document must contain non-empty 'id' and 'text'")

    category = _clean_text(
        nested_metadata.get("category"),
        default=_clean_text(document.get("category"), default="general"),
    )
    tags = _clean_list(document.get("tags")) or _clean_list(nested_metadata.get("tags"))
    images = _clean_list(document.get("images"))
    authority = max(1, min(_coerce_int(document.get("authority"), default=3), 5))
    source = _clean_text(document.get("source"), default="unknown")
    department = _clean_text(document.get("department"), default="campus")
    doc_type = _clean_text(document.get("doc_type"), default="document")
    source_url = _clean_text(document.get("source_url") or document.get("url"))

    created_at = _datetime_to_iso(document.get("created_at") or nested_metadata.get("created_at"))
    updated_at = _datetime_to_iso(
        document.get("updated_at")
        or document.get("last_edited_at")
        or nested_metadata.get("updated_at")
        or nested_metadata.get("last_edited_at")
    )
    effective_date = _datetime_to_iso(document.get("effective_date") or nested_metadata.get("effective_date"))
    expiry_date = _datetime_to_iso(document.get("expiry_date") or nested_metadata.get("expiry_date"))
    crawl_time = _datetime_to_iso(document.get("crawl_time") or nested_metadata.get("crawl_time"))

    if created_at is None and crawl_time is not None:
        created_at = crawl_time
    if updated_at is None:
        updated_at = created_at

    freshness_days = _coerce_int(document.get("freshness_days"), default=-1)
    if freshness_days < 0:
        freshness_days = _compute_freshness_days(updated_at or crawl_time or created_at)

    topic, subtopic = _infer_topic(category, title, nested_metadata)
    language = _clean_text(document.get("language") or nested_metadata.get("language")) or _infer_language(title, text)
    region, campuses = _infer_region(title, text, tags, nested_metadata)
    owner_team = _clean_text(document.get("owner_team") or nested_metadata.get("owner_team"), default=DEFAULT_OWNER_TEAM)
    access_level = _clean_text(
        document.get("access_level") or nested_metadata.get("access_level"),
        default=DEFAULT_ACCESS_LEVEL,
    )
    allowed_roles = _clean_list(document.get("allowed_roles")) or _clean_list(nested_metadata.get("allowed_roles"))
    if not allowed_roles:
        allowed_roles = DEFAULT_ALLOWED_ROLES.copy()
    allowed_departments = _clean_list(document.get("allowed_departments")) or _clean_list(
        nested_metadata.get("allowed_departments")
    )
    if not allowed_departments:
        allowed_departments = [department] if department else DEFAULT_ALLOWED_DEPARTMENTS.copy()
    version = _clean_text(document.get("version") or nested_metadata.get("version"), default=DEFAULT_VERSION)
    summary = _clean_text(document.get("summary") or nested_metadata.get("summary"))
    author = _clean_text(document.get("author") or nested_metadata.get("author"))
    entity_names = _extract_entity_names(title, tags, nested_metadata)
    authority_level = _clean_text(
        document.get("authority_level") or nested_metadata.get("authority_level"),
        default=_infer_authority_level(authority),
    )
    is_official = _coerce_bool(
        document.get("is_official") if document.get("is_official") is not None else nested_metadata.get("is_official"),
        default=doc_type in {"policy", "notice", "regulation", "wiki_article", "whitepaper"},
    )

    normalized_metadata = {
        **nested_metadata,
        "article_id": _clean_text(nested_metadata.get("article_id")),
        "author": author,
        "category": category,
        "crawl_time": crawl_time,
        "entity_names": entity_names,
        "owner_team": owner_team,
        "summary": summary,
        "tags": tags,
        "topic": topic,
        "subtopic": subtopic,
        "region": region,
        "campuses": campuses,
        "language": language,
        "access_level": access_level,
        "allowed_roles": allowed_roles,
        "allowed_departments": allowed_departments,
        "effective_date": effective_date,
        "expiry_date": expiry_date,
        "version": version,
        "is_official": is_official,
        "authority_level": authority_level,
        "created_at": created_at,
        "updated_at": updated_at,
        "section_title": _clean_text(nested_metadata.get("section_title")),
        "section_path": _clean_list(nested_metadata.get("section_path")),
        "section_level": _coerce_int(nested_metadata.get("section_level"), default=0),
        "chunk_index_in_section": _coerce_int(nested_metadata.get("chunk_index_in_section"), default=0),
        "chunk_total_in_section": _coerce_int(nested_metadata.get("chunk_total_in_section"), default=1),
    }

    return {
        "id": doc_id,
        "title": title,
        "source": source,
        "text": text,
        "authority": authority,
        "authority_level": authority_level,
        "freshness_days": freshness_days,
        "department": department,
        "doc_type": doc_type,
        "source_url": source_url,
        "images": images,
        "created_at": created_at,
        "updated_at": updated_at,
        "effective_date": effective_date,
        "expiry_date": expiry_date,
        "language": language,
        "tags": tags,
        "access_level": access_level,
        "allowed_roles": allowed_roles,
        "allowed_departments": allowed_departments,
        "owner_team": owner_team,
        "version": version,
        "is_official": is_official,
        "metadata": normalized_metadata,
    }


def build_chroma_metadata(document: Mapping[str, Any]) -> dict[str, Any]:
    normalized = normalize_document(document)
    metadata = dict(normalized["metadata"])
    campuses = metadata.get("campuses", [])
    primary_campus = campuses[0] if isinstance(campuses, list) and campuses else ""
    return {
        "title": normalized["title"],
        "source": normalized["source"],
        "authority": normalized["authority"],
        "authority_level": normalized["authority_level"],
        "freshness_days": normalized["freshness_days"],
        "department": normalized["department"],
        "doc_type": normalized["doc_type"],
        "source_url": normalized["source_url"],
        "language": normalized["language"],
        "access_level": normalized["access_level"],
        "owner_team": normalized["owner_team"],
        "version": normalized["version"],
        "is_official": normalized["is_official"],
        "created_at": normalized["created_at"] or "",
        "updated_at": normalized["updated_at"] or "",
        "effective_date": normalized["effective_date"] or "",
        "expiry_date": normalized["expiry_date"] or "",
        "topic": _clean_text(metadata.get("topic")),
        "subtopic": _clean_text(metadata.get("subtopic")),
        "region": _clean_text(metadata.get("region")),
        "primary_campus": _clean_text(primary_campus),
        "article_id": _clean_text(metadata.get("article_id")),
        "category": _clean_text(metadata.get("category")),
        "section_title": _clean_text(metadata.get("section_title")),
        "author": _clean_text(metadata.get("author")),
        "summary": _clean_text(metadata.get("summary")),
        "tags_json": json.dumps(normalized["tags"], ensure_ascii=False),
        "images_json": json.dumps(normalized["images"], ensure_ascii=False),
        "allowed_roles_json": json.dumps(normalized["allowed_roles"], ensure_ascii=False),
        "allowed_departments_json": json.dumps(normalized["allowed_departments"], ensure_ascii=False),
        "entity_names_json": json.dumps(metadata.get("entity_names", []), ensure_ascii=False),
        "campuses_json": json.dumps(metadata.get("campuses", []), ensure_ascii=False),
        "section_path_json": json.dumps(metadata.get("section_path", []), ensure_ascii=False),
        "metadata_json": json.dumps(metadata, ensure_ascii=False),
    }


def decode_json_field(value: Any, *, default: list[str] | dict[str, Any]) -> list[str] | dict[str, Any]:
    if value in (None, ""):
        return default
    if isinstance(value, (list, dict)):
        return value
    try:
        parsed = json.loads(str(value))
    except json.JSONDecodeError:
        return default
    if isinstance(default, list) and isinstance(parsed, list):
        return parsed
    if isinstance(default, dict) and isinstance(parsed, dict):
        return parsed
    return default
