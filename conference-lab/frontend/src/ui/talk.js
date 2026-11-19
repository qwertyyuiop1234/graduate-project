// 발표·호실·일정에 관한 순수 도우미 (화면 상태 없이 데이터만 본다)
import { tsAbs, tsDay, hhmm } from "../now.js";

// ---------------------------------------------------------------- 자료·AI 가용성

// AI 게이트가 분석을 막는 이유 (backend material.ai_usable_material의 reason). [목록 표시, 자세한 설명]
// 목록 표시는 D29: 자료가 없으면 '자료 미공개', 그 밖에 근거로 쓸 수 없으면 '근거 자료 없음'
export const AI_REASON = {
  not_viewable: ["근거 자료 없음", "볼 수 있는 자료 중 AI 처리를 허용한 자료가 없음 · 외부로 보내지 않음"],
  no_material: ["자료 미공개", "발표자료 미공개 · 근거 자료 없음"],
  ai_not_allowed: ["근거 자료 없음", "발표자가 AI 처리를 허용하지 않음 · 외부로 보내지 않음"],
  not_ready: ["자료 처리 중", "자료 처리가 아직 끝나지 않음 · 지금은 분석할 수 없음"],
  no_usable_slides: ["근거 자료 없음", "텍스트를 추출한 슬라이드가 없음 · 외부로 보내지 않음"],
};

/** 분석을 막는 이유 코드 또는 null (분석 가능). 서버가 준 ai_reason을 먼저 본다 */
export const aiReason = (t) => (t?.ai_reason !== undefined ? t.ai_reason
  : t?.no_material ? "no_material" : t?.ai_allowed === false ? "ai_not_allowed" : null);

/** 가용성: null(자료 있음 · AI 분석 가능) 또는 {code, short, detail} */
export function availability(t) {
  const code = aiReason(t);
  if (!code) return null;
  const [short, detail] = AI_REASON[code] || ["근거 자료 없음", "이 발표 자료는 분석에 쓸 수 없음"];
  return { code, short, detail };
}

/** 실제 공개 발표인가 (나머지는 가상 데이터) */
export const isReal = (t) => !!t?.demo_label;

/** 발표자 표시: 가상 발표는 '이름 (가상)' (잘리지 않는 접미사), 실제 공개 발표는 이름 그대로 */
export function speakerLabel(t) {
  const name = String(t?.speaker_name || "").replace(/\s*\(가상\)$/, "");
  if (isReal(t)) return name;
  return name ? `${name} (가상)` : "";
}

// ---------------------------------------------------------------- 호실·장소

/** '1층 101호'. 발표(ctx.talks의 항목)나 호실(conf.timetable.rooms의 항목) 무엇이든 받는다 */
export function roomLabel(x) {
  if (!x) return "";
  const isTalk = "starts_at" in x && "roomName" in x;
  const floor = isTalk ? x.roomFloor : x.floor;
  const name = isTalk ? (x.roomName || `${x.room}호`) : (x.name || `${x.code}호`);
  return [floor, name].filter(Boolean).join(" ");
}

/** 호실 코드 ('101'). 발표면 t.room, 호실이면 r.code */
export const roomCode = (x) => (x && "starts_at" in x ? x.room : x?.code);

/** 장소 문자열의 층 ('2층 연회장' → '2층', '그랜드볼룸' → null) */
export function placeFloor(place) {
  const m = String(place || "").match(/^(\S*층)\s/);
  return m ? m[1] : null;
}

/** 공통 일정 장소 안내 ('그랜드볼룸 · 층 정보 없음 · 현장 안내판 확인'). 층이 있으면 이름 그대로 */
export const placeLabel = (place) => (!place ? "" : placeFloor(place) ? place : `${place} · 층 정보 없음 · 현장 안내판 확인`);

// ---------------------------------------------------------------- 내 일정 겹침

const overlaps = (a, b) => tsDay(a.starts_at) === tsDay(b.starts_at)
  && tsAbs(a.starts_at) < tsAbs(b.ends_at) && tsAbs(b.starts_at) < tsAbs(a.ends_at);

/**
 * 겹침: '참석'끼리 시간이 겹치는 발표 (다른 호실). '자료만 저장'은 겹침으로 보지 않는다 (D25).
 * @param {Record<number, object>} talks ctx.talks
 * @param {Map<number, string>} saved ctx.saved (talk_id → "attend" | "material_only")
 * @returns {Map<number, object[]>} talk_id → 겹치는 발표 목록 (겹침 있는 것만)
 */
export function findConflicts(talks, saved) {
  const attend = [...saved].filter(([id, st]) => st === "attend" && talks[id]).map(([id]) => talks[id]);
  const out = new Map();
  for (const t of attend) {
    const cs = attend.filter((o) => o.id !== t.id && o.room !== t.room && overlaps(t, o));
    if (cs.length) out.set(t.id, cs.sort((a, b) => String(a.room).localeCompare(String(b.room))));
  }
  return out;
}

/** 겹침 묶음: 서로 이어진 겹침을 한 묶음으로, 시작 시각 순 → [[발표, 발표], …] */
export function conflictGroups(talks, saved, conflicts = findConflicts(talks, saved)) {
  const seen = new Set();
  const groups = [];
  for (const id of conflicts.keys()) {
    if (seen.has(id)) continue;
    const g = [];
    const stack = [id];
    while (stack.length) {
      const x = stack.pop();
      if (seen.has(x)) continue;
      seen.add(x);
      g.push(talks[x]);
      for (const o of conflicts.get(x) || []) if (!seen.has(o.id)) stack.push(o.id);
    }
    groups.push(g.sort((a, b) => tsAbs(a.starts_at) - tsAbs(b.starts_at) || String(a.room).localeCompare(String(b.room))));
  }
  return groups.sort((a, b) => tsAbs(a[0].starts_at) - tsAbs(b[0].starts_at));
}

// ---------------------------------------------------------------- 화면 낭독기 이름

/**
 * 발표 줄 전체 이름 (§6 예): '11:00, 1층 105호, CacheSlide: …, 실제 공개 발표자료, 참석, 겹침 101호, 추천 1위, 자료 있음, AI 분석 가능'
 * @param {object} t ctx.talks의 발표
 * @param {object} ctx { saved, conflictsOf, recOf } (useShell()이나 화면 props)
 * @param {{time?: boolean, room?: boolean, ended?: boolean}} [opts]
 */
export function talkAria(t, ctx, opts = {}) {
  const p = [];
  if (opts.time !== false) p.push(hhmm(t.starts_at));
  if (opts.room !== false) p.push(roomLabel(t));
  p.push(t.title);
  if (isReal(t)) p.push("실제 공개 발표자료");
  const st = ctx?.saved?.get(t.id);
  if (st === "attend") p.push("참석");
  if (st === "material_only") p.push("자료만 저장");
  const cs = ctx?.conflictsOf?.(t.id) || [];
  if (cs.length) p.push(`겹침 ${cs.map((c) => `${c.room}호`).join(", ")}`);
  const r = ctx?.recOf?.(t.id);
  if (r) p.push(r.ai ? `추천 ${r.rank}위` : `추천 ${r.rank}위, 초록 기준`);
  const av = availability(t);
  const SR = { ai_not_allowed: "AI 처리 비허용, 근거 자료 없음", no_material: "자료 미공개, 근거 자료 없음", not_ready: "자료 처리 중" };
  p.push(av ? SR[av.code] || av.short : "자료 있음, AI 분석 가능");
  if (opts.ended) p.push("끝남");
  return p.join(", ");
}
