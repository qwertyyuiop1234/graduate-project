// ☆ 내 일정 버튼과 상태 메뉴 (D25, §6)
// - 저장 안 함: ☆ 한 번 누르면 '참석'으로 저장. 이름 "내 일정에 추가: {제목}"
// - 저장함: ★(참석) / ⎘(자료만 저장)를 누르면 메뉴 [참석 · 자료만 저장 | 내 일정에서 빼기]. 이름 "내 일정 상태: 참석, 바꾸기 — {제목}"
// 두 상태 모두 같은 <button> 자리를 써서, 상태가 바뀌어도 포커스가 그 버튼에 남는다.
import { DropdownMenu, DropdownMenuDivider, DropdownMenuItem, DropdownMenuRadioGroup, DropdownMenuRadioItem } from "@astryxdesign/core/DropdownMenu";
import { Ico } from "./icons.jsx";
import { useShell } from "./shell.js";

const ST_LABEL = { attend: "참석", material_only: "자료만 저장" };

/**
 * @param {object} props
 * @param {object} [props.talk] ctx.talks의 발표 (또는 id + title)
 * @param {number} [props.id]
 * @param {string} [props.title]
 * @param {"icon"|"label"} [props.variant="icon"] icon: 44px 별 버튼 (목록 줄). label: '★ 참석 ▾' 글자 버튼 (앱바·내 일정 줄)
 * @param {string} [props.className]
 */
export function StarButton({ talk, id, title, variant = "icon", className = "" }) {
  const ctx = useShell();
  const tid = talk?.id ?? id;
  const name = talk?.title ?? title ?? ctx?.talks?.[tid]?.title ?? "";
  const st = ctx?.saved?.get(tid) || null;
  if (!ctx || tid == null) return null;

  const add = (e) => {
    e.preventDefault();
    e.stopPropagation();
    void ctx.setSchedule(tid, "attend");
  };
  const label = st ? `내 일정 상태: ${ST_LABEL[st]}, 바꾸기 — ${name}` : `내 일정에 추가: ${name}`;
  const cls = variant === "label" ? `v4-stbtn ${st ? "is-on" : ""} ${className}` : `v4-star ${st ? "is-on" : ""} ${className}`;
  const face = variant === "label" ? (
    st ? <><Ico name={st === "attend" ? "star" : "saveonly"} /><span>{ST_LABEL[st]}</span><Ico name="chevD" /></>
      : <><Ico name="starO" /><span>내 일정에 추가</span></>
  ) : <Ico name={st === "material_only" ? "saveonly" : st ? "star" : "starO"} size={20} />;

  return (
    <DropdownMenu
      alignment="end"
      menuWidth={200}
      renderTrigger={(p) => {
        const common = { ref: p.ref, id: p.id, type: "button", className: cls, "aria-label": label };
        if (!st) return <button {...common} onClick={add}>{face}</button>;
        return (
          <button {...p} {...common} onClick={(e) => { e.preventDefault(); e.stopPropagation(); p.onClick(e); }}>
            {face}
          </button>
        );
      }}
    >
      <DropdownMenuRadioGroup label="내 일정 상태" value={st || undefined} onChange={(v) => { void ctx.setSchedule(tid, v); }}>
        <DropdownMenuRadioItem value="attend" label="참석" />
        <DropdownMenuRadioItem value="material_only" label="자료만 저장" />
      </DropdownMenuRadioGroup>
      <DropdownMenuDivider />
      <DropdownMenuItem label="내 일정에서 빼기" onClick={() => { void ctx.setSchedule(tid, null); }} />
    </DropdownMenu>
  );
}
