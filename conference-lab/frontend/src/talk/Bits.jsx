// 결과 줄 조각: 담기 토글(D20) · 피드백(D21) · 근거 칩 · 상태 표시 · 안내 상자
import { ToggleButton } from "@astryxdesign/core/ToggleButton";
import { DropdownMenu, DropdownMenuRadioGroup, DropdownMenuRadioItem } from "@astryxdesign/core/DropdownMenu";
import { Ico } from "../ui/index.js";

/**
 * '+ 담기' ↔ '담음' (aria-pressed, 파랑 채움). 이미 내 연구에 저장한 항목은 '✓ 저장됨' 글자.
 * 이름: '내 연구에 저장할 항목으로 담기: {앞 20자}'
 */
export function PickToggle({ it, picked, onToggle }) {
  if (it.saved) return <span className="talk-saved-in"><Ico name="check" />저장됨</span>;
  return (
    <ToggleButton
      className="talk-pick"
      size="sm"
      label={`내 연구에 저장할 항목으로 담기: ${String(it.text || "").slice(0, 20)}`}
      isPressed={picked}
      onPressedChange={(v) => onToggle(it.id, v)}
    >
      {picked ? "담음" : <span className="talk-pick-in"><Ico name="plus" />담기</span>}
    </ToggleButton>
  );
}

/** 조용한 글자 피드백 버튼 (44px, aria-pressed) */
function FbButton({ on, label, name, onClick }) {
  return (
    <ToggleButton className="talk-fbbtn" size="sm" label={`${label}: ${name}`} isPressed={on}
      onPressedChange={() => onClick()}>
      {label}
    </ToggleButton>
  );
}

/**
 * 사실 피드백: '유용함 · 문제 있음 ▾'(근거 틀림 / 관련 없음). AI 제안·참고 모드: '유용함 · 관련 없음'.
 * @param {object} props
 * @param {object} props.it 결과 항목 (feedback: useful | wrong_evidence | irrelevant | null)
 * @param {"fact"|"ai"} props.kind
 * @param {string} props.name 화면 낭독기용 항목 이름 ('사실 1', '적용 아이디어 2')
 * @param {(it, label) => void} props.onFeedback
 */
export function Feedback({ it, kind, name, onFeedback }) {
  const v = it.feedback || null;
  if (kind === "ai") {
    return (
      <span className="talk-fb" role="group" aria-label={`${name} 평가`}>
        <FbButton on={v === "useful"} label="유용함" name={name} onClick={() => onFeedback(it, "useful")} />
        <span className="talk-sep" aria-hidden="true">·</span>
        <FbButton on={v === "irrelevant"} label="관련 없음" name={name} onClick={() => onFeedback(it, "irrelevant")} />
      </span>
    );
  }
  const problem = v === "wrong_evidence" ? "근거 틀림" : v === "irrelevant" ? "관련 없음" : null;
  return (
    <span className="talk-fb" role="group" aria-label={`${name} 평가`}>
      <FbButton on={v === "useful"} label="유용함" name={name} onClick={() => onFeedback(it, "useful")} />
      <span className="talk-sep" aria-hidden="true">·</span>
      <DropdownMenu alignment="end" menuWidth={180}
        renderTrigger={(p) => (
          <button {...p} type="button" className={`talk-fbmenu ${problem ? "is-on" : ""}`}
            aria-label={`문제 있음${problem ? `: ${problem}` : ""} — ${name}`}>
            <span>{problem ? `문제 있음: ${problem}` : "문제 있음"}</span><Ico name="chevD" />
          </button>
        )}>
        <DropdownMenuRadioGroup label="문제 종류" value={problem ? v : undefined} onChange={(val) => onFeedback(it, val)}>
          <DropdownMenuRadioItem value="wrong_evidence" label="근거 틀림" />
          <DropdownMenuRadioItem value="irrelevant" label="관련 없음" />
        </DropdownMenuRadioGroup>
      </DropdownMenu>
    </span>
  );
}

/** 근거 칩 '▭ 슬라이드 6'. 데스크톱에서 보는 중이면 파랑 채움 + aria-current */
export function EvChip({ page, name, current, onOpen }) {
  return (
    <button type="button" className="talk-evchip" aria-current={current ? "true" : undefined}
      aria-label={`${name} 근거: 슬라이드 ${page} 보기`} onClick={onOpen}>
      <Ico name="slide" />슬라이드 {page}
    </button>
  );
}

/** '✓ 인용 확인됨' / '! 근거 부족' */
export function FactStatus({ ok }) {
  return ok
    ? <span className="talk-st talk-st--ok"><Ico name="check" />인용 확인됨</span>
    : <span className="talk-st talk-st--weak"><Ico name="weak" />근거 부족</span>;
}

/** 한 줄 안내 상자 (ⓘ 또는 ⚠) + 오른쪽 버튼 */
export function Notice({ icon = "info", tone = "info", children, action, role }) {
  return (
    <div className={`talk-notice talk-notice--${tone}`} role={role}>
      <Ico name={icon} />
      <p className="talk-notice-t">{children}</p>
      {action && <span className="talk-notice-a">{action}</span>}
    </div>
  );
}
