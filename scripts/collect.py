"""자동 수집: 외부 소스에서 후보를 모아 data/candidates.json 에 합친다.

    python scripts/collect.py                       # .env 또는 환경변수의 키로 실제 호출
    python scripts/collect.py --mock tests/fixtures/tourapi --data-dir <임시폴더>   # 목업
    python scripts/collect.py --dry-run             # 결과만 출력, 파일은 안 씀

키가 없는 소스는 건너뛴다(실패로 처리하지 않음). 인스타그램 등 SNS는 수집하지 않는다.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from match import keyword_hits, match_programs, norm, organizer_core  # noqa: E402
from sources import naver_news, tourapi  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
KST = dt.timezone(dt.timedelta(hours=9))
KEEP_DAYS = 14        # 인박스 후보 보관 기간
KEEP_DAYS_HISTORY = 120   # '과거 기록' 후보는 천천히 검토하도록 더 오래 둔다
SEEN_DAYS = 400       # 한 번 본 후보를 다시 올리지 않는 기간


def load_env(path: Path):
    """아주 단순한 .env 읽기 (KEY=VALUE). 이미 있는 환경변수는 덮어쓰지 않는다."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def read_json(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def write_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- TourAPI

def collect_tourapi(fetch, programs: list[dict], kw: dict, today: dt.date, intro_cache: dict, *,
                    start: dt.date | None = None, end: dt.date | None = None,
                    archive: dict | None = None, max_detail_override: int | None = None) -> tuple[list[dict], dict]:
    """기본은 오늘~12개월 행사. start/end 를 주면 그 기간(과거 기록 가져오기)."""
    cfg = kw.get("tourapi") or {}
    title_kw = list(cfg.get("title_keywords") or [])
    names = [n for p in programs for n in [p["name"], *(p.get("aliases") or [])]]
    org_kw = list(cfg.get("organizer_keywords") or [])
    # 프로그램 주최·주관은 '부산시·부산관광공사' → '부산관광공사'처럼 나눠서 비교 (너무 짧은 '부산시' 등은 빠짐)
    org_kw += [o for p in programs for o in organizer_core(p.get("organizer"))]
    heritage_kw = list(cfg.get("heritage_keywords") or [])
    watch = set(cfg.get("watch_regions") or [])
    max_detail = int(cfg.get("max_detail_calls") or 80)
    priority_kw = list(kw.get("priority_keywords") or [])

    if max_detail_override is not None:
        max_detail = max_detail_override
    start = (start or today).strftime("%Y%m%d")
    end = (end or today + dt.timedelta(days=365)).strftime("%Y%m%d")
    events = tourapi.list_festivals(fetch, start, end)
    regions = tourapi.ldong_names(fetch)
    stats = {"events": len(events), "detail_calls": 0, "detail_cached": 0, "candidates": 0, "archived_new": 0}

    out = []
    t = today.isoformat()
    for ev in events:
        cid = str(ev.get("contentid") or "")
        if not cid:
            continue
        title = ev.get("title") or ""
        sido, sgg = regions.get((str(ev.get("lDongRegnCd") or ""), str(ev.get("lDongSignguCd") or "")), ("", ""))
        if archive is not None:
            # TourAPI는 지난 행사를 지우므로 모든 행사를 저장소에 남겨 해마다 이력이 쌓이게 한다
            rec = archive.get(cid)
            archive[cid] = {
                "title": title,
                "start": tourapi.ymd(ev.get("eventstartdate")),
                "end": tourapi.ymd(ev.get("eventenddate")),
                "region": " ".join(x for x in (sido, sgg) if x) or None,
                "addr": ev.get("addr1") or None,
                "lcls": ev.get("lclsSystm3") or None,
                "modified": ev.get("modifiedtime"),
                "first_seen": rec["first_seen"] if rec else t,
                "last_seen": t,
            }
            if rec is None:
                stats["archived_new"] += 1
        hits = keyword_hits(title, title_kw + names)
        heritage = bool(keyword_hits(title, heritage_kw))
        in_watch = sgg in watch or any(sido.startswith(w) for w in watch)

        intro = {}
        if hits or heritage or in_watch:
            key = f"{cid}:{ev.get('modifiedtime')}"
            if key in intro_cache:
                intro = intro_cache[key]
                stats["detail_cached"] += 1
            elif stats["detail_calls"] < max_detail:
                intro = tourapi.festival_intro(fetch, cid)
                intro_cache[key] = {k: intro.get(k) for k in (
                    "sponsor1", "sponsor2", "eventplace", "eventhomepage", "bookingplace",
                    "usetimefestival", "playtime", "agelimit")}
                intro = intro_cache[key]
                stats["detail_calls"] += 1
        sponsors = [s for s in (intro.get("sponsor1"), intro.get("sponsor2")) if s]
        org_hits = keyword_hits(" ".join(sponsors), org_kw) if sponsors else []
        if not (hits or org_hits or heritage):
            continue

        related = match_programs(title, programs, sponsors=sponsors, sido=sido or None, sigungu=sgg or None)
        ev_end = tourapi.ymd(ev.get("eventenddate"))
        # 지난 행사(과거 기록)는 제목이 맞거나 기존 프로그램과 관련이 확인된 것만 남긴다
        if ev_end and ev_end < t and not (hits or heritage or related):
            continue
        matched = [f"제목: {h}" for h in hits] + [f"주관: {h}" for h in org_hits]
        if heritage and not hits:
            matched.append("국가유산 야행")
        out.append({
            "id": f"tourapi:{cid}",
            "source": "tourapi",
            # 이미 끝난 행사는 '과거 기록'(예상 시기의 근거), 아니면 '새 소식'
            "kind": "history" if ev_end and ev_end < t else "new",
            "title": title,
            "url": tourapi.first_href(intro.get("eventhomepage")),
            "start": tourapi.ymd(ev.get("eventstartdate")),
            "end": tourapi.ymd(ev.get("eventenddate")),
            "region": " ".join(x for x in (sido, sgg) if x) or None,
            "address": " ".join(x for x in (ev.get("addr1"), ev.get("addr2")) if x) or None,
            "place": tourapi.strip_html(intro.get("eventplace")),
            "tel": ev.get("tel") or None,
            "sponsors": sponsors,
            "price_text": tourapi.strip_html(intro.get("usetimefestival")),
            "booking_text": tourapi.strip_html(intro.get("bookingplace")),
            "age_text": tourapi.strip_html(intro.get("agelimit")),
            "lat": float(ev["mapy"]) if ev.get("mapy") else None,
            "lng": float(ev["mapx"]) if ev.get("mapx") else None,
            "heritage": heritage,
            "priority": bool(keyword_hits(title, priority_kw)),
            "matched": matched,
            "related": related,
            "modified": ev.get("modifiedtime"),
        })
    stats["candidates"] = len(out)
    return out, stats


# ---------------------------------------------------------------- 네이버 뉴스

def collect_naver(search, programs: list[dict], kw: dict, now: dt.datetime) -> tuple[list[dict], dict]:
    cfg = kw.get("naver") or {}
    days = int(cfg.get("recent_days") or 7)
    since = now - dt.timedelta(days=days)
    topic_queries = list(cfg.get("queries") or [])
    # 프로그램 이름 검색은 이름이 실제로 들어간 기사만 남긴다(‘한산한 밤’ 같은 흔한 말 대비)
    name_queries = {p["name"]: p for p in programs} if cfg.get("program_names", True) else {}
    heritage_kw = list((kw.get("tourapi") or {}).get("heritage_keywords") or [])
    priority_kw = list(kw.get("priority_keywords") or [])

    by_url: dict[str, dict] = {}
    stats = {"queries": 0, "articles": 0, "kept": 0, "dropped_name_mismatch": 0}
    for q in topic_queries + [n for n in name_queries if n not in topic_queries]:
        stats["queries"] += 1
        for it in naver_news.recent_items(search, q, since):
            stats["articles"] += 1
            title, desc = naver_news.clean(it.get("title")), naver_news.clean(it.get("description"))
            if q in name_queries:
                p = name_queries[q]
                names = [p["name"], *(p.get("aliases") or [])]
                if not any(norm(n) in norm(title + " " + desc) for n in names):
                    stats["dropped_name_mismatch"] += 1
                    continue
            url = (it.get("originallink") or it.get("link") or "").strip()
            if not url:
                continue
            cid = naver_news.url_id(url)
            if cid in by_url:
                if f"검색어: {q}" not in by_url[cid]["matched"]:
                    by_url[cid]["matched"].append(f"검색어: {q}")
                continue
            text = f"{title} {desc}"
            by_url[cid] = {
                "id": cid,
                "source": "naver_news",
                "title": title,
                "url": url,
                "naver_link": it.get("link") if it.get("link") != url else None,
                "summary": desc,
                "published": it["_pub"].astimezone(KST).date().isoformat(),
                "start": None,
                "end": None,
                "region": None,
                "heritage": bool(keyword_hits(text, heritage_kw)),
                "priority": bool(keyword_hits(text, priority_kw)),
                "matched": [f"검색어: {q}"],
                "related": match_programs(text, programs),
                "modified": None,
            }
    stats["kept"] = len(by_url)
    return list(by_url.values()), stats


# ---------------------------------------------------------------- 합치기

def fingerprint(item: dict) -> str:
    return hashlib.sha1(f"{item.get('modified')}|{item.get('start')}|{item.get('end')}|{item.get('title')}".encode()).hexdigest()[:12]


def merge(existing: dict, new_items: list[dict], seen: dict, today: dt.date) -> tuple[dict, dict, dict]:
    """기존 후보 + 새 후보. 이미 본 것은 다시 올리지 않고, 내용이 바뀐 것만 '변경'으로 다시 올린다."""
    t = today.isoformat()
    items = {c["id"]: c for c in existing.get("items", [])}
    added = updated = 0
    for it in new_items:
        fp = fingerprint(it)
        prev = seen.get(it["id"])
        if it["id"] in items:                      # 인박스에 아직 있음 → 내용만 갱신
            old = items[it["id"]]
            changed = old.get("fp") != fp
            items[it["id"]] = {**it, "fp": fp, "first_seen": old["first_seen"], "last_seen": t,
                               "updated": old.get("updated", False) or changed}
        elif prev is None:                          # 처음 본 후보
            items[it["id"]] = {**it, "fp": fp, "first_seen": t, "last_seen": t, "updated": False}
            added += 1
        elif prev.get("fp") != fp:                  # 예전에 봤는데 내용이 바뀜
            items[it["id"]] = {**it, "fp": fp, "first_seen": t, "last_seen": t, "updated": True}
            updated += 1
        seen[it["id"]] = {"fp": fp, "date": t}

    cutoff = (today - dt.timedelta(days=KEEP_DAYS)).isoformat()
    cutoff_h = (today - dt.timedelta(days=KEEP_DAYS_HISTORY)).isoformat()
    kept = [c for c in items.values() if c["first_seen"] >= (cutoff_h if c.get("kind") == "history" else cutoff)]
    pruned = len(items) - len(kept)
    kept.sort(key=lambda c: (not c.get("priority"), -(c["related"][0]["score"] if c.get("related") else 0),
                             c["first_seen"]), reverse=False)
    seen_cut = (today - dt.timedelta(days=SEEN_DAYS)).isoformat()
    seen = {k: v for k, v in seen.items() if v["date"] >= seen_cut}
    stats = {"added": added, "updated": updated, "pruned": pruned, "inbox": len(kept)}
    return {"updated_at": dt.datetime.now(KST).isoformat(timespec="seconds"), "items": kept}, seen, stats


# ---------------------------------------------------------------- 메인

def main(argv=None):
    ap = argparse.ArgumentParser(description="밤마실 레이더 자동 수집")
    ap.add_argument("--today", help="기준일 YYYY-MM-DD (기본: 오늘 KST)")
    ap.add_argument("--data-dir", default=str(ROOT / "data"), help="candidates.json 등을 읽고 쓸 폴더")
    ap.add_argument("--mock", help="목업 응답 폴더 (tourapi/, naver/ 하위 폴더). 키 없이 테스트")
    ap.add_argument("--dry-run", action="store_true", help="파일을 쓰지 않음")
    ap.add_argument("--backfill", type=int, metavar="YEAR",
                    help="TourAPI에 남아 있는 YEAR년 행사 전체를 보관하고, 키워드에 맞는 것을 '과거 기록' 후보로 올림")
    ap.add_argument("--max-detail", type=int, help="주최·주관 상세 조회 최대 횟수 (backfill 기본 200)")
    args = ap.parse_args(argv)

    load_env(ROOT / ".env")
    today = dt.date.fromisoformat(args.today) if args.today else dt.datetime.now(KST).date()
    data = Path(args.data_dir)
    programs = yaml.safe_load((ROOT / "data" / "programs.yaml").read_text(encoding="utf-8")) or []
    kw = yaml.safe_load((ROOT / "data" / "keywords.yaml").read_text(encoding="utf-8")) or {}
    cache_path = data / "cache" / "tourapi_intro.json"
    intro_cache = read_json(cache_path, {})
    archive_path = data / "archive" / "tourapi_events.json"
    archive = read_json(archive_path, {})
    existing = read_json(data / "candidates.json", {"items": []})

    new_items, report = [], {}
    if args.mock:
        fetch = tourapi.mock_fetcher(Path(args.mock) / "tourapi")
    elif os.environ.get("TOURAPI_SERVICE_KEY"):
        fetch = tourapi.http_fetcher(os.environ["TOURAPI_SERVICE_KEY"])
    else:
        fetch = None
        report["tourapi"] = "건너뜀: TOURAPI_SERVICE_KEY 없음"

    if args.backfill:
        if not fetch:
            print("TOURAPI_SERVICE_KEY 가 없어 backfill 을 할 수 없습니다.", file=sys.stderr)
            return 1
        y = args.backfill
        items, st = collect_tourapi(fetch, programs, kw, today, intro_cache,
                                    start=dt.date(y, 1, 1), end=dt.date(y, 12, 31), archive=archive,
                                    max_detail_override=args.max_detail or 200)
        new_items += items
        # 매일 수집 요약은 그대로 두고 backfill 결과만 덧붙인다
        report = {**(existing.get("report") or {}), f"tourapi_backfill_{y}": st}
        search = None
    elif fetch:
        try:
            items, st = collect_tourapi(fetch, programs, kw, today, intro_cache, archive=archive,
                                        max_detail_override=args.max_detail)
            new_items += items
            report["tourapi"] = st
        except tourapi.TourApiError as e:
            report["tourapi"] = f"실패: {e}"

    if args.backfill:
        pass
    elif args.mock:
        search = naver_news.mock_searcher(Path(args.mock) / "naver", norm)
    elif os.environ.get("NAVER_CLIENT_ID") and os.environ.get("NAVER_CLIENT_SECRET"):
        search = naver_news.http_searcher(os.environ["NAVER_CLIENT_ID"], os.environ["NAVER_CLIENT_SECRET"])
    else:
        search = None
        report["naver_news"] = "건너뜀: NAVER_CLIENT_ID / NAVER_CLIENT_SECRET 없음"
    if search:
        now = dt.datetime.combine(today, dt.time(7, 0), KST) if args.today else dt.datetime.now(KST)
        try:
            items, st = collect_naver(search, programs, kw, now)
            new_items += items
            report["naver_news"] = st
        except naver_news.NaverError as e:
            report["naver_news"] = f"실패: {e}"

    seen = read_json(data / "seen.json", {})
    merged, seen, mstats = merge(existing, new_items, seen, today)
    report["merge"] = mstats
    merged["report"] = report   # 인박스 화면에 '마지막 수집 결과'로 표시

    if not args.dry_run:
        write_json(data / "candidates.json", merged)
        write_json(data / "seen.json", seen)
        # 캐시는 최근 것만 (600개)
        write_json(cache_path, dict(list(intro_cache.items())[-600:]))
        write_json(archive_path, dict(sorted(archive.items())))
    print(json.dumps(report, ensure_ascii=False, indent=1))
    failed = [k for k, v in report.items() if isinstance(v, str) and v.startswith("실패")]
    return 1 if failed and not new_items else 0


if __name__ == "__main__":
    sys.exit(main())
