"""TourAPI(KorService2) 행사정보 수집. 명세는 docs/API_NOTES.md 참고."""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable

BASE = "https://apis.data.go.kr/B551011/KorService2"
APP_NAME = "bammasilradar"
PAGE_SIZE = 100          # TODO: 최댓값 미확인 (API_NOTES.md)
MAX_PAGES = 40

Fetch = Callable[[str, dict], dict]


class TourApiError(Exception):
    pass


# ---------------------------------------------------------------- 전송

def http_fetcher(service_key: str, timeout: int = 30, retries: int = 2) -> Fetch:
    """실제 호출. 반환값은 파싱된 JSON(dict)."""
    def fetch(op: str, params: dict) -> dict:
        q = {"serviceKey": service_key, "MobileOS": "ETC", "MobileApp": APP_NAME, "_type": "json", **params}
        url = f"{BASE}/{op}?{urllib.parse.urlencode(q)}"
        req = urllib.request.Request(url, headers={"User-Agent": "bammasil-radar/0.2"})
        last = None
        for attempt in range(retries + 1):
            try:
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    return parse_body(r.read().decode("utf-8", "replace"))
            except (urllib.error.URLError, TimeoutError) as e:
                last = e
                time.sleep(2 * (attempt + 1))
        raise TourApiError(f"{op} 호출 실패: {last}")
    return fetch


def mock_fetcher(fixture_dir: Path) -> Fetch:
    """tests/fixtures/tourapi/<op>[_<contentId>].json 을 응답으로 돌려준다."""
    def fetch(op: str, params: dict) -> dict:
        name = f"{op}_{params['contentId']}.json" if "contentId" in params else f"{op}_p{params.get('pageNo', 1)}.json"
        path = fixture_dir / name
        if not path.exists():
            return {"response": {"header": {"resultCode": "0000", "resultMsg": "OK"},
                                 "body": {"items": "", "numOfRows": 0, "pageNo": 1, "totalCount": 0}}}
        return parse_body(path.read_text(encoding="utf-8"))
    return fetch


def parse_body(text: str) -> dict:
    t = text.lstrip()
    if t.startswith("<"):
        # 공공데이터포털 단 오류는 XML로만 온다
        code = re.search(r"<returnReasonCode>(.*?)</returnReasonCode>", t)
        msg = re.search(r"<returnAuthMsg>(.*?)</returnAuthMsg>", t)
        raise TourApiError(f"API 오류 {code.group(1) if code else '?'}: {msg.group(1) if msg else t[:200]}")
    data = json.loads(t)
    header = (data.get("response") or {}).get("header") or {}
    if header.get("resultCode") not in ("0000", "00", None):
        raise TourApiError(f"API 오류 {header.get('resultCode')}: {header.get('resultMsg')}")
    return data


def items_of(data: dict) -> tuple[list[dict], int]:
    body = (data.get("response") or {}).get("body") or {}
    items = body.get("items")
    lst = []
    if isinstance(items, dict):        # 0건이면 빈 문자열이 올 수 있어 방어
        it = items.get("item") or []
        lst = [it] if isinstance(it, dict) else list(it)
    return lst, int(body.get("totalCount") or 0)


# ---------------------------------------------------------------- 오퍼레이션

def list_festivals(fetch: Fetch, start: str, end: str) -> list[dict]:
    """searchFestival2 전 페이지. start/end 는 YYYYMMDD."""
    out, page = [], 1
    while page <= MAX_PAGES:
        items, total = items_of(fetch("searchFestival2", {
            "numOfRows": PAGE_SIZE, "pageNo": page, "arrange": "C",
            "eventStartDate": start, "eventEndDate": end,
        }))
        out.extend(items)
        if not items or len(out) >= total:
            break
        page += 1
    return out


def ldong_names(fetch: Fetch) -> dict[tuple[str, str], tuple[str, str]]:
    """(시도코드, 시군구코드) → (시도명, 시군구명). ldongCode2 lDongListYn=Y 전체 목록."""
    out, page = {}, 1
    while page <= MAX_PAGES:
        items, total = items_of(fetch("ldongCode2", {"numOfRows": 1000, "pageNo": page, "lDongListYn": "Y"}))
        for it in items:
            regn = str(it.get("lDongRegn") or it.get("lDongRegnCd") or "")
            out[(regn, str(it.get("lDongSignguCd") or ""))] = (it.get("lDongRegnNm") or "", it.get("lDongSignguNm") or "")
        if not items or page * 1000 >= total:
            break
        page += 1
    return out


def festival_intro(fetch: Fetch, content_id: str) -> dict:
    items, _ = items_of(fetch("detailIntro2", {"contentId": content_id, "contentTypeId": 15}))
    return items[0] if items else {}


def first_href(html: str | None) -> str | None:
    if not html:
        return None
    m = re.search(r'href=["\']?(https?://[^"\'\s>]+)', html)
    if m:
        return m.group(1)
    m = re.search(r"https?://[^\s<>\"']+", html)
    return m.group(0) if m else None


def ymd(s: str | None) -> str | None:
    s = (s or "").strip()
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}" if re.fullmatch(r"\d{8}", s) else None


def strip_html(s: str | None) -> str | None:
    if not s:
        return None
    s = re.sub(r"<br\s*/?>", " ", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    return re.sub(r"\s+", " ", s).strip() or None
