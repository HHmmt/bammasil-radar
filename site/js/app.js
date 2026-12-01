import {
  STATUS, UNKNOWN, addDays, confidenceCls, diffDays, esc, fmtDay, fmtSession, isHiddenByDefault,
  isUrl, iso, nextKey, occurrences, or, parseDate, statusOf, todayDate, won,
} from "./lib.js";
import { candidateCard, isKnown } from "./inbox.js";

const $app = document.getElementById("app");
const TODAY = todayDate();
const HORIZON = 90;
let DB = null; // programs.json
let BY_ID = new Map();

// ---------------------------------------------------------------- ★ (localStorage)

const STAR_KEY = "bmr.stars";
const store = {
  get(k, fallback) {
    try {
      const v = localStorage.getItem(k);
      return v === null ? fallback : JSON.parse(v);
    } catch {
      return fallback;
    }
  },
  set(k, v) {
    try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* 저장 불가 환경 */ }
  },
};
let STARS = new Set();
const isStar = (id) => STARS.has(id);
function toggleStar(id) {
  STARS.has(id) ? STARS.delete(id) : STARS.add(id);
  store.set(STAR_KEY, [...STARS]);
}

// ---------------------------------------------------------------- 공통 조각

function badge(p) {
  const st = statusOf(p, TODAY);
  const s = STATUS[st.key];
  // 종료일을 모르는 진행중은 '?'로 표시
  const unsure = st.key === "ongoing" && st.occ && (st.occ.open_end || !st.occ.end_exact);
  return `<span class="badge ${s.cls}" ${unsure ? 'title="종료일 확인 필요"' : ""}>${s.label}${unsure ? "?" : ""}</span>`;
}

function starBtn(p) {
  const on = isStar(p.id);
  return `<button class="star ${on ? "on" : ""}" data-star="${esc(p.id)}" aria-pressed="${on}" aria-label="관심 표시">${on ? "★" : "☆"}</button>`;
}

function chips(p) {
  const out = [`<span class="chip cat-${esc(p.category)}">${esc(p.category_label)}</span>`];
  if (p.includes?.meal) out.push(`<span class="chip">🍽 식사</span>`);
  if (p.includes?.lodging) out.push(`<span class="chip">🛏 숙박</span>`);
  if (p.kid_friendly === true) out.push(`<span class="chip">👨‍👩‍👧 아이 OK</span>`);
  if (p.kid_friendly === false) out.push(`<span class="chip muted">아이 동반 불가</span>`);
  return out.join("");
}

function where(p) {
  const r = p.region || {};
  const name = [r.sido, r.sigungu].filter(Boolean).join(" ");
  const km = p.distance_km != null ? ` · 공주에서 ${Math.round(p.distance_km)}km` : "";
  return esc(name) + km;
}

function whenLine(p) {
  const st = statusOf(p, TODAY);
  if (st.key === "permanent") return "상설 운영";
  if (!st.occ) return "다음 일정 미정";
  const o = st.occ;
  const label = fmtSession(o, o.start.slice(0, 4) !== String(TODAY.getFullYear()));
  if (o.kind === "predicted") {
    return `<span class="pred">예상 ${esc(label)}</span> <span class="conf ${confidenceCls(o.prediction.confidence)}">신뢰도 ${esc(o.prediction.confidence)}</span>`;
  }
  return esc(label) + (o.note ? ` <span class="muted">· ${esc(o.note)}</span>` : "");
}

function card(p, extra = "") {
  return `
  <article class="card">
    <div class="card-top">${badge(p)} ${starBtn(p)}</div>
    <a class="card-link" href="#/p/${encodeURIComponent(p.id)}">
      <h3>${esc(p.name)}</h3>
      <p class="when">${whenLine(p)}</p>
      <p class="where">${where(p)}</p>
    </a>
    <div class="chips">${chips(p)}</div>
    ${extra}
  </article>`;
}

function emptyState(msg) {
  return `<p class="empty">${esc(msg)}</p>`;
}

// ---------------------------------------------------------------- 홈: 다가오는 일정

function viewHome() {
  const end = addDays(TODAY, HORIZON);
  const showHidden = store.get("bmr.showHeritage", false);
  const rows = [];
  for (const p of DB.programs) {
    if (!showHidden && isHiddenByDefault(p)) continue;
    const occ = occurrences(p).filter((o) => {
      const st = parseDate(o.start);
      const en = o.open_end || !o.end ? null : parseDate(o.end);
      return st <= end && (en === null || en >= TODAY);
    });
    if (!occ.length) continue;
    occ.sort((a, b) => a.start.localeCompare(b.start));
    rows.push({ p, occ });
  }
  rows.sort((a, b) => nextKey(a.p, TODAY).localeCompare(nextKey(b.p, TODAY)));

  // 90일 밖에서 가장 가까운 예상·확정 일정 (계획용)
  const later = DB.programs
    .filter((p) => (showHidden || !isHiddenByDefault(p)) && !rows.some((r) => r.p === p))
    .map((p) => ({ p, k: nextKey(p, TODAY) }))
    .filter((x) => x.k !== "9999" && x.k > iso(end))
    .sort((a, b) => a.k.localeCompare(b.k))
    .slice(0, 8);

  const list = rows.map(({ p, occ }) => {
    const more = occ.length > 1 ? `<p class="more">이 기간 회차 ${occ.length}개: ${occ.slice(0, 4).map((o) => esc(fmtSession(o))).join(", ")}${occ.length > 4 ? " …" : ""}</p>` : "";
    return card(p, more);
  }).join("");

  return `
  <section>
    <h2>다가오는 일정 <small>${fmtDay(TODAY, true)} ~ ${fmtDay(end)} (90일)</small></h2>
    ${list || emptyState("90일 안에 확정·예상된 일정이 없습니다.")}
  </section>
  <section>
    <h2>그다음 일정 <small>미리 계획하기</small></h2>
    <div class="compact">
      ${later.map(({ p }) => `<a class="row" href="#/p/${encodeURIComponent(p.id)}">${badge(p)}<span class="row-name">${esc(p.name)}</span><span class="row-when">${whenLine(p)}</span></a>`).join("") || emptyState("없음")}
    </div>
  </section>
  ${heritageToggle(showHidden)}`;
}

function heritageToggle(on) {
  return `<label class="toggle"><input type="checkbox" data-toggle-heritage ${on ? "checked" : ""}> 국가유산 야행도 보기</label>`;
}

// ---------------------------------------------------------------- 연간 타임라인

function viewTimeline() {
  const showHidden = store.get("bmr.showHeritage", false);
  const starOnly = store.get("bmr.tlStarOnly", false);
  const progs = DB.programs.filter((p) => !p.permanent && (showHidden || !isHiddenByDefault(p)) && (!starOnly || isStar(p.id)));

  // 프로그램별로 최근 두 해의 실적을 막대로
  const rows = progs.map((p) => {
    const eds = (p.editions || []).filter((e) => !e.canceled).slice(-2);
    const latestYear = eds.length ? eds[eds.length - 1].year : null;
    const bars = [];
    for (const e of eds) {
      for (const s of e.sessions) bars.push({ s, year: e.year, latest: e.year === latestYear });
    }
    const firstDoy = bars.length ? Math.min(...bars.filter((b) => b.latest).map((b) => doy(parseDate(b.s.start)))) : 999;
    return { p, bars, firstDoy, latestYear };
  }).filter((r) => r.bars.length).sort((a, b) => a.firstDoy - b.firstDoy);

  const todayPct = (doy(TODAY) / 365) * 100;
  const months = Array.from({ length: 12 }, (_, i) => `<span>${i + 1}</span>`).join("");
  const html = rows.map(({ p, bars, latestYear }) => {
    const segs = bars.map(({ s, year, latest }) => {
      const st = parseDate(s.start);
      const en = s.open_end || !s.end ? new Date(st.getFullYear(), 11, 31) : parseDate(s.end);
      // 해를 넘기면 12/31에서 자름
      const enc = en.getFullYear() > st.getFullYear() ? new Date(st.getFullYear(), 11, 31) : en;
      const left = (doy(st) / 365) * 100;
      const width = Math.max(((doy(enc) - doy(st) + 1) / 365) * 100, 0.9);
      const cls = ["bar", `cat-${p.category}`, latest ? "" : "old", s.start_exact ? "" : "approx", s.open_end ? "open" : ""].join(" ");
      const tip = `${year} ${fmtSession(s)}${s.note ? " · " + s.note : ""}`;
      return `<i class="${cls}" style="left:${left.toFixed(2)}%;width:${width.toFixed(2)}%" title="${esc(tip)}"></i>`;
    }).join("");
    const pred = p.prediction ? `<span class="conf ${confidenceCls(p.prediction.confidence)}">${p.prediction.year} 예상 ${esc(p.prediction.confidence)}</span>` : "";
    return `
    <a class="tl-row" href="#/p/${encodeURIComponent(p.id)}">
      <div class="tl-name">${isStar(p.id) ? "★ " : ""}${esc(p.name)} <small>${latestYear}${bars.some((b) => !b.latest) ? "·전년" : ""}</small> ${pred}</div>
      <div class="tl-track">${segs}<b class="today" style="left:${todayPct.toFixed(2)}%"></b></div>
    </a>`;
  }).join("");

  return `
  <section>
    <h2>연간 타임라인 <small>예년 개최 시기</small></h2>
    <div class="tl-opts">
      <label class="toggle"><input type="checkbox" data-tl-star ${starOnly ? "checked" : ""}> ★만</label>
      ${heritageToggle(showHidden)}
    </div>
    <div class="legend"><i class="bar cat-night_city"></i>최근 해 <i class="bar cat-night_city old"></i>그 전 해 <i class="bar cat-night_city approx"></i>날짜 미정(달만 앎) <b class="today-key"></b>오늘</div>
    <div class="tl">
      <div class="tl-months">${months}</div>
      ${html || emptyState("표시할 프로그램이 없습니다.")}
    </div>
    <p class="muted small">상설(통영 디피랑 등)은 목록에서 볼 수 있습니다.</p>
  </section>`;
}

function doy(d) {
  return Math.min(diffDays(d, new Date(d.getFullYear(), 0, 1)), 364);
}

// ---------------------------------------------------------------- 목록 + 필터

const DEFAULT_FILTER = { sido: "", cat: "", tag: "", meal: false, lodging: false, kid: false, price: "", dist: "", status: "", star: false, heritage: false, sort: "next" };

function viewList() {
  const f = { ...DEFAULT_FILTER, ...store.get("bmr.filter", {}) };
  const sidos = [...new Set(DB.programs.map((p) => p.region?.sido).filter(Boolean))].sort();
  const tags = [...new Set(DB.programs.flatMap((p) => p.tags || []))].sort();
  const opt = (v, label, cur) => `<option value="${esc(v)}" ${String(cur) === String(v) ? "selected" : ""}>${esc(label)}</option>`;

  let items = DB.programs.filter((p) => {
    if (!f.heritage && isHiddenByDefault(p) && f.cat !== "heritage_night") return false;
    if (f.sido && p.region?.sido !== f.sido) return false;
    if (f.cat && p.category !== f.cat) return false;
    if (f.tag && !(p.tags || []).includes(f.tag)) return false;
    if (f.meal && !p.includes?.meal) return false;
    if (f.lodging && !p.includes?.lodging) return false;
    if (f.kid && p.kid_friendly !== true) return false;
    if (f.price === "free" && p.price !== 0) return false;
    if (f.price && f.price !== "free" && (p.price == null || p.price > Number(f.price))) return false;
    if (f.dist && (p.distance_km == null || p.distance_km > Number(f.dist))) return false;
    if (f.status && statusOf(p, TODAY).key !== f.status) return false;
    if (f.star && !isStar(p.id)) return false;
    return true;
  });
  items.sort(f.sort === "dist"
    ? (a, b) => (a.distance_km ?? 1e9) - (b.distance_km ?? 1e9)
    : (a, b) => nextKey(a, TODAY).localeCompare(nextKey(b, TODAY)));

  return `
  <section>
    <h2>전체 목록 <small>${items.length}개</small></h2>
    <details class="filters" ${store.get("bmr.filterOpen", false) ? "open" : ""}>
      <summary>필터 · 정렬</summary>
      <form id="filter" class="filter-grid">
        <label>시도<select name="sido">${opt("", "전체", f.sido)}${sidos.map((s) => opt(s, s, f.sido)).join("")}</select></label>
        <label>유형<select name="cat">${opt("", "전체", f.cat)}${Object.entries(DB.categories).map(([k, v]) => opt(k, v, f.cat)).join("")}</select></label>
        <label>태그<select name="tag">${opt("", "전체", f.tag)}${tags.map((t) => opt(t, t, f.tag)).join("")}</select></label>
        <label>상태<select name="status">${opt("", "전체", f.status)}${Object.entries(STATUS).map(([k, v]) => opt(k, v.label, f.status)).join("")}</select></label>
        <label>참가비<select name="price">${opt("", "전체", f.price)}${opt("free", "무료", f.price)}${opt("30000", "3만원 이하", f.price)}${opt("100000", "10만원 이하", f.price)}</select></label>
        <label>공주에서<select name="dist">${opt("", "전체", f.dist)}${opt("60", "60km 이내", f.dist)}${opt("130", "130km 이내", f.dist)}${opt("200", "200km 이내", f.dist)}</select></label>
        <label>정렬<select name="sort">${opt("next", "다음 일정순", f.sort)}${opt("dist", "가까운 순", f.sort)}</select></label>
        <div class="checks">
          <label><input type="checkbox" name="meal" ${f.meal ? "checked" : ""}> 식사 포함</label>
          <label><input type="checkbox" name="lodging" ${f.lodging ? "checked" : ""}> 숙박 포함</label>
          <label><input type="checkbox" name="kid" ${f.kid ? "checked" : ""}> 아이 동반 가능</label>
          <label><input type="checkbox" name="star" ${f.star ? "checked" : ""}> ★만</label>
          <label><input type="checkbox" name="heritage" ${f.heritage ? "checked" : ""}> 국가유산 야행 포함</label>
        </div>
        <button type="button" class="link" data-reset-filter>필터 초기화</button>
      </form>
      <p class="muted small">참가비·거리 필터를 켜면 값이 '확인 필요'인 항목은 빠집니다.</p>
    </details>
    ${items.map((p) => card(p)).join("") || emptyState("조건에 맞는 프로그램이 없습니다.")}
  </section>`;
}

// ---------------------------------------------------------------- 상세

function link(label, url) {
  if (!url) return `<li>${esc(label)}: <span class="unknown">${UNKNOWN}</span></li>`;
  if (url.startsWith("tel:")) return `<li>${esc(label)}: <a href="${esc(url)}">${esc(url.slice(4))}</a></li>`;
  if (!isUrl(url)) return `<li>${esc(label)}: ${esc(url)}</li>`;
  return `<li>${esc(label)}: <a href="${esc(url)}" target="_blank" rel="noopener">${esc(url.replace(/^https?:\/\/(www\.)?/, "").slice(0, 40))}</a></li>`;
}

function shortUrl(s) {
  try {
    const u = new URL(s);
    const host = u.hostname.replace(/^(www|m|mobile|view)\./, "");
    const rest = (u.pathname + u.search).replace(/\/$/, "");
    return rest.length > 1 ? `${host}/…${rest.slice(-14)}` : host;
  } catch {
    return s.slice(0, 40);
  }
}

function sourceList(arr) {
  if (!arr || !arr.length) return "";
  return `<ul class="sources">${arr.map((s) => isUrl(s)
    ? `<li><a href="${esc(s)}" target="_blank" rel="noopener">${esc(shortUrl(s))}</a></li>`
    : `<li>${esc(s)}</li>`).join("")}</ul>`;
}

const val = (v) => (v === null || v === undefined || v === "" ? `<span class="unknown">${UNKNOWN}</span>` : esc(v));
const yn = (v, yes = "포함", no = "없음") => (v === true ? yes : v === false ? no : `<span class="unknown">${UNKNOWN}</span>`);

function viewDetail(id) {
  const p = BY_ID.get(id);
  if (!p) return emptyState("프로그램을 찾을 수 없습니다.");
  const st = statusOf(p, TODAY);
  const b = p.booking || {};
  const ch = p.channels || {};

  let plan = "";
  if (p.prediction) {
    const pr = p.prediction;
    plan = `
    <div class="box pred-box">
      <h3>${pr.year}년 예상 시기 <span class="conf ${confidenceCls(pr.confidence)}">신뢰도 ${esc(pr.confidence)}</span></h3>
      <ul>${pr.sessions.map((s) => `<li>${esc(fmtSession(s, true))}${s.note ? ` · ${esc(s.note)}` : ""}</li>`).join("")}</ul>
      <p class="muted small">근거: ${esc(pr.basis)}. 같은 달·같은 주차(n번째 요일)로 계산한 값이며, 공지가 뜨면 확정값으로 바뀝니다.</p>
    </div>`;
  } else if (st.occ && st.occ.kind === "confirmed") {
    const e = st.occ.edition;
    plan = `
    <div class="box">
      <h3>${e.year}년 확정 일정 ${e.label ? `<small>${esc(e.label)}</small>` : ""}</h3>
      <ul>${e.sessions.map((s) => `<li>${esc(fmtSession(s, true))}${s.note ? ` · ${esc(s.note)}` : ""}</li>`).join("")}</ul>
    </div>`;
  }

  const history = [...(p.editions || [])].reverse().map((e) => {
    const eb = e.booking || {};
    const bits = [];
    if (eb.method || b.method) bits.push(`모집: ${esc(eb.method || b.method)}`);
    if (eb.platform) bits.push(`예매처: ${esc(eb.platform)}`);
    if (eb.notice_date) bits.push(`공지 ${esc(eb.notice_date)}`);
    if (eb.opens) bits.push(`예약 ${esc(eb.opens)}${eb.closes ? " ~ " + esc(eb.closes) : ""}`);
    if (eb.sold_out_days != null) bits.push(`<strong>${esc(eb.sold_out_days)}일 만에 매진</strong>`);
    return `
    <div class="hist">
      <h4>${e.year}${e.label ? ` <small>${esc(e.label)}</small>` : ""}${e.canceled ? ' <span class="badge st-ended">취소</span>' : ""}</h4>
      <ul>${e.sessions.map((s) => `<li>${esc(fmtSession(s))}${s.time ? ` · ${esc(s.time)}` : ""}${s.place ? ` · ${esc(s.place)}` : ""}${s.note ? ` · ${esc(s.note)}` : ""}${s.distance_km != null ? ` <span class="muted">(${Math.round(s.distance_km)}km)</span>` : ""}</li>`).join("")}</ul>
      <p class="small">참가비: ${e.price != null ? won(e.price) : won(p.price)}${bits.length ? " · " + bits.join(" · ") : ""}</p>
      ${e.notes ? `<p class="small muted">${esc(e.notes)}</p>` : ""}
      ${sourceList(e.sources)}
    </div>`;
  }).join("");

  const mapLink = p.coords ? `<a href="https://www.openstreetmap.org/?mlat=${p.coords.lat}&mlon=${p.coords.lng}#map=13/${p.coords.lat}/${p.coords.lng}" target="_blank" rel="noopener">지도</a>` : "";

  return `
  <article class="detail">
    <a class="back" href="#/list">← 목록</a>
    <div class="card-top">${badge(p)} ${starBtn(p)}</div>
    <h2 class="title">${esc(p.name)}</h2>
    <p class="where">${where(p)} ${mapLink}</p>
    <div class="chips">${chips(p)}</div>
    ${plan}
    <dl class="info">
      <dt>주최·주관</dt><dd>${val(p.organizer)}</dd>
      <dt>지원</dt><dd>${val(p.sponsor)}</dd>
      <dt>참가비</dt><dd>${p.price != null ? won(p.price) : val(null)}${p.price_note ? ` <span class="muted">(${esc(p.price_note)})</span>` : ""}</dd>
      <dt>식사 / 숙박</dt><dd>${yn(p.includes?.meal)} / ${yn(p.includes?.lodging)}</dd>
      <dt>아이 동반</dt><dd>${yn(p.kid_friendly, "가능", "불가")}${p.age_limit ? ` · ${esc(p.age_limit)}` : ""}</dd>
      <dt>정원</dt><dd>${val(p.capacity)}</dd>
      <dt>모집 방식</dt><dd>${val(b.method)}${b.platform ? ` · ${esc(b.platform)}` : ""}</dd>
    </dl>
    <h3>공식 링크</h3>
    <ul class="links">
      ${link("홈페이지", ch.homepage)}
      ${link("인스타그램", ch.instagram)}
      ${link("예약", b.url)}
      ${link("전화", ch.phone ? "tel:" + ch.phone : null)}
    </ul>
    ${p.tips ? `<div class="box tip"><h3>예약 팁</h3><p>${esc(p.tips)}</p></div>` : ""}
    ${p.notes ? `<p class="notes">${esc(p.notes)}</p>` : ""}
    ${sourceList(p.sources)}
    <h3>연도별 이력</h3>
    ${history || emptyState("기록 없음")}
    <p class="muted small">마지막 확인: ${val(p.last_verified)}</p>
  </article>`;
}

// ---------------------------------------------------------------- ★ 관리

function viewStars() {
  const mine = DB.programs.filter((p) => isStar(p.id));
  const yaml = "watch:\n" + (mine.length ? mine.map((p) => `  - ${p.id}`).join("\n") : "  []");
  const repoEdit = DB.repo ? `https://github.com/${DB.repo}/edit/main/data/watchlist.yaml` : null;
  const icsHttp = new URL("calendar.ics", location.href.split("#")[0]).href;
  const icsWebcal = icsHttp.replace(/^https?:/, "webcal:");
  const synced = new Set(DB.watch || []);
  const same = mine.length === synced.size && mine.every((p) => synced.has(p.id));

  return `
  <section>
    <h2>★ 관심 프로그램 <small>${mine.length}개</small></h2>
    ${mine.map((p) => card(p)).join("") || emptyState("아직 없습니다. 카드의 ☆를 눌러 추가하세요.")}
  </section>
  <section class="box">
    <h3>캘린더 구독</h3>
    <p class="small">저장소의 <code>data/watchlist.yaml</code>에 있는 프로그램의 확정·예상 일정이 들어갑니다(30일·7일 전 알림 포함, 앱에 따라 무시될 수 있음).</p>
    <p><a class="btn" href="${esc(icsWebcal)}">휴대폰 캘린더에 구독</a> <button class="btn ghost" data-copy="${esc(icsHttp)}">주소 복사</button></p>
    <p class="small muted">구글 캘린더: 웹에서 '다른 캘린더 + → URL로 추가'에 주소 붙여넣기.</p>
  </section>
  <section class="box">
    <h3>★ 목록 내보내기 ${same ? '<span class="badge st-open">동기화됨</span>' : '<span class="badge st-closed">저장소와 다름</span>'}</h3>
    <p class="small">이 브라우저의 ★는 캘린더에 자동으로 들어가지 않습니다. 아래 내용을 복사해 <code>data/watchlist.yaml</code>에 덮어쓰세요.</p>
    <pre class="yaml">${esc(yaml)}</pre>
    <p><button class="btn" data-copy="${esc(yaml)}">YAML 복사</button>
    ${repoEdit ? `<a class="btn ghost" href="${esc(repoEdit)}" target="_blank" rel="noopener">GitHub에서 편집</a>` : `<span class="small muted">(data/config.yaml에 repo를 적으면 편집 링크가 생깁니다)</span>`}</p>
  </section>
  <p class="muted small">데이터 생성: ${esc(DB.generated_at)} · 기준일 ${iso(TODAY)}</p>`;
}

// ---------------------------------------------------------------- 새 소식 인박스

const IGN_KEY = "bmr.ignored";
let INBOX_OPEN = null; // {id, kind: 'edition'|'program', program, editUrl}
let CANDS = [];

function inboxState() {
  const ignored = new Set(store.get(IGN_KEY, []));
  const known = new Set(DB.known_sources || []);
  return { ignored, known };
}

function pendingCandidates() {
  const { ignored, known } = inboxState();
  const showHeritage = store.get("bmr.showHeritage", false);
  return CANDS.filter((c) => !ignored.has(c.id) && !isKnown(c, known) && (showHeritage || !c.heritage));
}

function viewInbox() {
  const { ignored, known } = inboxState();
  const opt = { ...{ src: "", showIgnored: false }, ...store.get("bmr.inboxOpt", {}) };
  const showHeritage = store.get("bmr.showHeritage", false);
  const knownCount = CANDS.filter((c) => isKnown(c, known)).length;
  const list = CANDS.filter((c) =>
    !isKnown(c, known) &&
    (opt.showIgnored || !ignored.has(c.id)) &&
    (showHeritage || !c.heritage) &&
    (!opt.src || (opt.src === "history" ? c.kind === "history" : c.source === opt.src && c.kind !== "history")));
  const programs = [...DB.programs].sort((a, b) => a.name.localeCompare(b.name, "ko"));
  const cards = list.map((c) => candidateCard(c, { programs, ignored, open: INBOX_OPEN, today: TODAY })).join("");
  const sel = (v, label) => `<option value="${v}" ${opt.src === v ? "selected" : ""}>${label}</option>`;

  return `
  <section>
    <h2>새 소식 <small>검토할 후보 ${pendingCandidates().length}개</small></h2>
    <p class="small muted">자동 수집(매일 아침)된 후보입니다. ①·②를 누르면 <code>programs.yaml</code>에 붙여 넣을 YAML이 나옵니다. 붙여 넣은 출처가 반영되면 다음 빌드부터 여기서 사라집니다(지금까지 ${knownCount}개 처리됨). 후보는 14일 뒤 자동 정리됩니다.</p>
    <div class="tl-opts">
      <label class="small">소스 <select data-inbox-src>${sel("", "전체")}${sel("tourapi", "TourAPI 새 행사")}${sel("history", "과거 개최 기록")}${sel("naver_news", "뉴스")}</select></label>
      <label class="toggle"><input type="checkbox" data-inbox-ign ${opt.showIgnored ? "checked" : ""}> 무시한 것도 보기</label>
      ${heritageToggle(showHeritage)}
    </div>
    ${cards || emptyState(CANDS.length ? "검토할 후보가 없습니다." : "아직 수집된 후보가 없습니다. API 키를 등록하면 매일 아침 채워집니다(README 참고).")}
    <p class="muted small">마지막 수집: ${esc(DB.cand_updated || "없음")}</p>
    ${reportLines(DB.cand_report)}
  </section>`;
}

function reportLines(rep) {
  if (!rep) return "";
  const label = { tourapi: "TourAPI 행사", naver_news: "네이버 뉴스" };
  const lines = Object.entries(label).map(([k, name]) => {
    const v = rep[k];
    if (v === undefined) return "";
    if (typeof v === "string") return `<li>${name}: ${esc(v)}</li>`;
    const body = k === "tourapi"
      ? `행사 ${v.events}건 확인 → 후보 ${v.candidates}건 (주최·주관 조회 ${v.detail_calls}회)`
      : `검색어 ${v.queries}개, 기사 ${v.articles}건 → ${v.kept}건`;
    return `<li>${name}: ${esc(body)}</li>`;
  }).join("");
  return `<ul class="small muted report">${lines}</ul>`;
}

function inboxAction(btn) {
  const id = btn.dataset.id;
  const act = btn.dataset.candAct;
  if (act === "ignore" || act === "unignore") {
    const ig = new Set(store.get(IGN_KEY, []));
    act === "ignore" ? ig.add(id) : ig.delete(id);
    // 이미 정리된 후보 id는 목록에서 뺀다
    store.set(IGN_KEY, [...ig].filter((x) => CANDS.some((c) => c.id === x)));
    if (INBOX_OPEN?.id === id) INBOX_OPEN = null;
    return;
  }
  const program = document.querySelector(`[data-cand-program="${CSS.escape(id)}"]`)?.value || null;
  if (INBOX_OPEN && INBOX_OPEN.id === id && INBOX_OPEN.kind === act && INBOX_OPEN.program === program) {
    INBOX_OPEN = null; // 같은 버튼 다시 누르면 닫기
    return;
  }
  const editUrl = DB.repo ? `https://github.com/${DB.repo}/edit/main/data/programs.yaml` : null;
  INBOX_OPEN = { id, kind: act, program, editUrl };
}

function updateInboxBadge() {
  const el = document.querySelector("[data-inbox-count]");
  if (!el) return;
  const n = DB ? pendingCandidates().length : 0;
  el.textContent = n > 99 ? "99+" : String(n);
  el.hidden = n === 0;
}

// ---------------------------------------------------------------- 라우터 · 이벤트

const ROUTES = [
  [/^#?\/?$/, () => viewHome(), "home"],
  [/^#\/timeline$/, () => viewTimeline(), "timeline"],
  [/^#\/list$/, () => viewList(), "list"],
  [/^#\/stars$/, () => viewStars(), "stars"],
  [/^#\/inbox$/, () => viewInbox(), "inbox"],
  [/^#\/p\/(.+)$/, (m) => viewDetail(decodeURIComponent(m[1])), "list"],
];

function render() {
  const h = location.hash || "#/";
  for (const [re, fn, tab] of ROUTES) {
    const m = h.match(re);
    if (m) {
      $app.innerHTML = fn(m);
      document.querySelectorAll("nav.tabs a").forEach((a) => a.classList.toggle("active", a.dataset.tab === tab));
      updateInboxBadge();
      return;
    }
  }
  $app.innerHTML = emptyState("페이지를 찾을 수 없습니다.");
}

document.addEventListener("click", async (ev) => {
  const t = ev.target.closest("[data-star],[data-copy],[data-reset-filter],[data-cand-act]");
  if (!t) return;
  ev.preventDefault();
  if (t.dataset.candAct) {
    inboxAction(t);
    const y = window.scrollY;
    render();
    window.scrollTo(0, y);
  } else if (t.dataset.star) {
    toggleStar(t.dataset.star);
    const y = window.scrollY;
    render();
    window.scrollTo(0, y);
  } else if (t.dataset.copy !== undefined) {
    try {
      await navigator.clipboard.writeText(t.dataset.copy);
      flash(t, "복사됨");
    } catch {
      flash(t, "복사 실패 — 직접 선택해 주세요");
    }
  } else if (t.hasAttribute("data-reset-filter")) {
    store.set("bmr.filter", {});
    render();
  }
});

document.addEventListener("change", (ev) => {
  const el = ev.target;
  if (el.matches("[data-toggle-heritage]")) store.set("bmr.showHeritage", el.checked);
  else if (el.matches("[data-tl-star]")) store.set("bmr.tlStarOnly", el.checked);
  else if (el.matches("[data-inbox-src]")) store.set("bmr.inboxOpt", { ...store.get("bmr.inboxOpt", {}), src: el.value });
  else if (el.matches("[data-inbox-ign]")) store.set("bmr.inboxOpt", { ...store.get("bmr.inboxOpt", {}), showIgnored: el.checked });
  else if (el.matches("[data-cand-program]")) {
    // 열린 '새 회차' 패널이 있으면 고른 프로그램으로 바로 갱신
    if (INBOX_OPEN?.id === el.dataset.candProgram && INBOX_OPEN.kind === "edition") INBOX_OPEN.program = el.value || null;
    else return;
  }
  else if (el.closest("#filter")) {
    const fd = new FormData(el.closest("#filter"));
    const f = { ...DEFAULT_FILTER };
    for (const k of Object.keys(DEFAULT_FILTER)) {
      f[k] = typeof DEFAULT_FILTER[k] === "boolean" ? fd.get(k) === "on" : fd.get(k) || "";
    }
    store.set("bmr.filter", f);
    store.set("bmr.filterOpen", true);
  } else return;
  render();
});

function flash(el, msg) {
  const old = el.textContent;
  el.textContent = msg;
  setTimeout(() => (el.textContent = old), 1500);
}

window.addEventListener("hashchange", () => {
  render();
  window.scrollTo(0, 0);
});

async function boot() {
  try {
    const [db, watch, cands] = await Promise.all([
      fetch("data/programs.json", { cache: "no-cache" }).then((r) => r.json()),
      fetch("data/watchlist.json", { cache: "no-cache" }).then((r) => r.json()).catch(() => ({ watch: [] })),
      fetch("data/candidates.json", { cache: "no-cache" }).then((r) => r.json()).catch(() => ({ items: [] })),
    ]);
    DB = { ...db, watch: watch.watch || [], cand_updated: cands.updated_at || null, cand_report: cands.report || null };
    CANDS = cands.items || [];
    BY_ID = new Map(DB.programs.map((p) => [p.id, p]));
    const saved = store.get(STAR_KEY, null);
    STARS = new Set((saved ?? DB.watch).filter((id) => BY_ID.has(id)));
    render();
  } catch (e) {
    $app.innerHTML = emptyState("데이터를 불러오지 못했습니다. scripts/build.py 를 먼저 실행했는지 확인하세요.");
    console.error(e);
  }
}
boot();
