// 관리 화면 공용: 모달, 오류 문구, 역할 이름, 날짜·시간 도우미
import { useEffect, useRef } from "react";

export const ROLE_KO = { organizer: "주최자", host: "세션 호스트", speaker: "발표자", attendee: "참가자" };
export const ASSIGNABLE = ["organizer", "speaker", "attendee"];

// 서버 오류(ApiError)를 화면 문구로. 403·404는 서버 영어 문구 대신 정해진 말로 보여 준다
export function errorText(e) {
  if (e?.status === 403) return "이 학회의 주최자만 할 수 있어요.";
  if (e?.status === 404) return "이미 삭제되었거나 없는 항목이에요.";
  return e?.message || "알 수 없는 오류";
}

export function Modal({ title, onClose, children }) {
  const box = useRef(null);
  useEffect(() => {
    box.current?.querySelector("input, select, textarea, button")?.focus();
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="modal-bg" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal" role="dialog" aria-modal="true" aria-label={title} ref={box}>
        <h2>{title}</h2>
        {children}
      </div>
    </div>
  );
}

export function ErrorBox({ error }) {
  if (!error) return null;
  return <div className="info warn prewrap" role="alert">{error}</div>;
}

// 학회 기간의 날짜 목록 (YYYY-MM-DD)
export function daysOf(conf) {
  const out = [];
  const end = new Date(`${conf.end_date}T00:00:00Z`);
  for (let d = new Date(`${conf.start_date}T00:00:00Z`); d <= end; d.setUTCDate(d.getUTCDate() + 1)) {
    out.push(d.toISOString().slice(0, 10));
  }
  return out;
}

export const at = (date, time) => `${date}T${time}`;
