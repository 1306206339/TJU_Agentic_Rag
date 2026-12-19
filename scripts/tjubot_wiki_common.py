from __future__ import annotations

import hashlib
import json
import re
import time
from collections import Counter, deque
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urljoin, urlparse, urlunparse
from urllib.request import Request, urlopen

from bs4 import BeautifulSoup, Tag, UnicodeDammit

BASE_URL = "https://wiki.tjubot.cn"
ALLOWED_HOSTS = {"wiki.tjubot.cn"}
DATA_ROOT = Path(__file__).resolve().parents[1] / "data" / "wiki_tjubot"
MANIFESTS_DIR = DATA_ROOT / "manifests"
RAW_DIR = DATA_ROOT / "raw"
PARSED_DIR = DATA_ROOT / "parsed"
CHUNKS_DIR = DATA_ROOT / "chunks"
DISCOVERY_PROGRESS_PATH = MANIFESTS_DIR / "discovery_progress.json"
DEFAULT_USER_AGENT = "agentic-rag-tjubot-wiki-crawler/0.1"

SKIP_PREFIXES = (
    "/admin",
    "/assets",
    "/archive",
    "/archives",
    "/category",
    "/categories",
    "/uploads",
    "/images",
    "/static",
    "/api",
    "/page",
    "/pages",
    "/search",
    "/tags",
    "/tag",
    "/login",
    "/logout",
    "/feed",
    "/sitemap",
)

SKIP_SUFFIXES = (
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".svg",
    ".pdf",
    ".zip",
    ".rar",
)

AGGREGATE_SEGMENTS = {"tag", "tags", "category", "categories", "page", "pages", "admin", "login", "logout"}


@dataclass(slots=True)
class FetchResult:
    url: str
    status_code: int
    text: str
    fetched_at: str


@dataclass(slots=True)
class SectionChunk:
    text: str
    section_title: str
    section_path: list[str]
    section_level: int
    chunk_index_in_section: int
    chunk_total_in_section: int


def ensure_directories() -> None:
    for path in (DATA_ROOT, MANIFESTS_DIR, RAW_DIR, PARSED_DIR, CHUNKS_DIR):
        path.mkdir(parents=True, exist_ok=True)


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


def canonicalize_url(url: str, *, base_url: str = BASE_URL) -> str | None:
    absolute = urljoin(base_url, url)
    parsed = urlparse(absolute)
    if parsed.scheme not in {"http", "https"}:
        return None
    host = parsed.netloc.lower()
    if host not in ALLOWED_HOSTS:
        return None
    path = re.sub(r"/{2,}", "/", parsed.path or "/")
    if path != "/":
        path = path.rstrip("/")
    normalized = parsed._replace(
        scheme="https",
        netloc=host,
        path=path or "/",
        params="",
        query="",
        fragment="",
    )
    return urlunparse(normalized)


def should_skip_url(url: str) -> bool:
    parsed = urlparse(url)
    path = parsed.path.lower()
    if path == "/":
        return False
    segments = [segment for segment in path.split("/") if segment]
    if any(segment in AGGREGATE_SEGMENTS for segment in segments):
        return True
    return path.startswith(SKIP_PREFIXES) or path.endswith(SKIP_SUFFIXES)


def should_crawl_url(url: str) -> bool:
    parsed = urlparse(url)
    path = parsed.path.lower()
    if not path or path == "/":
        return True
    if path.endswith(SKIP_SUFFIXES):
        return False
    if path.startswith(("/assets", "/uploads", "/images", "/static", "/api", "/feed", "/sitemap")):
        return False
    segments = [segment for segment in path.split("/") if segment]
    if any(segment in AGGREGATE_SEGMENTS for segment in segments):
        return False
    return True


def classify_url(url: str) -> tuple[str, bool]:
    parsed = urlparse(url)
    path = parsed.path.strip("/")
    if not path:
        return ("root", False)
    segments = path.split("/")
    category = segments[0]
    is_article = len(segments) >= 2 and not should_skip_url(url)
    return (category, is_article)


def slugify_url(url: str) -> str:
    parsed = urlparse(url)
    raw = parsed.path.strip("/") or "root"
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", raw).strip("_")
    return slug.lower() or "root"


def hash_text(value: str) -> str:
    return f"sha256:{hashlib.sha256(value.encode('utf-8')).hexdigest()}"


def write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def iter_jsonl(path: Path) -> Iterable[dict[str, Any]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def fetch_url(url: str, *, timeout_seconds: float, user_agent: str = DEFAULT_USER_AGENT) -> FetchResult:
    request = Request(url, headers={"User-Agent": user_agent})
    with urlopen(request, timeout=timeout_seconds) as response:
        final_url = response.geturl()
        status_code = response.status or 200
        raw_bytes = response.read()
        declared_charset = response.headers.get_content_charset()
        html_dammit = UnicodeDammit(
            raw_bytes,
            [declared_charset, "utf-8", "utf-8-sig", "gb18030", "gbk"] if declared_charset else ["utf-8", "utf-8-sig", "gb18030", "gbk"],
            is_html=True,
        )
        body = html_dammit.unicode_markup or raw_bytes.decode(declared_charset or "utf-8", errors="replace")
    return FetchResult(url=final_url, status_code=status_code, text=body, fetched_at=now_iso())


def load_seed_urls(seed_urls: list[str] | None = None) -> list[str]:
    ensure_directories()
    if seed_urls:
        normalized = [canonicalize_url(url) for url in seed_urls]
        return [url for url in normalized if url]
    seed_file = MANIFESTS_DIR / "seed_urls.json"
    if seed_file.exists():
        payload = json.loads(seed_file.read_text(encoding="utf-8"))
        normalized = [canonicalize_url(url) for url in payload]
        return [url for url in normalized if url]
    defaults = [BASE_URL]
    write_json(seed_file, defaults)
    return defaults


def extract_links(html: str, page_url: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    links: list[str] = []
    for anchor in soup.find_all("a", href=True):
        href = anchor.get("href", "").strip()
        if not href:
            continue
        normalized = canonicalize_url(href, base_url=page_url)
        if normalized:
            links.append(normalized)
    return links


def discover_site_urls(
    *,
    seed_urls: list[str],
    timeout_seconds: float,
    delay_seconds: float,
    max_pages: int,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    ensure_directories()
    queue: deque[str] = deque(seed_urls)
    seen: set[str] = set()
    article_rows: dict[str, dict[str, Any]] = {}
    category_counter: Counter[str] = Counter()
    crawled_pages = 0

    while queue and crawled_pages < max_pages:
        current = queue.popleft()
        if current in seen:
            continue
        seen.add(current)

        try:
            result = fetch_url(current, timeout_seconds=timeout_seconds)
        except Exception:
            continue

        crawled_pages += 1
        for link in extract_links(result.text, result.url):
            if link not in seen and link not in queue:
                queue.append(link)

            category, is_article = classify_url(link)
            if not is_article:
                continue
            if link not in article_rows:
                article_rows[link] = {
                    "url": link,
                    "category": category,
                    "discovered_from": current,
                }
                category_counter[category] += 1

        if delay_seconds > 0:
            time.sleep(delay_seconds)

    rows = sorted(article_rows.values(), key=lambda item: item["url"])
    summary = {
        "base_url": BASE_URL,
        "seed_url_count": len(seed_urls),
        "pages_scanned": crawled_pages,
        "article_url_count": len(rows),
        "categories": dict(sorted(category_counter.items())),
        "generated_at": now_iso(),
        "max_pages": max_pages,
    }
    return rows, summary


def load_discovery_progress(path: Path = DISCOVERY_PROGRESS_PATH) -> dict[str, Any] | None:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def build_discovery_summary(
    *,
    seed_urls: list[str],
    pages_scanned: int,
    article_rows: dict[str, dict[str, Any]],
    category_counter: Counter[str],
    max_pages: int,
    mode: str | None = None,
    rounds: list[dict[str, int]] | None = None,
    batch_size: int | None = None,
    max_pages_limit: int | None = None,
    min_new_urls: int | None = None,
    stable_rounds_target: int | None = None,
    stable_rounds_current: int | None = None,
) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "base_url": BASE_URL,
        "seed_url_count": len(seed_urls),
        "pages_scanned": pages_scanned,
        "article_url_count": len(article_rows),
        "categories": dict(sorted(category_counter.items())),
        "generated_at": now_iso(),
        "max_pages": max_pages,
    }
    if mode is not None:
        summary["mode"] = mode
    if rounds is not None:
        summary["rounds"] = rounds
    if batch_size is not None:
        summary["batch_size"] = batch_size
    if max_pages_limit is not None:
        summary["max_pages_limit"] = max_pages_limit
    if min_new_urls is not None:
        summary["min_new_urls"] = min_new_urls
    if stable_rounds_target is not None:
        summary["stable_rounds_target"] = stable_rounds_target
    if stable_rounds_current is not None:
        summary["stable_rounds_current"] = stable_rounds_current
    return summary


def persist_discovery_artifacts(
    *,
    rows: list[dict[str, Any]],
    summary: dict[str, Any],
    progress_state: dict[str, Any],
    progress_path: Path = DISCOVERY_PROGRESS_PATH,
) -> None:
    write_jsonl(MANIFESTS_DIR / "discovered_urls.jsonl", rows)
    write_json(MANIFESTS_DIR / "discovery_summary.json", summary)
    write_json(progress_path, progress_state)


def discover_site_urls_until_converged(
    *,
    seed_urls: list[str],
    timeout_seconds: float,
    delay_seconds: float,
    batch_size: int,
    max_pages: int,
    min_new_urls: int,
    stable_rounds: int,
    checkpoint_pages: int = 20,
    resume: bool = True,
    progress_path: Path = DISCOVERY_PROGRESS_PATH,
    target_article_count: int | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    ensure_directories()
    if batch_size <= 0:
        raise ValueError("batch_size must be positive")
    if stable_rounds <= 0:
        raise ValueError("stable_rounds must be positive")
    if checkpoint_pages <= 0:
        raise ValueError("checkpoint_pages must be positive")

    progress = load_discovery_progress(progress_path) if resume else None
    if progress:
        queue = deque(progress.get("queue", []))
        seen = set(progress.get("seen", []))
        article_rows = {row["url"]: row for row in progress.get("article_rows", [])}
        category_counter = Counter(progress.get("category_counter", {}))
        pages_scanned = int(progress.get("pages_scanned", 0))
        previous_count = int(progress.get("previous_count", 0))
        stable_count = int(progress.get("stable_count", 0))
        current_limit = int(progress.get("current_limit", min(batch_size, max_pages)))
        rounds = list(progress.get("rounds", []))
    else:
        queue = deque(seed_urls)
        seen: set[str] = set()
        article_rows: dict[str, dict[str, Any]] = {}
        category_counter: Counter[str] = Counter()
        pages_scanned = 0
        previous_count = 0
        stable_count = 0
        current_limit = min(batch_size, max_pages)
        rounds: list[dict[str, int]] = []

    while True:
        pages_before_round = pages_scanned
        while queue and pages_scanned < current_limit:
            current = queue.popleft()
            if current in seen or not should_crawl_url(current):
                continue
            seen.add(current)

            try:
                result = fetch_url(current, timeout_seconds=timeout_seconds)
            except Exception:
                continue

            pages_scanned += 1
            for link in extract_links(result.text, result.url):
                if not should_crawl_url(link):
                    continue
                if link not in seen and link not in queue:
                    queue.append(link)

                category, is_article = classify_url(link)
                if not is_article:
                    continue
                if link not in article_rows:
                    article_rows[link] = {
                        "url": link,
                        "category": category,
                        "discovered_from": current,
                    }
                    category_counter[category] += 1

            if pages_scanned % checkpoint_pages == 0:
                rows = sorted(article_rows.values(), key=lambda item: item["url"])
                summary = build_discovery_summary(
                    seed_urls=seed_urls,
                    pages_scanned=pages_scanned,
                    article_rows=article_rows,
                    category_counter=category_counter,
                    max_pages=current_limit,
                    mode="converging",
                    rounds=rounds,
                    batch_size=batch_size,
                    max_pages_limit=max_pages,
                    min_new_urls=min_new_urls,
                    stable_rounds_target=stable_rounds,
                    stable_rounds_current=stable_count,
                )
                if target_article_count is not None:
                    summary["target_article_count"] = target_article_count
                progress_state = {
                    "seed_urls": seed_urls,
                    "queue": list(queue),
                    "seen": sorted(seen),
                    "article_rows": rows,
                    "category_counter": dict(category_counter),
                    "pages_scanned": pages_scanned,
                    "previous_count": previous_count,
                    "stable_count": stable_count,
                    "current_limit": current_limit,
                    "rounds": rounds,
                    "target_article_count": target_article_count,
                }
                persist_discovery_artifacts(rows=rows, summary=summary, progress_state=progress_state, progress_path=progress_path)

            if delay_seconds > 0:
                time.sleep(delay_seconds)

        current_count = len(article_rows)
        new_urls = current_count - previous_count
        rounds.append(
            {
                "max_pages": current_limit,
                "article_url_count": current_count,
                "new_urls": new_urls,
                "pages_scanned_total": pages_scanned,
                "pages_scanned_this_round": pages_scanned - pages_before_round,
            }
        )

        rows = sorted(article_rows.values(), key=lambda item: item["url"])
        reached_target = target_article_count is not None and current_count >= target_article_count
        if current_limit >= max_pages or not queue or reached_target:
            summary = build_discovery_summary(
                seed_urls=seed_urls,
                pages_scanned=pages_scanned,
                article_rows=article_rows,
                category_counter=category_counter,
                max_pages=current_limit,
                mode="converged",
                rounds=rounds,
                batch_size=batch_size,
                max_pages_limit=max_pages,
                min_new_urls=min_new_urls,
                stable_rounds_target=stable_rounds,
                stable_rounds_current=stable_count,
            )
            if target_article_count is not None:
                summary["target_article_count"] = target_article_count
                summary["target_reached"] = reached_target
            progress_state = {
                "seed_urls": seed_urls,
                "queue": list(queue),
                "seen": sorted(seen),
                "article_rows": rows,
                "category_counter": dict(category_counter),
                "pages_scanned": pages_scanned,
                "previous_count": previous_count,
                "stable_count": stable_count,
                "current_limit": current_limit,
                "rounds": rounds,
                "target_article_count": target_article_count,
                "complete": True,
            }
            persist_discovery_artifacts(rows=rows, summary=summary, progress_state=progress_state, progress_path=progress_path)
            return rows, summary

        if new_urls <= min_new_urls:
            stable_count += 1
        else:
            stable_count = 0

        summary_mode = "converged" if stable_count >= stable_rounds else "converging"
        summary = build_discovery_summary(
            seed_urls=seed_urls,
            pages_scanned=pages_scanned,
            article_rows=article_rows,
            category_counter=category_counter,
            max_pages=current_limit,
            mode=summary_mode,
            rounds=rounds,
            batch_size=batch_size,
            max_pages_limit=max_pages,
            min_new_urls=min_new_urls,
            stable_rounds_target=stable_rounds,
            stable_rounds_current=stable_count,
        )
        if target_article_count is not None:
            summary["target_article_count"] = target_article_count
            summary["target_reached"] = current_count >= target_article_count
        progress_state = {
            "seed_urls": seed_urls,
            "queue": list(queue),
            "seen": sorted(seen),
            "article_rows": rows,
            "category_counter": dict(category_counter),
            "pages_scanned": pages_scanned,
            "previous_count": current_count,
            "stable_count": stable_count,
            "current_limit": current_limit,
            "rounds": rounds,
            "target_article_count": target_article_count,
            "complete": stable_count >= stable_rounds,
        }
        persist_discovery_artifacts(rows=rows, summary=summary, progress_state=progress_state, progress_path=progress_path)

        if stable_count >= stable_rounds or (target_article_count is not None and current_count >= target_article_count):
            return rows, summary

        previous_count = current_count
        current_limit = min(current_limit + batch_size, max_pages)


def pick_main_content_node(soup: BeautifulSoup) -> Tag:
    for selector in ("#doc_content", ".doc_content", "article", "main", "[role='main']", ".markdown", ".prose", ".content"):
        node = soup.select_one(selector)
        if isinstance(node, Tag):
            return node

    candidates = [node for node in soup.find_all(["div", "section"]) if isinstance(node, Tag)]
    best = max(candidates, key=lambda node: len(node.get_text(" ", strip=True)), default=soup.body)
    if isinstance(best, Tag):
        return best
    return soup


def clean_node_in_place(node: Tag) -> None:
    for selector in ("script", "style", "nav", "footer", "header", "aside", "noscript", "form"):
        for child in node.select(selector):
            child.decompose()


def normalize_whitespace(text: str) -> str:
    text = text.replace("\xa0", " ")
    text = re.sub(r"\r\n?", "\n", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


def extract_title(soup: BeautifulSoup) -> str:
    title_node = soup.select_one(".doc_header h1")
    if title_node:
        return normalize_whitespace(title_node.get_text(" ", strip=True))
    title_node = soup.find("h1")
    if title_node:
        return normalize_whitespace(title_node.get_text(" ", strip=True))
    if soup.title:
        return normalize_whitespace(soup.title.get_text(" ", strip=True))
    meta = soup.find("meta", attrs={"property": "og:title"})
    if meta and meta.get("content"):
        return normalize_whitespace(str(meta["content"]))
    return ""


def extract_summary(soup: BeautifulSoup) -> str:
    meta = soup.find("meta", attrs={"name": "description"})
    if meta and meta.get("content"):
        return normalize_whitespace(str(meta["content"]))
    return ""


def extract_author(soup: BeautifulSoup) -> str | None:
    meta = soup.find("meta", attrs={"name": "author"})
    if meta and meta.get("content"):
        return normalize_whitespace(str(meta["content"]))
    header_text = ""
    header_meta = soup.select_one(".doc_header > div")
    if header_meta:
        header_text = normalize_whitespace(header_meta.get_text(" ", strip=True))
    if not header_text:
        header_text = soup.get_text("\n", strip=True)
    match = re.search(r"(?:作者|Author)[:：]\s*([^\s]+)", header_text)
    if match:
        return normalize_whitespace(match.group(1))
    return None


def extract_last_edited_at(soup: BeautifulSoup) -> str | None:
    time_node = soup.find("time")
    if time_node and time_node.get("datetime"):
        return normalize_whitespace(str(time_node["datetime"]))
    header_text = ""
    header_meta = soup.select_one(".doc_header > div")
    if header_meta:
        header_text = normalize_whitespace(header_meta.get_text(" ", strip=True))
    if not header_text:
        header_text = soup.get_text("\n", strip=True)
    match = re.search(r"(?:最后编辑于|最后编辑|更新于|Last\s*updated)[:：]?\s*([0-9/\-:\s]+)", header_text, flags=re.IGNORECASE)
    if match:
        return normalize_whitespace(match.group(1))
    return None


def extract_tags(soup: BeautifulSoup) -> list[str]:
    values: list[str] = []
    for selector in (".doc_header .doc_tags a", ".tag", "[rel='tag']", ".tags a", ".post-tags a"):
        for node in soup.select(selector):
            text = normalize_whitespace(node.get_text(" ", strip=True))
            if text:
                values.append(text)
    deduped: list[str] = []
    seen: set[str] = set()
    for value in values:
        if value not in seen:
            seen.add(value)
            deduped.append(value)
    return deduped


def render_markdown_from_node(node: Tag) -> str:
    lines: list[str] = []
    for child in node.descendants:
        if not isinstance(child, Tag):
            continue
        name = child.name.lower()
        if name in {"h1", "h2", "h3", "h4"}:
            prefix = "#" * int(name[1])
            text = normalize_whitespace(child.get_text(" ", strip=True))
            if text:
                lines.append(f"{prefix} {text}")
        elif name == "p":
            text = normalize_whitespace(child.get_text(" ", strip=True))
            if text:
                lines.append(text)
        elif name == "li":
            text = normalize_whitespace(child.get_text(" ", strip=True))
            if text:
                lines.append(f"- {text}")
        elif name == "tr":
            cells = [normalize_whitespace(cell.get_text(" ", strip=True)) for cell in child.find_all(["th", "td"])]
            if any(cells):
                lines.append(" | ".join(cells))
    return normalize_whitespace("\n\n".join(lines))


def extract_images(node: Tag, page_url: str) -> list[dict[str, str]]:
    images: list[dict[str, str]] = []
    seen: set[str] = set()
    for image in node.find_all("img", src=True):
        src = image.get("src", "").strip()
        absolute = canonicalize_url(src, base_url=page_url)
        if not absolute or absolute in seen:
            continue
        seen.add(absolute)
        images.append(
            {
                "url": absolute,
                "alt": normalize_whitespace(image.get("alt", "")),
                "title": normalize_whitespace(image.get("title", "")),
            }
        )
    return images


def extract_out_links(node: Tag, page_url: str) -> list[str]:
    links: list[str] = []
    seen: set[str] = set()
    for anchor in node.find_all("a", href=True):
        absolute = canonicalize_url(anchor.get("href", ""), base_url=page_url)
        if not absolute or absolute in seen:
            continue
        seen.add(absolute)
        links.append(absolute)
    return links


def split_paragraph_chunks(text: str, *, max_chars: int, overlap_chars: int) -> list[str]:
    paragraphs = [part.strip() for part in re.split(r"\n{2,}", normalize_whitespace(text)) if part.strip()]
    if not paragraphs:
        return []

    chunks: list[str] = []
    current = ""
    for paragraph in paragraphs:
        candidate = f"{current}\n\n{paragraph}".strip() if current else paragraph
        if len(candidate) <= max_chars:
            current = candidate
            continue
        if current:
            chunks.append(current)
        if len(paragraph) <= max_chars:
            current = paragraph
            continue
        start = 0
        step = max(max_chars - overlap_chars, 1)
        while start < len(paragraph):
            chunks.append(paragraph[start : start + max_chars].strip())
            start += step
        current = ""
    if current:
        chunks.append(current)
    return chunks


_SECTION_HEADING_RE = re.compile(r"^(?P<number>\d+(?:\.\d+)*)\.\s*(?P<title>.+)$")


def split_section_aware_chunks(text: str, *, max_chars: int, overlap_chars: int) -> list[SectionChunk]:
    normalized = normalize_whitespace(text)
    if not normalized:
        return []

    sections: list[tuple[str, list[str], int, list[str]]] = []
    current_title = "概述"
    current_path = ["概述"]
    current_lines: list[str] = []

    def flush() -> None:
        if current_lines:
            sections.append((current_title, current_lines.copy(), len(current_path), current_path.copy()))

    for raw_line in normalized.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = _SECTION_HEADING_RE.match(line)
        if match:
            flush()
            heading_title = match.group("title").strip()
            number = match.group("number")
            level = number.count(".") + 1
            current_title = heading_title or line
            current_path = current_path[: max(level - 1, 0)] + [current_title]
            current_lines = [line]
            continue
        current_lines.append(line)
    flush()

    chunks: list[SectionChunk] = []
    for section_title, lines, level, section_path in sections:
        section_text = "\n".join(lines).strip()
        split_rows = split_paragraph_chunks(
            section_text,
            max_chars=max_chars,
            overlap_chars=overlap_chars,
        )
        if not split_rows:
            continue
        for index, chunk_text in enumerate(split_rows):
            chunks.append(
                SectionChunk(
                    text=chunk_text,
                    section_title=section_title,
                    section_path=section_path,
                    section_level=level,
                    chunk_index_in_section=index,
                    chunk_total_in_section=len(split_rows),
                )
            )
    if not chunks:
        return []

    merged: list[SectionChunk] = []
    min_chars = max(220, max_chars // 3)
    index = 0
    while index < len(chunks):
        current = chunks[index]
        if (
            index + 1 < len(chunks)
            and len(current.text) < min_chars
            and len(chunks[index + 1].text) < min_chars
            and len(current.text) + len(chunks[index + 1].text) + 2 <= max_chars
        ):
            next_chunk = chunks[index + 1]
            merged.append(
                SectionChunk(
                    text=f"{current.text}\n\n{next_chunk.text}",
                    section_title=f"{current.section_title} / {next_chunk.section_title}",
                    section_path=current.section_path,
                    section_level=min(current.section_level, next_chunk.section_level),
                    chunk_index_in_section=current.chunk_index_in_section,
                    chunk_total_in_section=max(current.chunk_total_in_section, next_chunk.chunk_total_in_section),
                )
            )
            index += 2
            continue
        merged.append(current)
        index += 1
    return merged
