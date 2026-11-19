// 겹쳐 뜨는 창: 휴대폰은 하단 시트(Astryx BottomSheet), 데스크톱은 대화 상자(Astryx Dialog).
// 둘 다 role=dialog · 포커스 가둠 · Esc로 닫힘 · 닫히면 연 버튼으로 포커스가 돌아간다 (Astryx 기본 동작).
import { BottomSheet } from "@astryxdesign/core/BottomSheet";
import { Dialog, DialogHeader } from "@astryxdesign/core/Dialog";
import { IconButton } from "@astryxdesign/core/IconButton";
import { Ico } from "./icons.jsx";
import { useIsPhone } from "./shell.js";

/**
 * @param {object} props
 * @param {boolean} props.isOpen
 * @param {() => void} props.onClose
 * @param {string} props.title 제목 (시트·대화 상자의 이름이 됨)
 * @param {import("react").ReactNode} [props.subtitle]
 * @param {import("react").ReactNode} props.children
 * @param {import("react").ReactNode} [props.footer] 아래 버튼 줄
 * @param {"hug"|"capped"|"tall"|number|string} [props.height="capped"] 휴대폰 시트 높이 (예: "75%"는 "75dvh"로)
 * @param {number|string} [props.width=520] 데스크톱 대화 상자 폭
 * @param {"info"|"form"|"required"} [props.purpose="info"] 닫힘 규칙 (form: 입력 중 바깥 누름으로 닫히지 않음)
 * @param {boolean} [props.forceDialog] 휴대폰에서도 대화 상자로
 * @param {string} [props.className] 본문 감싸개 클래스 (화면 CSS용)
 */
export function Sheet({ isOpen, onClose, title, subtitle, children, footer, height = "capped", width = 520, purpose = "info",
  forceDialog = false, className = "" }) {
  const phone = useIsPhone();
  const change = (open) => { if (!open) onClose?.(); };
  // 시트 안 SegmentedControl(층 전환 · 참고 슬라이드 전환)에 포커스가 있으면 Astryx가 첫 Esc를 먹어 두 번 눌러야 닫힌다.
  // 그 경우만 캡처 단계에서 받아 바로 닫는다 (§8: Esc로 시트를 닫음). 다른 컨트롤(메뉴 등)의 Esc는 그대로 둔다
  const escCapture = (e) => {
    if (e.key !== "Escape" || !e.target?.closest?.(".astryx-segmented-control")) return;
    e.preventDefault();
    e.stopPropagation();
    onClose?.();
  };
  if (phone && !forceDialog) {
    return (
      <BottomSheet isOpen={isOpen} onOpenChange={change} label={title} height={height} purpose={purpose} padding={0}>
        <div className={`v4-sheet ${className}`} onKeyDownCapture={escCapture}>
          <div className="v4-sheet-head">
            <div className="v4-sheet-titles">
              <h2 className="v4-sheet-title">{title}</h2>
              {subtitle && <p className="v4-sheet-sub">{subtitle}</p>}
            </div>
            <IconButton label="닫기" variant="ghost" icon={<Ico name="x" size={20} />} onClick={() => onClose?.()} />
          </div>
          <div className="v4-sheet-body">{children}</div>
          {footer && <div className="v4-sheet-foot">{footer}</div>}
        </div>
      </BottomSheet>
    );
  }
  return (
    <Dialog isOpen={isOpen} onOpenChange={change} width={width} purpose={purpose}>
      <DialogHeader title={title} subtitle={subtitle} onOpenChange={change} />
      <div className={`v4-sheet v4-sheet--dialog ${className}`} onKeyDownCapture={escCapture}>
        <div className="v4-sheet-body">{children}</div>
        {footer && <div className="v4-sheet-foot">{footer}</div>}
      </div>
    </Dialog>
  );
}
