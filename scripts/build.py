"""밤마실 레이더 데이터 빌드.

data/*.yaml 을 검증하고, 예상 시기·거리를 계산해 site/data/*.json 과 site/calendar.ics 를 만든다.

    python scripts/build.py                 # 오늘(KST) 기준
    python scripts/build.py --today 2026-12-01
    python scripts/build.py --check         # 검증만 (파일 안 씀)

사실 데이터는 만들어 내지 않는다. 원본에 없는 값은 null 그대로 두고,
'예상' 값은 반드시 근거(basis)와 신뢰도(confidence)를 함께 남긴다.
"""
from __future__ import annotations

import argparse
import calendar
import datetime as dt
import json
import math
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "site"
KST = dt.timezone(dt.timedelta(hours=9))

SPONSORS = {"문체부·관광공사", "국가유산청", "지자체", "기타"}
CATEGORIES = {
    "night_city": "야간관광 특화도시",
    "meal": "식사 포함 체험",
    "stay": "숙박 체류형",
    "support": "여행비 지원",
    "night_etc": "기타 야간 행사",
    "heritage_night": "국가유산 야행",
}
BOOKING_METHODS = {"선착순", "추첨", "추첨+선착순", "현장", "신청", "자유 참여"}
WEEKDAYS = ["월", "화", "수", "목", "금", "토", "일"]

PROGRAM_KEYS = {
    "id", "name", "aliases", "organizer", "sponsor", "category", "region", "tags", "includes",
    "kid_friendly", "age_limit", "price", "price_note", "capacity", "booking", "channels",
    "related", "permanent", "editions", "sources", "tips", "notes", "last_verified",
}
EDITION_KEYS = {"year", "label", "sessions", "price", "booking", "sources", "notes", "canceled"}
SESSION_KEYS = {"start", "end", "approx", "end_approx", "open_end", "weekdays", "time",
                "place", "sigungu", "note"}
EDITION_BOOKING_KEYS = {"method", "platform", "url", "notice_date", "opens", "closes",
                        "sold_out", "sold_out_days"}
FAR_FUTURE = dt.date(9999, 12, 31)


class DataError(Exception):
    pass


# ---------------------------------------------------------------------------
# 날짜 유틸
# ---------------------------------------------------------------------------

def nth_weekday(d: dt.date) -> tuple[int, int]:
    """(몇 번째, 요일) — 예: 2026-09-12 → (2, 5) = 둘째 토요일."""
    return (d.day - 1) // 7 + 1, d.weekday()


def same_nth_weekday(d: dt.date, year: int) -> dt.date:
    """d 와 같은 달·같은 n번째 요일인 year 년의 날짜. 다섯째가 없으면 그 달 마지막 해당 요일."""
    n, wd = nth_weekday(d)
    first = dt.date(year, d.month, 1)
    offset = (wd - first.weekday()) % 7
    day = 1 + offset + 7 * (n - 1)
    last_day = calendar.monthrange(year, d.month)[1]
    while day > last_day:
        day -= 7
    return dt.date(year, d.month, day)


def shift_date(d: dt.date, year: int, keep_edges: bool = True) -> dt.date:
    """기본은 같은 n번째 요일. 단 keep_edges 이면 1일·말일(예: '9/1~12/12 운영' 같은 시즌)은 날짜를 유지한다."""
    last_day = calendar.monthrange(d.year, d.month)[1]
    if keep_edges and (d.day == 1 or d.day == last_day):
        return dt.date(year, d.month, min(d.day, calendar.monthrange(year, d.month)[1]))
    return same_nth_weekday(d, year)


def parse_month(s: str) -> tuple[int, int]:
    """'2026-10' → (2026, 10)"""
    try:
        y, m = str(s).split("-")
        y, m = int(y), int(m)
        if not 1 <= m <= 12:
            raise ValueError
        return y, m
    except ValueError as e:
        raise DataError(f"월 값은 'YYYY-MM' 형식이어야 합니다: {s!r}") from e


def month_bounds(y: int, m: int) -> tuple[dt.date, dt.date]:
    return dt.date(y, m, 1), dt.date(y, m, calendar.monthrange(y, m)[1])


def doy_distance(a: dt.date, b: dt.date) -> int:
    """연도를 무시한 '연중 날짜' 차이(일)."""
    diff = abs(a.timetuple().tm_yday - b.timetuple().tm_yday)
    return min(diff, 365 - diff)


def kor_nth(d: dt.date) -> str:
    n, wd = nth_weekday(d)
    names = ["첫째", "둘째", "셋째", "넷째", "다섯째"]
    return f"{d.month}월 {names[n - 1]} {WEEKDAYS[wd]}요일"


# ---------------------------------------------------------------------------
# 세션 정규화
# ---------------------------------------------------------------------------

def norm_session(s: dict) -> dict:
    """원본 세션 → 계산용 세션.

    start/end 는 항상 채워지고(열린 종료는 end=None), 정확도 플래그가 붙는다.
      start_exact: 날짜까지 확정인가 (False 면 approx 달의 1일)
      end_exact:   종료일이 확정인가
      open_end:    종료일 미정(상설 전환 등)
    """
    st, en = s.get("start"), s.get("end")
    out = {k: v for k, v in s.items() if k not in ("start", "end")}
    if st is not None:
        out["start"], out["start_exact"] = st, True
    else:
        out["start"], out["start_exact"] = month_bounds(*parse_month(s["approx"]))[0], False
    if en is not None:
        out["end"], out["end_exact"] = en, True
    elif s.get("end_approx"):
        out["end"], out["end_exact"] = month_bounds(*parse_month(s["end_approx"]))[1], False
    elif s.get("open_end"):
        out["end"], out["end_exact"] = None, False
    elif st is not None:
        out["end"], out["end_exact"] = st, True
    else:
        out["end"], out["end_exact"] = month_bounds(*parse_month(s["approx"]))[1], False
    out["open_end"] = bool(s.get("open_end"))
    return out


def edition_sessions(edition: dict) -> list[dict]:
    return [norm_session(s) for s in edition.get("sessions") or []]


def edition_span(edition: dict) -> tuple[dt.date, dt.date] | None:
    ss = edition_sessions(edition)
    if not ss:
        return None
    return min(s["start"] for s in ss), max(s["end"] or FAR_FUTURE for s in ss)


# ---------------------------------------------------------------------------
# 검증
# ---------------------------------------------------------------------------

def _as_date(v, where: str, errors: list[str]):
    if v is None:
        return None
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    errors.append(f"{where}: 날짜는 YYYY-MM-DD 형식이어야 합니다 (받은 값: {v!r})")
    return None


def _unknown_keys(obj: dict, allowed: set, where: str, errors: list[str]):
    for k in obj:
        if k not in allowed:
            errors.append(f"{where}: 알 수 없는 항목 '{k}' (오타인지 확인하세요)")


def _month_ok(v, where, errors):
    try:
        return parse_month(v)
    except DataError as ex:
        errors.append(f"{where}: {ex}")
        return None


def validate(programs) -> list[str]:
    errors: list[str] = []
    if not isinstance(programs, list):
        return ["programs.yaml 최상위는 목록(- 로 시작하는 항목들)이어야 합니다"]
    seen = set()
    for i, p in enumerate(programs):
        where = f"programs[{i}]"
        if not isinstance(p, dict):
            errors.append(f"{where}: 항목이 객체가 아닙니다")
            continue
        pid = p.get("id")
        where = f"{pid or where}"
        _unknown_keys(p, PROGRAM_KEYS, where, errors)
        for req in ("id", "name", "category", "region"):
            if p.get(req) in (None, ""):
                errors.append(f"{where}: '{req}' 는 필수입니다")
        if pid in seen:
            errors.append(f"{where}: id 가 중복됩니다")
        seen.add(pid)
        if p.get("sponsor") is not None and p["sponsor"] not in SPONSORS:
            errors.append(f"{where}: sponsor 는 {sorted(SPONSORS)} 중 하나 (받은 값: {p['sponsor']!r})")
        if p.get("category") is not None and p["category"] not in CATEGORIES:
            errors.append(f"{where}: category 는 {sorted(CATEGORIES)} 중 하나")
        region = p.get("region") or {}
        if not isinstance(region, dict) or not region.get("sido"):
            errors.append(f"{where}: region.sido 는 필수입니다")
        v = p.get("price")
        if v is not None and (not isinstance(v, int) or isinstance(v, bool) or v < 0):
            errors.append(f"{where}: price 는 원 단위 정수(무료=0, 모르면 null)여야 합니다")
        if p.get("kid_friendly") not in (True, False, None):
            errors.append(f"{where}: kid_friendly 는 true / false / null")
        b = p.get("booking") or {}
        if b.get("method") is not None and b["method"] not in BOOKING_METHODS:
            errors.append(f"{where}: booking.method 는 {sorted(BOOKING_METHODS)} 중 하나")
        _as_date(p.get("last_verified"), f"{where}.last_verified", errors)
        eds = p.get("editions")
        if eds is None:
            eds = []
        if not isinstance(eds, list):
            errors.append(f"{where}: editions 는 목록이어야 합니다")
            continue
        if not eds and not p.get("permanent"):
            errors.append(f"{where}: editions 가 비어 있습니다 (상설 운영이면 permanent: true)")
        for j, e in enumerate(eds):
            ew = f"{where}.editions[{j}]"
            if not isinstance(e, dict):
                errors.append(f"{ew}: 객체가 아닙니다")
                continue
            _unknown_keys(e, EDITION_KEYS, ew, errors)
            year = e.get("year")
            if not isinstance(year, int):
                errors.append(f"{ew}: year(정수)는 필수입니다")
            if e.get("price") is not None and (not isinstance(e["price"], int) or e["price"] < 0):
                errors.append(f"{ew}: price 는 원 단위 정수여야 합니다")
            eb = e.get("booking") or {}
            _unknown_keys(eb, EDITION_BOOKING_KEYS, f"{ew}.booking", errors)
            if eb.get("method") is not None and eb["method"] not in BOOKING_METHODS:
                errors.append(f"{ew}.booking.method 는 {sorted(BOOKING_METHODS)} 중 하나")
            for k in ("notice_date", "opens", "closes"):
                _as_date(eb.get(k), f"{ew}.booking.{k}", errors)
            sessions = e.get("sessions")
            if not isinstance(sessions, list) or not sessions:
                errors.append(f"{ew}: sessions 가 비어 있습니다 (날짜를 모르면 approx: 'YYYY-MM')")
                continue
            for k, s in enumerate(sessions):
                sw = f"{ew}.sessions[{k}]"
                if not isinstance(s, dict):
                    errors.append(f"{sw}: 객체가 아닙니다")
                    continue
                _unknown_keys(s, SESSION_KEYS, sw, errors)
                st = _as_date(s.get("start"), f"{sw}.start", errors)
                en = _as_date(s.get("end"), f"{sw}.end", errors)
                if st is None and not s.get("approx"):
                    errors.append(f"{sw}: start 또는 approx 중 하나는 있어야 합니다")
                sy = st.year if st else None
                if s.get("approx"):
                    ym = _month_ok(s["approx"], f"{sw}.approx", errors)
                    sy = sy or (ym[0] if ym else None)
                if s.get("end_approx"):
                    _month_ok(s["end_approx"], f"{sw}.end_approx", errors)
                if s.get("open_end") not in (None, True, False):
                    errors.append(f"{sw}: open_end 는 true / false")
                if st and en and en < st:
                    errors.append(f"{sw}: end 가 start 보다 빠릅니다")
                if sy and isinstance(year, int) and sy != year:
                    errors.append(f"{sw}: 시작 연도가 edition year 와 다릅니다")
                for w in s.get("weekdays") or []:
                    if w not in WEEKDAYS:
                        errors.append(f"{sw}: weekdays 는 {WEEKDAYS} 중에서 고르세요")
    return errors


# ---------------------------------------------------------------------------
# 예상 시기
# ---------------------------------------------------------------------------

def _shift_session(s: dict, target: int) -> dict:
    dy = target - s["start"].year
    keep = {k: s.get(k) for k in ("weekdays", "time", "place", "sigungu", "note")}
    if s["start_exact"]:
        # 2주 이상 이어지는 '시즌'만 1일·말일을 날짜로 유지. 하루짜리 행사는 요일 기준.
        long_season = s["end"] is not None and (s["end"] - s["start"]).days >= 14
        st = shift_date(s["start"], target, keep_edges=long_season)
        if s["end_exact"]:
            en = st + (s["end"] - s["start"])
        else:
            en = month_bounds(s["end"].year + dy, s["end"].month)[1]
        return {**keep, "start": st, "end": en, "start_exact": True, "end_exact": s["end_exact"]}
    lo = month_bounds(target, s["start"].month)[0]
    hi = month_bounds(s["end"].year + dy, s["end"].month)[1]
    return {**keep, "start": lo, "end": hi, "start_exact": False, "end_exact": False}


def predict(program: dict, today: dt.date) -> dict | None:
    """직전 실적을 기준으로 '같은 달·같은 n번째 요일' 예상 일정을 만든다.

    - 상설(permanent)이거나 오늘 이후 회차가 이미 있으면 예상하지 않는다.
    - 기준 연도의 다음 해 예상일이 이미 지났으면 그다음 해로 넘긴다.
    """
    if program.get("permanent"):
        return None
    eds = sorted((e for e in program.get("editions") or [] if not e.get("canceled")),
                 key=lambda e: e["year"])
    if not eds:
        return None
    for e in eds:
        span = edition_span(e)
        if span and span[1] >= today:
            return None

    base = eds[-1]
    base_sessions = edition_sessions(base)
    target = base["year"] + 1
    while True:
        sessions = [_shift_session(s, target) for s in base_sessions]
        if max(s["end"] for s in sessions) >= today:
            break
        target += 1

    exact = [s for s in base_sessions if s["start_exact"]]
    if exact:
        first = min(s["start"] for s in exact)
        if len(base_sessions) > 1:
            basis = f"{base['year']}년 {len(base_sessions)}개 회차 기준 (첫 회 {first.isoformat()}, {kor_nth(first)})"
        else:
            basis = f"{first.isoformat()} 개최 기준 ({kor_nth(first)})"
        similar = 1
        for prev in reversed(eds[:-1]):
            pe = [s for s in edition_sessions(prev) if s["start_exact"]]
            if pe and doy_distance(min(s["start"] for s in pe), first) <= 21:
                similar += 1
            else:
                break
        if similar >= 2:
            confidence = "높음"
            basis += f" · {similar}년 연속 비슷한 시기"
        else:
            confidence = "보통"
    else:
        months = sorted({s["start"].month for s in base_sessions})
        basis = f"{base['year']}년 {', '.join(f'{m}월' for m in months)} 개최(날짜 미확인) 기준"
        confidence = "낮음"
    if target > base["year"] + 1:
        basis += f" · {target - 1}년 실적 없음(확인 필요)"
        if confidence == "높음":
            confidence = "보통"
    return {"year": target, "sessions": sessions, "basis": basis,
            "confidence": confidence, "base_year": base["year"]}


# ---------------------------------------------------------------------------
# 거리
# ---------------------------------------------------------------------------

def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lng1 = map(math.radians, a)
    lat2, lng2 = map(math.radians, b)
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 2 * 6371.0088 * math.asin(math.sqrt(h))


def resolve_coords(region: dict, places: dict):
    if region.get("lat") is not None and region.get("lng") is not None:
        return float(region["lat"]), float(region["lng"]), "프로그램 좌표"
    key = f"{region.get('sido')} {region['sigungu']}" if region.get("sigungu") else region.get("sido")
    p = (places.get("sigungu") or {}).get(key)
    if p and p.get("lat") is not None:
        return float(p["lat"]), float(p["lng"]), f"{p.get('label', key)} 좌표"
    return None


# ---------------------------------------------------------------------------
# ICS
# ---------------------------------------------------------------------------

def _ics_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> list[str]:
    """RFC 5545: 75 옥텟마다 줄바꿈(UTF-8 글자 중간에서 자르지 않음)."""
    out, cur, size = [], "", 0
    for ch in line:
        n = len(ch.encode("utf-8"))
        if size + n > (75 if not out else 74):
            out.append(cur)
            cur, size = "", 0
        cur += ch
        size += n
    out.append(cur)
    return [out[0]] + [" " + x for x in out[1:]]


def build_ics(programs_out: list[dict], watch_ids: list[str], today: dt.date, site_url: str | None) -> str:
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//bammasil-radar//KO", "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH", "X-WR-CALNAME:밤마실 레이더 ★", "X-WR-TIMEZONE:Asia/Seoul",
        "REFRESH-INTERVAL;VALUE=DURATION:PT12H", "X-PUBLISHED-TTL:PT12H",
    ]
    by_id = {p["id"]: p for p in programs_out}
    horizon = today - dt.timedelta(days=30)
    D = dt.date.fromisoformat

    def add_event(uid, start, end, summary, desc, alarms=True):
        ev = [
            "BEGIN:VEVENT", f"UID:{uid}@bammasil-radar", f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{start.strftime('%Y%m%d')}",
            f"DTEND;VALUE=DATE:{(end + dt.timedelta(days=1)).strftime('%Y%m%d')}",
            f"SUMMARY:{_ics_escape(summary)}", f"DESCRIPTION:{_ics_escape(desc)}", "TRANSP:TRANSPARENT",
        ]
        if alarms:
            for days in (30, 7):
                ev += ["BEGIN:VALARM", "ACTION:DISPLAY",
                       f"DESCRIPTION:{_ics_escape(f'{days}일 뒤: {summary}')}",
                       f"TRIGGER:-P{days}D", "END:VALARM"]
        ev.append("END:VEVENT")
        for line in ev:
            lines.extend(_fold(line))

    for pid in watch_ids:
        p = by_id.get(pid)
        if not p:
            continue
        link = f"{site_url.rstrip('/')}/#/p/{pid}" if site_url else ""
        for e in p["editions"]:
            if e.get("canceled"):
                continue
            for k, s in enumerate(e["sessions"]):
                if not s["start_exact"]:
                    continue  # 날짜 미정 회차는 캘린더에 넣지 않음
                st = D(s["start"])
                en = D(s["end"]) if s["end"] and s["end_exact"] else st
                if en < horizon:
                    continue
                extra = " · ".join(x for x in (s.get("place"), s.get("time")) if x)
                tail = "" if s["end_exact"] else " (종료일 확인 필요)"
                add_event(f"{pid}-{e['year']}-{k}", st, en,
                          p["name"] + (f" ({s['note']})" if s.get("note") else ""),
                          f"확정 일정{tail}. {extra}\n{link}".strip(), alarms=st > today)
            ob = (e.get("booking") or {}).get("opens")
            if ob and D(ob) >= horizon:
                add_event(f"{pid}-{e['year']}-opens", D(ob), D(ob), f"[예약 오픈] {p['name']}",
                          f"예약 시작일\n{link}".strip(), alarms=False)
        pr = p.get("prediction")
        if pr:
            for k, s in enumerate(pr["sessions"]):
                st, en = D(s["start"]), D(s["end"])
                if not s["start_exact"]:
                    en = st  # 달만 아는 예상은 그 달 1일 하루로 표시
                add_event(f"{pid}-pred-{pr['year']}-{k}", st, en,
                          f"[예상] {p['name']}" + ("" if s["start_exact"] else f" ({st.month}월 중)"),
                          f"예상 일정(신뢰도 {pr['confidence']}). 근거: {pr['basis']}\n공지 확인 필요\n{link}".strip())
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


# ---------------------------------------------------------------------------
# 메인
# ---------------------------------------------------------------------------

def _jsonable(o):
    if isinstance(o, (dt.date, dt.datetime)):
        return o.isoformat()
    raise TypeError(f"JSON 으로 바꿀 수 없는 값: {o!r}")


def to_json_obj(o):
    return json.loads(json.dumps(o, default=_jsonable, ensure_ascii=False))


def load_yaml(path: Path, default):
    if not path.exists():
        return default
    with path.open(encoding="utf-8") as f:
        v = yaml.safe_load(f)
    return default if v is None else v


def build(today: dt.date, write: bool = True) -> dict:
    programs = load_yaml(DATA / "programs.yaml", [])
    places = load_yaml(DATA / "places.yaml", {})
    watch = load_yaml(DATA / "watchlist.yaml", {}) or {}
    config = load_yaml(DATA / "config.yaml", {}) or {}

    errors = validate(programs)
    ids = {p.get("id") for p in programs if isinstance(p, dict)}
    watch_ids = watch.get("watch") or []
    for w in watch_ids:
        if w not in ids:
            errors.append(f"watchlist.yaml: 없는 프로그램 id '{w}'")
    for p in programs:
        for r in (p.get("related") or []) if isinstance(p, dict) else []:
            if r not in ids:
                errors.append(f"{p.get('id')}.related: 없는 프로그램 id '{r}'")
    if errors:
        raise DataError("\n".join(errors))

    origin = places.get("origin") or {}
    origin_xy = (origin.get("lat"), origin.get("lng"))

    out_programs = []
    for p in programs:
        q = dict(p)
        q["category_label"] = CATEGORIES[p["category"]]
        coords = resolve_coords(p.get("region") or {}, places)
        if coords and None not in origin_xy:
            q["coords"] = {"lat": coords[0], "lng": coords[1], "basis": coords[2]}
            q["distance_km"] = round(haversine_km(origin_xy, coords[:2]), 1)
        else:
            q["coords"], q["distance_km"] = None, None
        eds = []
        for e in sorted(p.get("editions") or [], key=lambda e: e["year"]):
            ne = dict(e)
            ne["sessions"] = edition_sessions(e)
            for s in ne["sessions"]:  # 세션별 지역(릴레이 행사)의 거리
                if s.get("sigungu"):
                    sido, _, sgg = s["sigungu"].partition(" ")
                    c = resolve_coords({"sido": sido, "sigungu": sgg}, places)
                    if c and None not in origin_xy:
                        s["distance_km"] = round(haversine_km(origin_xy, c[:2]), 1)
            eds.append(ne)
        q["editions"] = eds
        q["prediction"] = predict(p, today)
        out_programs.append(to_json_obj(q))

    # 인박스에서 '이미 등록됨'을 판단하기 위한 출처 목록 (URL, 'TourAPI contentid=…' 등)
    known = set()
    for p in programs:
        known.update(str(s) for s in p.get("sources") or [])
        for e in p.get("editions") or []:
            known.update(str(s) for s in e.get("sources") or [])

    result = {
        "generated_at": dt.datetime.now(KST).isoformat(timespec="seconds"),
        "known_sources": sorted(known),
        "build_today": today.isoformat(),
        "origin": origin,
        "repo": config.get("repo"),
        "categories": CATEGORIES,
        "programs": out_programs,
    }
    if write:
        (OUT / "data").mkdir(parents=True, exist_ok=True)
        (OUT / "data" / "programs.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        (OUT / "data" / "watchlist.json").write_text(
            json.dumps({"watch": watch_ids}, ensure_ascii=False), encoding="utf-8")
        cand_path = DATA / "candidates.json"
        cands = json.loads(cand_path.read_text(encoding="utf-8")) if cand_path.exists() else {"items": []}
        (OUT / "data" / "candidates.json").write_text(json.dumps(cands, ensure_ascii=False), encoding="utf-8")
        ics = build_ics(out_programs, watch_ids, today, config.get("site_url"))
        (OUT / "calendar.ics").write_text(ics, encoding="utf-8", newline="")
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--today", help="기준일 YYYY-MM-DD (기본: 오늘 KST)")
    ap.add_argument("--check", action="store_true", help="검증만 하고 파일은 쓰지 않음")
    args = ap.parse_args(argv)
    today = dt.date.fromisoformat(args.today) if args.today else dt.datetime.now(KST).date()
    try:
        res = build(today, write=not args.check)
    except DataError as e:
        print("데이터 오류:\n" + str(e), file=sys.stderr)
        return 1
    n = len(res["programs"])
    npred = sum(1 for p in res["programs"] if p["prediction"])
    print(f"OK: 프로그램 {n}개, 예상 일정 {npred}개 (기준일 {today})" + (" — 검증만" if args.check else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
