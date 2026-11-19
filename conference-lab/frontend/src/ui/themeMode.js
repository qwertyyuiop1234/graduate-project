// 화면 테마: 밝게 · 어둡게 · 기기 설정. 기본은 밝게 (기기가 어두운 모드여도).
// 이 브라우저의 localStorage에만 둔다 (계정마다가 아님). 저장이 막혀 있으면 이 탭에서만 바뀐다.
// index.html의 첫 스크립트가 같은 키·기본값으로 React보다 먼저 <html data-theme>를 맞춘다 (어두운 화면이 잠깐 비치지 않게).
import { useSyncExternalStore } from "react";

const KEY = "conflab:theme";
const MODES = new Set(["light", "dark", "system"]);
export const THEME_MODES = [["light", "밝게"], ["dark", "어둡게"], ["system", "기기 설정"]];

function read() {
  try {
    const v = localStorage.getItem(KEY);
    return MODES.has(v) ? v : "light";
  } catch {
    return "light";
  }
}

let mode = read();
const subs = new Set();

// 브라우저 기본 바탕·스크롤바·입력칸 색 (Astryx Theme은 <html data-theme>만 맞추므로 meta도 같이)
function syncMeta() {
  const m = document.querySelector('meta[name="color-scheme"]');
  if (m) m.content = mode === "system" ? "light dark" : mode;
}

function emit() {
  syncMeta();
  subs.forEach((f) => f());
}

export function setThemeMode(next) {
  if (!MODES.has(next) || next === mode) return;
  mode = next;
  try {
    localStorage.setItem(KEY, next);
  } catch {
    /* 저장 못 함: 이 탭에서만 바뀜 */
  }
  emit();
}

// 다른 탭에서 바꾸면 따라간다
window.addEventListener("storage", (e) => {
  if (e.key !== KEY && e.key !== null) return;
  const next = read();
  if (next !== mode) {
    mode = next;
    emit();
  }
});

const subscribe = (f) => {
  subs.add(f);
  return () => subs.delete(f);
};

export function useThemeMode() {
  return useSyncExternalStore(subscribe, () => mode);
}
