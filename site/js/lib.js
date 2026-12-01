// 날짜·상태 계산과 서식 유틸 (DOM 없음)

export const WEEK = ["일", "월", "화", "수", "목", "금", "토"];
export const UNKNOWN = "확인 필요";
const DAY = 86400000;

export function parseDate(s) {
  if (!s) return null;
  const [y, m, d] = s.split("-").map(Number);
  return new Date(y, m - 1, d);
}
export function iso(d) {
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}
export const addDays = (d, n) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);
export const diffDays = (a, b) => Math.round((a - b) / DAY);

export function todayDate() {
  const q = new URLSearchParams(location.search).get("today"); // 테스트용 ?today=YYYY-MM-DD
  if (q && /^\d{4}-\d{2}-\d{2}$/.test(q)) return parseDate(q);
  const n = new Date();
  return new Date(n.getFullYear(), n.getMonth(), n.getDate());
}

export function esc(v) {
  return String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
export const isUrl = (s) => typeof s === "string" && /^https?:\/\//.test(s);
export const or = (v, fallback = UNKNOWN) => (v === null || v === undefined || v === "" ? fallback : v);

export function fmtDay(d, withYear = false) {
  return `${withYear ? d.getFullYear() + ". " : ""}${d.getMonth() + 1}/${d.getDate()}(${WEEK[d.getDay()]})`;
}

/** 세션 하나를 사람이 읽는 기간으로 */
export function fmtSession(s, withYear = false) {
  const st = parseDate(s.start);
  const en = s.end ? parseDate(s.end) : null;
  const y = withYear ? `${st.getFullYear()}. ` : "";
  if (!s.start_exact) {
    if (!en || s.open_end) return `${y}${st.getMonth() + 1}월 중 시작 ~ (종료 미정)`;
    if (en.getMonth() === st.getMonth() && en.getFullYear() === st.getFullYear()) return `${y}${st.getMonth() + 1}월 중 (날짜 미정)`;
    return `${y}${st.getMonth() + 1}월 ~ ${en.getMonth() + 1}월`;
  }
  if (s.open_end || !en) return `${fmtDay(st, withYear)} ~ (종료일 ${UNKNOWN})`;
  if (!s.end_exact) return `${fmtDay(st, withYear)} ~ ${en.getMonth() + 1}월 중`;
  if (iso(st) === iso(en)) return fmtDay(st, withYear);
  return `${fmtDay(st, withYear)} ~ ${fmtDay(en)}`;
}

export function won(n) {
  if (n === null || n === undefined) return UNKNOWN;
  if (n === 0) return "무료";
  return `${n.toLocaleString("ko-KR")}원`;
}

// ---------------------------------------------------------------- 상태

export const STATUS = {
  ongoing: { label: "진행중", cls: "st-ongoing" },
  open: { label: "모집중", cls: "st-open" },
  closed: { label: "마감", cls: "st-closed" },
  announced: { label: "공지됨", cls: "st-announced" },
  expected: { label: "예상", cls: "st-expected" },
  ended: { label: "종료", cls: "st-ended" },
  permanent: { label: "상설", cls: "st-permanent" },
};

/** 확정·예상 회차를 한 줄로 펼친 목록 */
export function occurrences(p) {
  const out = [];
  for (const e of p.editions || []) {
    if (e.canceled) continue;
    for (const s of e.sessions) out.push({ ...s, kind: "confirmed", edition: e, program: p });
  }
  if (p.prediction) {
    for (const s of p.prediction.sessions) out.push({ ...s, kind: "predicted", program: p, prediction: p.prediction });
  }
  return out;
}

const endOf = (o) => (o.open_end || !o.end ? null : parseDate(o.end));
// '10월 중(날짜 미정)' 처럼 한 달짜리 대략 일정
const monthOnly = (o) => !o.start_exact && o.end && !o.end_exact && o.start.slice(0, 7) === o.end.slice(0, 7);

export function statusOf(p, today) {
  if (p.permanent) return { key: "permanent" };
  const conf = occurrences(p).filter((o) => o.kind === "confirmed");
  const live = conf.filter((o) => {
    const en = endOf(o);
    return en === null || en >= today;
  });
  const current = live.find((o) => !monthOnly(o) && parseDate(o.start) <= today);
  if (current) return { key: "ongoing", occ: current };
  if (live.length) {
    live.sort((a, b) => a.start.localeCompare(b.start));
    const next = live[0];
    const b = next.edition.booking || {};
    if (b.sold_out) return { key: "closed", occ: next };
    if (b.closes && parseDate(b.closes) < today) return { key: "closed", occ: next };
    if (b.opens && parseDate(b.opens) <= today) return { key: "open", occ: next };
    return { key: "announced", occ: next };
  }
  if (p.prediction) return { key: "expected", occ: occurrences(p).find((o) => o.kind === "predicted") };
  return { key: "ended" };
}

/** 정렬용: 다음(또는 진행 중) 일정 시작일. 없으면 먼 미래 */
export function nextKey(p, today) {
  const st = statusOf(p, today);
  if (st.occ) return st.key === "ongoing" ? "0000" : st.occ.start;
  return st.key === "permanent" ? "0001" : "9999";
}

export const isHiddenByDefault = (p) => p.category === "heritage_night";

export function confidenceCls(c) {
  return { 높음: "conf-high", 보통: "conf-mid", 낮음: "conf-low" }[c] || "";
}
