// 노트 (D17): 슬라이드 노트(슬라이드 바로 아래) · 발표 전체 메모(접어 둠) · 이 발표에서 저장한 항목.
// 저장은 Talk.jsx의 saveNote가 한다 (0.5초 뒤 자동 저장, 못 보내면 이 브라우저에 보관). 여기는 입력칸과 상태 표시만.
import { useState } from "react";
import { Button } from "@astryxdesign/core/Button";
import { TextArea } from "@astryxdesign/core/TextArea";
import { Ico, Mark } from "../ui/index.js";
import { FactStatus } from "./Bits.jsx";
import { KIND_NAME } from "./format.js";

/** '저장 중' / '자동 저장됨 10:51' / '⚠ 저장 못 함 · 다시 시도' */
function SaveState({ st, onRetry }) {
  if (!st) return null;
  if (st.s === "saving") return <span className="talk-note-st"> · 저장 중</span>;
  if (st.s === "saved") return <span className="talk-note-st"> · 자동 저장됨 {st.at}</span>;
  return (
    <span className="talk-note-st talk-c-err" role="alert">
      {" · "}<Ico name="warn" />저장 못 함{st.kept ? " · 이 브라우저에 보관함" : ""}
      <button type="button" className="talk-tbtn talk-tbtn--inline" onClick={onRetry}>다시 시도</button>
    </span>
  );
}

/** 슬라이드 노트 칸 (나만 보기) */
export function SlideNote({ n, value, onChange, st, onRetry }) {
  return (
    <div className="talk-note">
      <div className="talk-note-h">
        <span aria-hidden="true"><Ico name="note" /><b>슬라이드 {n} 노트 · 나만 보기</b></span>
        <SaveState st={st} onRetry={onRetry} />
      </div>
      <TextArea id="slide-note" label={`슬라이드 ${n} 노트 · 나만 보기`} isLabelHidden rows={3} width="100%"
        placeholder="이 슬라이드에 대한 메모를 씀" value={value} onChange={(v) => onChange(v)} />
    </div>
  );
}

/**
 * 발표 전체 메모. force면 늘 펼침 (자료 없는 발표), 아니면 '발표 전체 메모 · 1 ›'로 접어 둔다.
 */
export function MemoField({ value, onChange, st, onRetry, force = false }) {
  const [open, setOpen] = useState(false);
  const field = (
    <TextArea id="talk-memo" label="발표 전체 메모 · 나만 보기" isLabelHidden={!force} rows={3} width="100%"
      placeholder="발표 전체에 대한 메모를 씀" value={value} onChange={(v) => onChange(v)} />
  );
  if (force) {
    return (
      <div className="talk-note">
        <SaveState st={st} onRetry={onRetry} />
        {field}
      </div>
    );
  }
  return (
    <div className="talk-disc">
      <button type="button" className="talk-disc-btn" aria-expanded={open} aria-controls="talk-memo-wrap" onClick={() => setOpen(!open)}>
        <span>발표 전체 메모{String(value || "").trim() ? " · 1" : ""}</span>
        <Ico name={open ? "chevU" : "chevR"} />
      </button>
      {open && (
        <div id="talk-memo-wrap" className="talk-disc-body">
          <SaveState st={st} onRetry={onRetry} />
          {field}
        </div>
      )}
    </div>
  );
}

/**
 * 이 발표에서 저장한 항목 (사실·AI 제안). 근거 상태와 'AI 제안 · 연구자 검토 필요' 배지를 그대로 둔다 (D18·D19).
 * onSlide(n): 근거 슬라이드 보기, onUnsave(it): 내 연구에서 빼기
 */
export function SavedList({ items, onSlide, onUnsave, heading = false }) {
  // heading: 데스크톱 '저장한 항목' 탭. 빼기로 줄이 사라지면 포커스가 이 머리로 온다 (Talk.jsx unsave)
  const head = heading ? <h2 id="talk-saved-h" className="talk-h2 talk-saved-h" tabIndex={-1}>이 발표에서 저장한 항목 {items.length}</h2> : null;
  if (!items.length) return <>{head}<p className="talk-empty">저장한 항목 없음 · 내 연구 연결 결과에서 담아 저장함</p></>;
  return (
    <>
    {head}
    <ul className="talk-savedlist">
      {items.map((it) => {
        const fact = it.kind === "fact";
        return (
          <li key={it.id} className={`talk-saved ${fact ? (it.evidence_status === "verified" ? "is-ok" : "is-weak") : "is-ai"}`}>
            <p className="talk-saved-k">
              {fact ? <FactStatus ok={it.evidence_status === "verified"} />
                : <Mark icon="ai" tone="ai">AI 제안 · 연구자 검토 필요</Mark>}
              {!fact && KIND_NAME[it.kind] && <><span className="talk-sep" aria-hidden="true">·</span><span className="talk-meta">{KIND_NAME[it.kind]}</span></>}
            </p>
            <p className={fact && it.evidence_status === "verified" ? "talk-row" : "talk-body"}>{it.text}</p>
            <div className="talk-saved-foot">
              {(it.pages || []).map((n) => (
                <button key={n} type="button" className={fact ? "talk-evchip" : "talk-reflink"}
                  aria-label={fact ? `근거 슬라이드 ${n} 보기` : `AI 제안 참고 슬라이드 ${n} 보기 (검증 안 함)`} onClick={() => onSlide(n)}>
                  {fact && <Ico name="slide" />}슬라이드 {n}
                </button>
              ))}
              <span className="talk-grow" />
              <Button size="sm" variant="ghost" label={`내 연구에서 빼기: ${it.text.slice(0, 20)}`} onClick={() => onUnsave(it)}>
                내 연구에서 빼기
              </Button>
            </div>
          </li>
        );
      })}
    </ul>
    </>
  );
}

/** 휴대폰 슬라이드·노트 탭의 '이 발표에서 저장한 항목 n ›' (접어 둠) */
export function SavedDisclosure({ items, onSlide, onUnsave, defaultOpen = false }) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className="talk-disc">
      <button id="talk-saved-btn" type="button" className="talk-disc-btn" aria-expanded={open} aria-controls="talk-saved-wrap"
        onClick={() => setOpen(!open)}>
        <span>이 발표에서 저장한 항목 {items.length}</span>
        <Ico name={open ? "chevU" : "chevR"} />
      </button>
      {open && <div id="talk-saved-wrap" className="talk-disc-body"><SavedList items={items} onSlide={onSlide} onUnsave={onUnsave} /></div>}
    </div>
  );
}
