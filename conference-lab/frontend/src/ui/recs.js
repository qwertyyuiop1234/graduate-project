// 추천 '관심 없음' (D9): 바로 숨기고 토스트 '추천에서 뺌 · [되돌리기]'. 모든 화면(홈 추천 · 시간표 추천 거르기 · 표시 줄)이 같은 상태를 본다.
// 서버에는 되돌리기 API가 없으므로 되돌리기 시간이 지난 뒤(또는 화면을 닫을 때 · 로그아웃할 때) 기록한다
// (POST /api/recommendations/<id>/dismiss, 평가 데이터로 남음). App의 ctx.dismissRec이 이 함수를 부른다.
// 기다리는 동안 계정이 바뀌면 다른 사람 계정에 기록하지 않는다: 누른 사람의 id를 같이 보내고(expect_user_id) 서버가 다르면 거부한다 (409).
import { useSyncExternalStore } from "react";
import { api } from "../api.js";

const UNDO_MS = 9000; // 되돌리기 버튼이 있는 토스트(8초)보다 조금 길게
const pending = new Map(); // talk_id → {timer, userId, send}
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
        fetch(`/api/recommendations/${id}/dismiss`, {
          method: "POST", credentials: "same-origin", keepalive: true,
          headers: { "Content-Type": "application/json" }, body: JSON.stringify({ expect_user_id: p.userId ?? null }),
        });
      } catch { /* 보내지 못하면 기록하지 않는다 */ }
    }
    pending.clear();
  });
  // 로그인이 끊기면 기다리던 기록을 버린다 (보낼 세션이 없음). 토스트는 '기록함'이라고 말하지 않았다
  window.addEventListener("conflab:401", () => dropDismissals());
}

/**
 * 로그아웃 직전: 이 사용자가 기다리던 '관심 없음'을 바로 보낸다 (세션이 끝나기 전에). 다른 사용자 것은 버린다.
 * @param {number} userId 지금 로그인한 사용자
 */
export async function flushDismissals(userId) {
  const list = [...pending.entries()];
  for (const [, p] of list) window.clearTimeout(p.timer);
  await Promise.all(list.map(([, p]) => (p.userId === userId ? p.send({ quiet: true }) : null)));
  dropDismissals();
}

/** 기다리던 '관심 없음'을 보내지 않고 모두 버린다 (숨겼던 추천은 다시 보인다) */
export function dropDismissals() {
  if (!pending.size) return;
  for (const p of pending.values()) window.clearTimeout(p.timer);
  pending.clear();
  changed();
}

/**
 * '관심 없음': 목록에서 바로 빼고 [되돌리기] 토스트. 되돌리지 않으면 UNDO_MS 뒤 서버에 기록하고 /mine을 다시 읽는다.
 * @param {number} id 추천 발표 id
 * @param {{notify: Function, refreshMine: Function, userId: number}} shell App의 알림·다시 읽기·지금 사용자
 * @returns {boolean} 새로 숨겼으면 true (이미 기다리는 중이면 false)
 */
export function dismissRecommendation(id, { notify, refreshMine, userId }) {
  if (pending.has(id)) return false;
  const send = async ({ quiet = false } = {}) => {
    try {
      await api("POST", `/api/recommendations/${id}/dismiss`, { expect_user_id: userId ?? null });
      if (!quiet) await refreshMine();
    } catch (e) {
      // 401: 로그인이 끊김 · 409: 그 사이 다른 계정으로 바뀜 → 기록하지 않는다 (누른 사람 계정이 아니므로)
      if (!quiet && e.status !== 401 && e.status !== 409) notify(`관심 없음을 기록하지 못함 · ${e.message}`, "error");
    }
    if (pending.get(id)?.send === send) {
      pending.delete(id); // /mine을 다시 읽은 뒤에 풀어야 깜빡이지 않는다
      changed();
    }
  };
  pending.set(id, { timer: window.setTimeout(() => { void send(); }, UNDO_MS), userId, send });
  changed();
  // 아직 서버에 기록하지 않았으므로 '기록함'이라고 하지 않는다 (D9: '추천에서 뺌 · 되돌리기')
  notify("추천에서 뺌", undefined, {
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
