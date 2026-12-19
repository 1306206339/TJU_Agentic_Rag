from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.request import Request, urlopen

from bs4 import BeautifulSoup


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_PATH = ROOT / "data" / "campus_public_data.json"

CONTACTS_URL = "https://www.tju.edu.cn/info/1216/10009.htm"
LIBRARY_CONTACT_URL = "https://c.lib.tju.edu.cn/welcome.html"


def fetch_html(url: str) -> str:
    request = Request(url, headers={"User-Agent": "agentic-rag-campus-sync/0.1"})
    with urlopen(request, timeout=15.0) as response:
        return response.read().decode("utf-8", errors="replace")


def sync_contacts() -> list[dict[str, str]]:
    html = fetch_html(CONTACTS_URL)
    text = BeautifulSoup(html, "html.parser").get_text("\n", strip=True)
    contacts: list[dict[str, str]] = []
    pattern = re.compile(r"([^\n\d]{2,30})\s(2\d{7}|8\d{7})")
    for match in pattern.finditer(text):
        department = match.group(1).strip()
        phone = match.group(2).strip()
        if "联系电话" in department or "发布时间" in department:
            continue
        contacts.append({"department": department, "phone": phone, "source_url": CONTACTS_URL})
    # de-duplicate while keeping order
    deduped: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for item in contacts:
        key = (item["department"], item["phone"])
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return deduped


def sync_library_contacts() -> dict[str, dict]:
    html = fetch_html(LIBRARY_CONTACT_URL)
    text = BeautifulSoup(html, "html.parser").get_text("\n", strip=True)
    phones = re.findall(r"022-\d{8}", text)
    emails = re.findall(r"[\w.-]+@tju\.edu\.cn", text)
    return {
        "library_hours": {
            "北洋园": {
                "title": "北洋园图书馆服务联系方式",
                "summary": "图书馆开放时间请以官方公告为准，可通过公开联系方式咨询。",
                "items": [
                    {"label": "咨询电话", "value": phones[1] if len(phones) > 1 else (phones[0] if phones else "")},
                    {"label": "咨询邮箱", "value": emails[1] if len(emails) > 1 else (emails[0] if emails else "")},
                ],
                "source_url": LIBRARY_CONTACT_URL,
            },
            "卫津路": {
                "title": "卫津路图书馆服务联系方式",
                "summary": "图书馆开放时间请以官方公告为准，可通过公开联系方式咨询。",
                "items": [
                    {"label": "咨询电话", "value": phones[0] if phones else ""},
                    {"label": "咨询邮箱", "value": emails[0] if emails else ""},
                ],
                "source_url": LIBRARY_CONTACT_URL,
            },
        }
    }


def main() -> None:
    payload = {
        "contacts": sync_contacts(),
        **sync_library_contacts(),
        "sources": {
            "contacts": CONTACTS_URL,
            "library": LIBRARY_CONTACT_URL,
        },
    }
    OUTPUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote synced public campus data to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
