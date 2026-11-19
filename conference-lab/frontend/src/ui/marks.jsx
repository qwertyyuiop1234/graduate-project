// 표시 조각: 발표 줄 표시(D12 순서 고정), 실제 공개 배지, 칩, Gemini 전송 안내(SendLine)
import { VisuallyHidden } from "@astryxdesign/core/VisuallyHidden";
import { Ico } from "./icons.jsx";
import { useShell } from "./shell.js";
import { availability, isReal } from "./talk.js";

/**
 * 표시 하나: 아이콘 + 글자 (색만으로 뜻을 전하지 않는다).
 * tone: "conflict"(빨강) | "ai"(보라) | "muted"(ink-2) | "accent"(파랑) | "ok"(초록) | "weak"(앰버)
 */
export function Mark({ icon, tone = "muted", children, className = "" }) {
  return (
    <span className={`v4-mk v4-mk--${tone} ${className}`}>
      {icon && <Ico name={icon} />}
      <span>{children}</span>
    </span>
  );
}

export const REAL_TEXT = "실제 공개 발표자료";

/** '실제 공개 발표자료' 배지 (잉크 1.5px 테두리, 이 모양은 이 배지에만). suffix 예: ' · FAST ’26' */
export function RealBadge({ suffix = "" }) {
  return <span className="v4-real">{REAL_TEXT}{suffix}</span>;
}

/** 호실 머리의 주제 줄: 주제가 있으면 주제 (실제 발표는 칸마다 배지가 있음), 주제가 배지 문구뿐인 실제 자료 방(105호)은 배지 */
export function RoomTrack({ track, real, className = "v4-t-meta v4-ink2" }) {
  if (track && track !== REAL_TEXT) return <span className={className}>{track}</span>;
  if (real) return <RealBadge />;
  return track ? <span className={className}>{track}</span> : null;
}

/** '(가상)' 접미사: 잘리지 않게 앞 글자와 붙여 둔다 */
export function FictionTag() {
  return <span className="v4-nw">&nbsp;(가상)</span>;
}

/** 회색 칩 (출처·시간대·OCR·'8분 뒤'). 테두리 없음 */
export function Chip({ icon, children, className = "" }) {
  return <span className={`v4-chip ${className}`}>{icon && <Ico name={icon} />}{children}</span>;
}

/** '● 지금 10:52' · '● 진행 중' 잉크 반전 칩 */
export function NowChip({ children }) {
  return <span className="v4-now"><Ico name="dot" size={10} />{children}</span>;
}

/** 추천 표시 (D34): '◆ 추천 n'(AI 이유, 보라) / '추천 n · 초록 기준'(ink-2). r = ctx.recOf(id) */
export function RecMark({ r }) {
  if (!r) return null;
  return r.ai ? <Mark icon="ai" tone="ai">추천 {r.rank}</Mark> : <Mark tone="muted">추천 {r.rank} · 초록 기준</Mark>;
}

/**
 * 발표 표시 줄 (D12): ⚠ 겹침 → ⊘ 근거 자료 없음/자료 미공개 → 실제 공개 발표자료 → ⎘ 자료만 저장 → ◆ 추천 n / 추천 n · 초록 기준.
 * 예외만 보여 주고, 화면 낭독기에는 '자료 있음, AI 분석 가능' 같은 긍정 상태도 읽어 준다.
 * 겹침·저장·추천 값은 ctx(useShell)에서 읽는다. 줄마다 빼고 싶은 표시는 hide로 끈다.
 *
 * @param {object} props
 * @param {object} props.talk ctx.talks의 발표
 * @param {{conflict?: boolean, availability?: boolean, real?: boolean, saveOnly?: boolean, rec?: boolean}} [props.hide]
 * @param {boolean} [props.srPositive=true] 가용성이 정상일 때 화면 낭독기용 '자료 있음, AI 분석 가능'을 덧붙임
 * @param {"inline"|"wrap"} [props.layout] wrap이면 줄바꿈 가능한 묶음(div), inline이면 span
 */
export function TalkMarks({ talk, hide = {}, srPositive = true, layout = "inline", className = "" }) {
  const ctx = useShell();
  if (!talk) return null;
  const items = [];
  const cs = hide.conflict ? [] : ctx?.conflictsOf?.(talk.id) || [];
  if (cs.length) items.push(<Mark key="cf" icon="warn" tone="conflict">겹침 {cs.map((c) => `${c.room}호`).join("·")}</Mark>);
  const av = availability(talk);
  if (av && !hide.availability) items.push(<Mark key="av" icon="na" tone="muted">{av.short}</Mark>);
  if (isReal(talk) && !hide.real) items.push(<RealBadge key="real" />);
  if (!hide.saveOnly && ctx?.saved?.get(talk.id) === "material_only") items.push(<Mark key="mat" icon="saveonly" tone="muted">자료만 저장</Mark>);
  const r = hide.rec ? null : ctx?.recOf?.(talk.id);
  if (r) items.push(<RecMark key="rec" r={r} />);
  const Tag = layout === "wrap" ? "div" : "span";
  if (!items.length && !(srPositive && !av)) return null;
  return (
    <Tag className={`v4-marks ${className}`}>
      {items}
      {srPositive && !av && <VisuallyHidden>자료 있음, AI 분석 가능</VisuallyHidden>}
    </Tag>
  );
}

/**
 * Google Gemini API 전송 안내 (D24). 모든 AI 버튼 바로 아래에 상자 없이 한 줄.
 * 문구는 실제 요청과 같다 (prototype/conflab/live.py do_analysis·do_recommend, stage3.summarize로 확인):
 *  - link: 분석은 연구 프로필 + 이 발표 제목·초록 + 추출에 성공한 슬라이드 텍스트 전부. 노트를 고르면 슬라이드 노트·발표 메모도.
 *  - rec: 추천 상위 5개 중 AI 처리 허용 발표마다 제목·초록·관련 슬라이드 최대 3쪽 + 연구 프로필.
 *  - summary: 제목·초록·슬라이드 텍스트만. 프로필·노트는 보내지 않음. 요약은 발표마다 하나, 모두가 같이 봄.
 *  - off: 작업자가 꺼져 있어 아무것도 보내지 않음.
 *
 * @param {object} props
 * @param {"link"|"rec"|"summary"|"off"} props.kind
 * @param {number} [props.total] link: 슬라이드 수 (자료 쪽수)
 * @param {number} [props.failed] link: 텍스트 추출 실패 쪽수 (안 보냄)
 * @param {{slide: number, memo: number}|null} [props.notes] link: 노트를 함께 보낼 때만 (매번 사용자가 고름)
 * @param {string} [props.id] aria-describedby로 버튼과 잇고 싶을 때
 */
export function SendLine({ kind, total = 0, failed = 0, notes = null, id, className = "" }) {
  if (kind === "off") {
    return <p id={id} className={`v4-send v4-send--off ${className}`}><Ico name="info" /><span>실시간 분석 꺼짐 · 외부로 보내지 않음</span></p>;
  }
  let txt = "";
  if (kind === "link") {
    const ok = Math.max(0, total - failed);
    const pages = failed > 0 ? `${total}쪽 중 ${ok}쪽 · 텍스트 추출 실패 ${failed}쪽은 안 보냄` : `${total}쪽`;
    txt = `연구 프로필 · 이 발표 제목·초록·슬라이드 텍스트 ${pages}`;
    if (notes) txt += ` · 슬라이드 노트 ${notes.slide || 0} · 발표 메모 ${notes.memo || 0}`;
  } else if (kind === "rec") {
    txt = "연구 프로필 · 추천 상위 5개 중 AI 처리 허용 발표의 제목·초록·관련 슬라이드 최대 3쪽";
  } else if (kind === "summary") {
    txt = "이 발표 제목·초록·슬라이드 텍스트 · 프로필·노트는 안 보냄 · 요약은 모든 참가자가 같이 봄";
  }
  return (
    <p id={id} className={`v4-send ${className}`}>
      <Ico name="send" />
      <span>Google Gemini API로 보냄: {txt}</span>
    </p>
  );
}
