"""후보 ↔ 프로그램 매칭 (이름·주관기관·지역). 수집 소스(TourAPI, 뉴스)가 함께 쓴다."""
from __future__ import annotations

import re

# 프로그램 이름 토큰 중 흔해서 매칭 근거가 못 되는 말
GENERIC = {
    "축제", "페스타", "페스티벌", "야행", "국가유산", "문화유산", "대한민국", "나이트", "야간", "프로그램",
    "투어", "시즌", "운영", "상설", "개장", "여행", "관광", "지역사랑", "휴가지원", "야간개장",
    "기행", "밤의", "한밤의", "페스타", "마켓", "콘서트",
}


def norm(s: str | None) -> str:
    """비교용 정규화: 공백·기호·연도·'제N회' 제거, 소문자."""
    if not s:
        return ""
    s = re.sub(r"<[^>]+>", "", s)                 # HTML 태그
    s = re.sub(r"제\s*\d+\s*회", "", s)
    s = re.sub(r"(19|20)\d{2}\s*년?", "", s)
    s = re.sub(r"[\s\W_]+", "", s, flags=re.UNICODE)
    return s.lower()


def program_terms(p: dict) -> tuple[list[str], list[str]]:
    """(전체 이름들, 의미 있는 토큰들)"""
    names = [p["name"]] + list(p.get("aliases") or [])
    full = [norm(n) for n in names if norm(n)]
    region_words = {p.get("region", {}).get("sido") or "", p.get("region", {}).get("sigungu") or ""}
    region_words |= {w[:-1] for w in region_words if w.endswith(("시", "군", "구")) and len(w) > 2}
    tokens = set()
    for n in names:
        for t in re.split(r"[\s·()\[\]'‘’\"!?,]+", n):
            t = t.strip()
            if len(t) >= 2 and t not in GENERIC and t not in region_words:
                tokens.add(norm(t))
    return full, sorted(t for t in tokens if len(t) >= 2)


# 여러 행사를 두루 주최해 매칭 근거가 못 되는 기관 (시·군·구청은 아래 규칙으로 제외)
GENERIC_ORGS = {"문화체육관광부", "한국관광공사", "국가유산청", "국가유산진흥원", "궁능유적본부", "문화재청"}


def organizer_core(org: str | None) -> list[str]:
    """'공주문화관광재단 (공주온밤)' → ['공주문화관광재단', '공주온밤']. 흔한 기관·지자체 이름은 뺀다."""
    if not org:
        return []
    parts = re.split(r"[()·,/]|주관|주최|\s", org)
    out = []
    for x in parts:
        n = norm(x)
        if len(n) < 4 or n in GENERIC_ORGS or re.search(r"(시|군|구|도)$", n):
            continue
        out.append(n)
    return out


SIDO_SHORT = {
    "서울특별시": "서울", "부산광역시": "부산", "대구광역시": "대구", "인천광역시": "인천", "광주광역시": "광주",
    "대전광역시": "대전", "울산광역시": "울산", "세종특별자치시": "세종", "경기도": "경기", "강원특별자치도": "강원",
    "충청북도": "충북", "충청남도": "충남", "전북특별자치도": "전북", "전라남도": "전남", "전남광주통합특별시": "전남",
    "경상북도": "경북", "경상남도": "경남", "제주특별자치도": "제주",
}


def same_region(p: dict, sido: str | None, sigungu: str | None) -> str | None:
    r = p.get("region") or {}
    if sigungu and r.get("sigungu") and r["sigungu"] == sigungu:
        return "같은 시군구"
    if sido and r.get("sido") and not r.get("sigungu") and SIDO_SHORT.get(sido, sido) == r["sido"]:
        return "같은 시도"
    return None


def match_programs(title: str, programs: list[dict], *, sponsors: list[str] | None = None,
                   sido: str | None = None, sigungu: str | None = None, top: int = 3) -> list[dict]:
    """후보 제목(+주최·주관, 지역)과 관련 있어 보이는 프로그램 목록. 점수 0~1.

    이름 일치 1.0 / 이름 일부 0.6 / 주관기관 +0.3 (주관기관만 맞으면 0.4) / 같은 지역 +0.1. 0.5 이상만.
    """
    nt = norm(title)
    ns = norm(" ".join(sponsors or []))
    out = []
    for p in programs:
        full, tokens = program_terms(p)
        score, why = 0.0, []
        if any(f and f in nt for f in full):
            score, why = 1.0, ["이름 일치"]
        else:
            hit = [t for t in tokens if t in nt]
            if hit:
                score, why = 0.6, [f"이름 일부 일치({', '.join(hit)})"]
        orgs = organizer_core(p.get("organizer"))
        if ns and any(o in ns for o in orgs):
            score = score + 0.3 if score else 0.4
            why.append("주관기관 일치")
        region = same_region(p, sido, sigungu)
        if score and region:
            score += 0.1
            why.append(region)
        if score >= 0.5:
            out.append({"id": p["id"], "name": p["name"], "score": round(min(score, 1.0), 2), "reason": " · ".join(why)})
    out.sort(key=lambda x: -x["score"])
    return out[:top]


def keyword_hits(text: str, keywords: list[str]) -> list[str]:
    nt = norm(text)
    hits = list(dict.fromkeys(k for k in keywords if norm(k) and norm(k) in nt))
    # '관광재단'처럼 다른 적중어('문화관광재단')에 포함되는 것은 뺀다
    return [h for h in hits if not any(norm(h) != norm(o) and norm(h) in norm(o) for o in hits)]
