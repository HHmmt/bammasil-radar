// 새 소식 인박스: 자동 수집 후보 → YAML 조각 복사 / 무시
import { esc, isUrl, iso } from "./lib.js";

const SIDO_SHORT = {
  서울특별시: "서울", 부산광역시: "부산", 대구광역시: "대구", 인천광역시: "인천", 광주광역시: "광주",
  대전광역시: "대전", 울산광역시: "울산", 세종특별자치시: "세종", 경기도: "경기", 강원특별자치도: "강원",
  강원도: "강원", 충청북도: "충북", 충청남도: "충남", 전북특별자치도: "전북", 전라북도: "전북",
  전라남도: "전남", 전남광주통합특별시: "전남", 경상북도: "경북", 경상남도: "경남", 제주특별자치도: "제주",
};
const SOURCE_LABEL = { tourapi: "TourAPI 행사", naver_news: "뉴스" };

/** YAML 문자열 값 (JSON 문자열은 YAML의 큰따옴표 문자열과 호환) */
const q = (v) => (v === null || v === undefined || v === "" ? "null" : JSON.stringify(String(v)));

function sourceLines(c, indent) {
  const pad = " ".repeat(indent);
  const lines = [];
  if (c.url) lines.push(`${pad}- ${q(c.url)}`);
  if (c.source === "tourapi") lines.push(`${pad}- ${q(`TourAPI contentid=${c.id.split(":")[1]}`)}`);
  return lines.join("\n");
}

function sessionLine(c) {
  if (c.start) return `{start: ${c.start}${c.end && c.end !== c.start ? `, end: ${c.end}` : ""}${c.place ? `, place: ${q(c.place)}` : ""}}`;
  return `{start: 날짜확인필요}   # ← 기사에서 확인한 YYYY-MM-DD 로 바꾸세요(그대로 두면 빌드가 실패합니다)`;
}

function yearOf(c, today) {
  return c.start ? c.start.slice(0, 4) : String(today.getFullYear());
}

/** ① 기존 프로그램의 새 회차 (해당 프로그램 editions: 아래에 붙여 넣기) */
export function editionYaml(c, today) {
  const notes = c.source === "naver_news" ? `뉴스(${c.published})로 확인 — 날짜·참가비 확인 필요` : "TourAPI 행사정보로 확인 — 내용 확인 필요";
  return [
    `    - year: ${yearOf(c, today)}${c.start ? "" : "   # 확인"}`,
    `      sessions:`,
    `        - ${sessionLine(c)}`,
    c.source === "naver_news" ? `      booking: {notice_date: ${c.published}}   # 기사 날짜` : null,
    `      sources:`,
    sourceLines(c, 8),
    `      notes: ${q(notes)}`,
  ].filter(Boolean).join("\n");
}

function slug(c) {
  const base = c.source === "tourapi" ? `tourapi-${c.id.split(":")[1]}` : `new-${(c.published || "").replace(/-/g, "")}`;
  return base + (c.source === "tourapi" ? "" : "-" + c.id.slice(-4));
}

/** ② 새 프로그램 (programs.yaml 끝에 붙여 넣기) */
export function programYaml(c, today) {
  const [sidoFull, ...rest] = (c.region || "").split(" ");
  const sido = SIDO_SHORT[sidoFull] || sidoFull || null;
  const sigungu = rest.join(" ") || null;
  const name = c.title;
  return [
    `- id: ${slug(c)}   # 영문 소문자·하이픈으로 바꿔도 됨`,
    `  name: ${q(name)}   # 이름 다듬기`,
    `  organizer: ${q([...new Set(c.sponsors || [])].join(" / ") || null)}`,
    `  sponsor: null`,
    `  category: night_etc   # night_city | meal | stay | support | night_etc | heritage_night`,
    `  region: {sido: ${q(sido)}, sigungu: ${q(sigungu)}, lat: null, lng: null}`,
    `  tags: []`,
    `  includes: {meal: null, lodging: null}`,
    `  kid_friendly: null`,
    `  age_limit: ${q(c.age_text || null)}`,
    `  price: null`,
    `  price_note: ${q(c.price_text || null)}`,
    `  capacity: null`,
    `  booking: {method: null, platform: ${q(c.booking_text || null)}, url: null}`,
    `  channels: {homepage: ${c.source === "tourapi" && c.url ? q(c.url) : "null"}, instagram: null, phone: ${q(c.tel || null)}}`,
    `  editions:`,
    editionYaml(c, today),
    `  tips: null`,
    `  notes: null`,
    `  last_verified: ${iso(today)}`,
  ].join("\n");
}

export function isKnown(c, known) {
  if (c.url && known.has(c.url)) return true;
  if (c.source === "tourapi" && known.has(`TourAPI contentid=${c.id.split(":")[1]}`)) return true;
  return false;
}

export function candidateCard(c, { programs, ignored, open, today }) {
  const meta = [];
  if (c.start) meta.push(`📅 ${esc(c.start)}${c.end && c.end !== c.start ? " ~ " + esc(c.end) : ""}`);
  if (c.published) meta.push(`📰 ${esc(c.published)} 기사`);
  if (c.region) meta.push(`📍 ${esc(c.region)}`);
  if (c.place) meta.push(esc(c.place));
  const facts = [];
  if (c.sponsors?.length) facts.push(`주최·주관: ${esc([...new Set(c.sponsors)].join(" / "))}`);
  if (c.price_text) facts.push(`요금: ${esc(c.price_text)}`);
  if (c.booking_text) facts.push(`예매: ${esc(c.booking_text)}`);
  const rel = (c.related || []).map((r) =>
    `<li><a href="#/p/${encodeURIComponent(r.id)}">${esc(r.name)}</a> <span class="muted">${Math.round(r.score * 100)}% · ${esc(r.reason)}</span></li>`).join("");
  const options = `<option value="">— 프로그램 고르기 —</option>` +
    programs.map((p) => `<option value="${esc(p.id)}" ${c.related?.[0]?.id === p.id ? "selected" : ""}>${esc(p.name)}</option>`).join("");
  const isIgnored = ignored.has(c.id);

  let panel = "";
  if (open?.id === c.id && open.kind === "edition" && !open.program) {
    panel = `<div class="yaml-panel"><p class="small unknown">위에서 연결할 프로그램을 먼저 고르세요.</p></div>`;
  } else if (open?.id === c.id) {
    const yaml = open.kind === "program" ? programYaml(c, today) : editionYaml(c, today);
    const prog = programs.find((p) => p.id === open.program);
    const target = open.kind === "program"
      ? "<code>data/programs.yaml</code> 맨 끝에 붙여 넣으세요."
      : `<code>data/programs.yaml</code>에서 <b>${esc(prog?.name || "")}</b>의 <code>editions:</code> 목록 끝에 붙여 넣으세요.` +
        (prog && !(prog.editions || []).length ? " (지금 <code>editions: []</code>이면 <code>[]</code>를 지우고 다음 줄에 붙여 넣으세요.)" : "");
    panel = `
      <div class="yaml-panel">
        <p class="small">${target} 자동으로 채운 값은 원문을 보고 꼭 확인하세요.</p>
        <pre class="yaml">${esc(yaml)}</pre>
        <p><button class="btn" data-copy="${esc(yaml)}">YAML 복사</button>
        ${open.editUrl ? `<a class="btn ghost" href="${esc(open.editUrl)}" target="_blank" rel="noopener">GitHub에서 편집</a>` : ""}</p>
      </div>`;
  }

  return `
  <article class="card cand ${isIgnored ? "ignored" : ""}" id="c-${esc(c.id)}">
    <div class="card-top">
      <span>
        ${c.kind === "history"
          ? `<span class="chip hist-chip">📜 ${esc((c.start || "").slice(0, 4))} 개최 기록</span>`
          : `<span class="chip">${esc(SOURCE_LABEL[c.source] || c.source)}</span>`}
        ${c.priority ? '<span class="badge st-open">우선</span>' : ""}
        ${c.updated ? '<span class="badge st-announced">변경</span>' : ""}
        ${c.heritage ? '<span class="badge st-ended">국가유산 야행</span>' : ""}
      </span>
      <span class="muted small">${esc(c.first_seen || "")}</span>
    </div>
    <h3>${isUrl(c.url) ? `<a href="${esc(c.url)}" target="_blank" rel="noopener">${esc(c.title)} ↗</a>` : esc(c.title)}</h3>
    ${meta.length ? `<p class="small">${meta.join(" · ")}</p>` : ""}
    ${c.summary ? `<p class="small muted">${esc(c.summary)}</p>` : ""}
    ${facts.length ? `<p class="small">${facts.join("<br>")}</p>` : ""}
    <div class="chips">${(c.matched || []).map((m) => `<span class="chip">${esc(m)}</span>`).join("")}</div>
    ${rel ? `<p class="small" style="margin:8px 0 0">관련 있어 보이는 프로그램</p><ul class="rel">${rel}</ul>` : ""}
    <div class="cand-actions">
      <label class="small">새 회차로 연결할 프로그램
        <select data-cand-program="${esc(c.id)}">${options}</select></label>
      <div class="btn-row">
        <button class="btn" data-cand-act="edition" data-id="${esc(c.id)}">① 새 회차로 연결</button>
        <button class="btn ghost" data-cand-act="program" data-id="${esc(c.id)}">② 새 프로그램</button>
        <button class="btn ghost" data-cand-act="${isIgnored ? "unignore" : "ignore"}" data-id="${esc(c.id)}">${isIgnored ? "무시 취소" : "③ 무시"}</button>
      </div>
    </div>
    ${panel}
  </article>`;
}
