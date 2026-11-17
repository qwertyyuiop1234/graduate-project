// 발표 상세에서 쓰는 순수 도우미 (화면 상태 없음): 결과 항목 묶기, 근거 목록, 근거 부족 이유(D40), 시각 표시, 노트 개수
import { AI_REASON } from "../ui/index.js";

// AI 제안 소제목 (D19: 번호 없이 개수만). 서버 kind → 이름. 순서 고정
export const AI_GROUPS = [
  ["idea", "적용 아이디어"],
  ["condition", "적용 전 확인할 조건"],
  ["follow_up", "작은 후속 실험"],
];
export const KIND_NAME = Object.fromEntries(AI_GROUPS);

// 진행 단계 (prototype/conflab/live.py do_analysis의 jobs.set_step 문구와 같다)
export const STEPS = ["근거 조회", "근거 기반 생성", "인용 검증"];
const STEP_KEYS = ["① 근거 조회", "② 근거 기반 생성", "③ 인용 검증"];

/** 작업 단계 문구 → 0·1·2, 아직 시작 전('대기 중')이면 -1 */
export function stepIndex(step) {
  const i = STEP_KEYS.indexOf(step);
  if (i >= 0) return i;
  const j = STEPS.findIndex((s) => String(step || "").includes(s));
  return j;
}

// 결과 출처 (backend real_analysis.source_of)
export const SOURCE = { live: "실시간 생성", prepared: "미리 만든 결과", example: "예시 결과 (가상)" };

// 피드백 라벨 (backend analysis.LABELS)
export const FB = { useful: "유용함", wrong_evidence: "근거 틀림", irrelevant: "관련 없음" };

/** 결과 항목을 사실 · AI 제안 묶음으로 나눈다 */
export function splitItems(items = []) {
  const facts = items.filter((i) => i.kind === "fact");
  const ai = items.filter((i) => i.kind !== "fact");
  const groups = AI_GROUPS.map(([k, name]) => ({ key: k, name, items: ai.filter((i) => i.kind === k) }));
  const other = ai.filter((i) => !KIND_NAME[i.kind]);
  if (other.length) groups.push({ key: "other", name: "AI 제안", items: other });
  return {
    facts, ai,
    groups: groups.filter((g) => g.items.length),
    ok: facts.filter((f) => f.evidence_status === "verified").length,
    weak: facts.filter((f) => f.evidence_status !== "verified").length,
  };
}

/**
 * 항목의 근거 [{page, quote}]. 서버가 인용 원문(evidence)을 주면 그것을, 아니면 쪽 번호(pages)만 쓴다.
 * 인용이 없으면 quote는 null (화면은 인용 칸과 강조를 그리지 않는다).
 */
export function evidenceOf(it) {
  if (Array.isArray(it?.evidence) && it.evidence.length) {
    return it.evidence.map((e) => ({ page: Number(e.page_no ?? e.page), quote: (e.quote || "").trim() || null }))
      .filter((e) => Number.isFinite(e.page));
  }
  return (it?.pages || []).map((p) => ({ page: p, quote: null }));
}

/** 근거 보기 순서: 사실 순서 × 인용 순서. id = '항목id.인용순번' (주소 ?ev=) */
export function evidenceList(facts) {
  const out = [];
  facts.forEach((f, fi) => evidenceOf(f).forEach((e, qi) => out.push({ id: `${f.id}.${qi}`, item: f, fi, qi, ...e })));
  return out;
}

/** ?ev= 값 → evidenceList 안의 위치 (없으면 -1). '12'는 '12.0'과 같다 */
export function findEvidence(list, ev) {
  if (!ev) return -1;
  const id = String(ev).includes(".") ? String(ev) : `${ev}.0`;
  return list.findIndex((e) => e.id === id);
}

// ---------------------------------------------------------------- 근거 부족 이유 (D40 고정 문구)

export const WEAK_REASON = {
  unusable: "쓸 수 없는 슬라이드를 인용함",
  quote: "인용 구절을 슬라이드에서 찾지 못함",
  number: "문장의 수치가 인용 슬라이드에 없음",
  partial: "인용은 슬라이드에 있음 · 문장 일부가 슬라이드에 없음 (다른 계열 AI 판정)",
  not_supported: "인용은 슬라이드에 있음 · 슬라이드에 없는 내용으로 판정됨 (다른 계열 AI 판정)",
  korean: "인용은 슬라이드에 있음 · 한국어 자료라 의미 검사 못 함",
  minicheck: "인용은 슬라이드에 있음 · 문장을 뒷받침하는지 자동 검사 통과 못 함",
  other: "의미 검사 못 함",
};
// 서버가 검사 결과를 하나도 남기지 않은 결과 (미리 만든 결과·예시). 지어내지 않고 기록이 없다고만 쓴다
export const WEAK_NO_RECORD = "근거 부족 이유 기록 없음";

/**
 * 근거 부족 사실의 이유 종류. 검증기 reasons(verify.py)가 오면 그것을, 아니면 live.py check_note 문구를 본다.
 * @returns {keyof WEAK_REASON | null} null = 기록 없음
 */
export function weakKind(it) {
  const reasons = it?.verification?.reasons;
  if (Array.isArray(reasons) && reasons.length) {
    const has = (p) => reasons.some((r) => String(r).startsWith(p));
    if (["unknown_slide", "other_deck", "extraction_failed", "not_provided"].some(has)) return "unusable";
    if (has("quote_not_found") || reasons.includes("no_evidence")) return "quote";
    if (has("number_mismatch")) return "number";
    if (has("judge:partial")) return "partial";
    if (has("judge:not_supported")) return "not_supported";
    if (reasons.includes("semantic_unavailable")) return "korean";
    if (has("minicheck=")) return "minicheck";
    return "other";
  }
  const n = String(it?.check_note || "").trim();
  if (!n) return null;
  if (/쓸 수 없는 슬라이드/.test(n)) return "unusable";
  if (/구절을 슬라이드에서 찾지 못/.test(n)) return "quote";
  if (/수치/.test(n)) return "number";
  if (/한국어/.test(n)) return "korean";
  if (/minicheck|자동 검사/i.test(n)) return "minicheck";
  if (/partial|일부/.test(n)) return "partial";
  if (/not_supported|없는 내용|뒷받침하지 않/.test(n)) return "not_supported";
  return "other";
}

/** 근거 부족 이유 한 줄 (늘 보임) */
export const weakReason = (it) => WEAK_REASON[weakKind(it)] || WEAK_NO_RECORD;

/** '검사 내용 ▾' 안에 넣을 검증기 원문 (check_note). 없으면 null → 펼침 버튼을 두지 않는다 */
export const checkDetail = (it) => (String(it?.check_note || "").trim() || null);

// ---------------------------------------------------------------- 시각

const asDate = (ts) => new Date(`${String(ts || "").replace(" ", "T")}Z`);

/** DB 시각(UTC) → 이 기기 시각. 오늘이면 'HH:MM', 아니면 'M.D HH:MM' (dateOnly면 'M.D') */
export function stamp(ts, { dateOnly = false } = {}) {
  const d = asDate(ts);
  if (Number.isNaN(d.getTime())) return "";
  const hm = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  const md = `${d.getMonth() + 1}.${d.getDate()}`;
  if (dateOnly) return md;
  const today = new Date();
  const same = d.getFullYear() === today.getFullYear() && d.getMonth() === today.getMonth() && d.getDate() === today.getDate();
  return same ? hm : `${md} ${hm}`;
}

/** 지금 기기 시각 'HH:MM' (노트 자동 저장 표시) */
export function nowHM() {
  const d = new Date();
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

// ---------------------------------------------------------------- 가용성

/**
 * 연결·요약을 쓸 수 없는 이유. null = 쓸 수 있음.
 * @param {object} t 발표 (ctx.talks 항목)
 * @param {string} access 서버 talk_detail.access: ok | no_material | denied
 * @returns {null | {code, detail, canSee: boolean}}
 */
export function blockedOf(t, access, reason) {
  if (access === "no_material" || reason === "no_material") return { code: "no_material", detail: "발표자료 미공개", canSee: false };
  if (access === "denied") return { code: "denied", detail: "자료 열람 권한 없음 · 외부로 보내지 않음", canSee: false };
  if (!reason) return null;
  return { code: reason, detail: AI_REASON[reason]?.[1] || "이 발표 자료는 분석에 쓸 수 없음 · 외부로 보내지 않음", canSee: true };
}

/** 슬라이드 쪽수 · 실제로 보내는 쪽수 (live.py: 추출 실패·빈 텍스트 슬라이드는 보내지 않음) */
export function slideCounts(slides = []) {
  const total = slides.length;
  const failed = slides.filter((s) => s.failed).length;
  const usable = slides.filter((s) => !s.failed && String(s.text || "").trim()).length;
  return { total, failed, usable, unsent: total - usable };
}

/**
 * 함께 보낼 노트 개수 (live.py do_analysis: 내용 있는 슬라이드 노트 + 내용 있는 발표 메모)
 * @param {Record<string, string>} notes 쪽 번호 → 노트 (화면에 보이는 값)
 */
export function noteCounts(notes, memo) {
  const slide = Object.values(notes || {}).filter((b) => String(b || "").trim()).length;
  const m = String(memo || "").trim() ? 1 : 0;
  return { slide, memo: m, total: slide + m };
}

// ---------------------------------------------------------------- 담은 항목 (발표별로 남김, D16)

const pickKey = (userId, talkId) => `conflab:picks:${userId}:${talkId}`;

/** 이 탭에 남겨 둔 담은 항목. 결과(analysisId)가 바뀌었으면 버린다 */
export function readPicks(userId, talkId, analysisId) {
  try {
    const v = JSON.parse(window.sessionStorage.getItem(pickKey(userId, talkId)) || "null");
    return v && v.a === analysisId && Array.isArray(v.ids) ? v.ids : [];
  } catch {
    return [];
  }
}

export function writePicks(userId, talkId, analysisId, ids) {
  try {
    if (ids.length) window.sessionStorage.setItem(pickKey(userId, talkId), JSON.stringify({ a: analysisId, ids }));
    else window.sessionStorage.removeItem(pickKey(userId, talkId));
  } catch {
    /* 저장소를 못 쓰면 이 화면에서만 기억한다 */
  }
}

// ---------------------------------------------------------------- 움직임

/** 화면 안 이동: 움직임 줄이기 설정이면 바로 이동 (CSS의 scroll-behavior는 JS 스크롤에 적용되지 않음) */
export function scrollToEl(el) {
  if (!el) return;
  let reduce = false;
  try { reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches; } catch { /* 없음 */ }
  el.scrollIntoView({ block: "start", behavior: reduce ? "auto" : "smooth" });
  el.focus({ preventScroll: true });
}

// ---------------------------------------------------------------- 인용 강조

const escRe = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** text 안에서 quote 자리 [start, end] (공백 차이는 무시). 못 찾으면 null */
export function findQuote(text, quote) {
  if (!text || !quote) return null;
  const i = text.indexOf(quote);
  if (i >= 0) return [i, i + quote.length];
  const words = quote.split(/\s+/).filter(Boolean).map(escRe);
  if (!words.length) return null;
  const m = new RegExp(words.join("\\s+")).exec(text);
  return m ? [m.index, m.index + m[0].length] : null;
}
