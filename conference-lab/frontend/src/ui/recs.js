// 추천 '관심 없음' (D9): 바로 숨기고 토스트 [되돌리기]. 모든 화면(홈 추천 · 시간표 추천 거르기 · 표시 줄)이 같은 상태를 본다.
// 서버에는 되돌리기 API가 없으므로 되돌리기 시간이 지난 뒤(또는 화면을 닫을 때) 기록한다
// (POST /api/recommendations/<id>/dismiss, 평가 데이터로 남음). App의 ctx.dismissRec이 이 함수를 부른다.
import { useSyncExternalStore } from "react";
import { api } from "../api.js";

const UNDO_MS = 9000; // 되돌리기 버튼이 있는 토스트(8초)보다 조금 길게
const pending = new Map(); // talk_id → {timer}
let hiddenSnap = new Set();
const listeners = new Set();

function changed() {
  hiddenSnap = new Set(pending.keys());
  listeners.forEach((l) => l());
}
function subscribe(l) {
  listeners.add(l);
  return () => listeners.delete(l);
}

/** 되돌리기를 기다리는 동안 숨긴 추천 발표 id 집합 */
export function useHiddenRecs() {
  return useSyncExternalStore(subscribe, () => hiddenSnap, () => hiddenSnap);
}

// 탭을 닫거나 다른 사이트로 가면 기다리던 기록을 바로 보낸다 (keepalive: 페이지가 닫혀도 요청은 끝까지 감)
if (typeof window !== "undefined") {
  window.addEventListener("pagehide", () => {
    for (const [id, p] of pending) {
      window.clearTimeout(p.timer);
      try {
        fetch(`/api/recommendations/${id}/dismiss`, { method: "POST", credentials: "same-origin", keepalive: true });
      } catch { /* 보내지 못하면 기록하지 않는다 */ }
    }
    pending.clear();
  });
}

/**
 * '관심 없음': 목록에서 바로 빼고 [되돌리기] 토스트. 되돌리지 않으면 UNDO_MS 뒤 서버에 기록하고 /mine을 다시 읽는다.
 * @param {number} id 추천 발표 id
 * @param {{notify: Function, refreshMine: Function}} shell App의 알림·다시 읽기
 * @returns {boolean} 새로 숨겼으면 true (이미 기다리는 중이면 false)
 */
export function dismissRecommendation(id, { notify, refreshMine }) {
  if (pending.has(id)) return false;
  const send = async () => {
    try {
      await api("POST", `/api/recommendations/${id}/dismiss`);
      await refreshMine();
    } catch (e) {
      notify(`기록하지 못함 · ${e.message}`, "error");
    }
    pending.delete(id); // /mine을 다시 읽은 뒤에 풀어야 깜빡이지 않는다
    changed();
  };
  pending.set(id, { timer: window.setTimeout(send, UNDO_MS) });
  changed();
  notify("추천에서 뺌 · 관심 없음으로 기록함", undefined, {
    id: `rec-dismiss-${id}`,
    undo: () => {
      const p = pending.get(id);
      if (!p) return;
      window.clearTimeout(p.timer);
      pending.delete(id);
      changed();
    },
  });
  return true;
}
