"""네이버 검색 API(뉴스) 수집. 명세는 docs/API_NOTES.md 참고."""
from __future__ import annotations

import email.utils
import hashlib
import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable

URL = "https://openapi.naver.com/v1/search/news.json"
DISPLAY = 100        # 문서: 최대 100
MAX_START = 1000     # 문서: start 최대 1000

Search = Callable[[str, int], dict]   # (query, start) -> 응답 JSON


class NaverError(Exception):
    pass


def http_searcher(client_id: str, client_secret: str, timeout: int = 20, retries: int = 2) -> Search:
    def search(query: str, start: int) -> dict:
        q = urllib.parse.urlencode({"query": query, "display": DISPLAY, "start": start, "sort": "date"})
        req = urllib.request.Request(f"{URL}?{q}", headers={
            "X-Naver-Client-Id": client_id,
            "X-Naver-Client-Secret": client_secret,
            "User-Agent": "bammasil-radar/0.2",
        })
        last = None
        for attempt in range(retries + 1):
            try:
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    return json.loads(r.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                body = e.read().decode("utf-8", "replace")[:300]
                if e.code < 500:
                    raise NaverError(f"HTTP {e.code}: {body}") from e
                last = e
            except (urllib.error.URLError, TimeoutError) as e:
                last = e
            time.sleep(2 * (attempt + 1))
        raise NaverError(f"호출 실패: {last}")
    return search


def mock_searcher(fixture_dir: Path, slug: Callable[[str], str]) -> Search:
    """tests/fixtures/naver/news_<정규화한 검색어>.json, 없으면 빈 결과."""
    def search(query: str, start: int) -> dict:
        p = fixture_dir / f"news_{slug(query)}.json"
        if start > 1 or not p.exists():
            return {"total": 0, "start": start, "display": 0, "items": []}
        return json.loads(p.read_text(encoding="utf-8"))
    return search


def clean(s: str | None) -> str:
    """<b> 강조 태그 제거 + HTML 엔티티 해제."""
    s = re.sub(r"</?b>", "", s or "")
    s = re.sub(r"<[^>]+>", "", s)
    return html.unescape(s).strip()


def pub_date(s: str | None):
    """'Mon, 26 Sep 2016 07:50:00 +0900' → aware datetime (없거나 틀리면 None)."""
    if not s:
        return None
    try:
        return email.utils.parsedate_to_datetime(s)
    except (TypeError, ValueError):
        return None


def canonical_url(u: str) -> str:
    """중복 판정용: 스킴·www·끝 슬래시·#조각 무시."""
    p = urllib.parse.urlsplit(u.strip())
    host = p.netloc.lower().removeprefix("www.").removeprefix("m.")
    path = p.path.rstrip("/")
    return f"{host}{path}?{p.query}" if p.query else f"{host}{path}"


def url_id(u: str) -> str:
    return "news:" + hashlib.sha1(canonical_url(u).encode()).hexdigest()[:16]


def recent_items(search: Search, query: str, since) -> list[dict]:
    """날짜순으로 받아 since(aware datetime) 이전 기사가 나오면 멈춘다."""
    out, start = [], 1
    while start <= MAX_START:
        data = search(query, start)
        items = data.get("items") or []
        stop = False
        for it in items:
            d = pub_date(it.get("pubDate"))
            if d is None:
                continue
            if d < since:
                stop = True
                break
            out.append({**it, "_pub": d})
        if stop or len(items) < DISPLAY:
            break
        start += DISPLAY
    return out
