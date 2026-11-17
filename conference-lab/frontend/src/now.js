// 시각 도우미와 시연 시계.
//
// 학회 일정 시각은 DB에 학회 현지 벽시계 문자열("2026-10-15T10:00" 또는 "2026-10-15 10:00:00")로 들어 있다.
// 그래서 지금 시각도 학회 시간대(conference.timezone, 기본 Asia/Seoul)의 벽시계로 바꿔 비교한다.
//
// 시연 시계: 주소에 ?now=YYYY-MM-DDTHH:MM 를 붙이면(해시 뒤 #/...?now=… 또는 주소 ?now=…) 그 시각으로 고정한다.
//   - 이 탭 동안 유지한다 (sessionStorage 'conflab:now'). ?now=off 로 끈다.
//   - 빌드 환경 변수 VITE_DEMO_NOW 로도 정할 수 있다 (?now=off 가 이긴다).
//   - 시연 시계가 켜져 있으면 머리줄에 '시연 시각 HH:MM'을 보여 준다 (실제 시각처럼 보이지 않게).
import { useEffect, useState } from "react";

const KEY = "conflab:now";
const WALL = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})/;
export const DEFAULT_TZ = "Asia/Seoul";
const WEEK = ["일", "월", "화", "수", "목", "금", "토"];

function readStore() {
  try {
    return window.sessionStorage.getItem(KEY);
  } catch {
    return null;
  }
}
function writeStore(v) {
  try {
    if (v == null) window.sessionStorage.removeItem(KEY);
    else window.sessionStorage.setItem(KEY, v);
  } catch {
    /* 저장소를 못 쓰면 이번 화면에서만 쓴다 */
  }
}

function queryNow() {
  const hash = window.location.hash || "";
  const q = hash.includes("?") ? hash.slice(hash.indexOf("?") + 1) : "";
  return new URLSearchParams(q).get("now") ?? new URLSearchParams(window.location.search).get("now");
}

/** 주소의 ?now= 를 읽어 저장한다. App이 처음과 hashchange 때 부른다. 바뀌었으면 'conflab:now' 이벤트를 보낸다. */
export function syncDemoNow() {
  const q = queryNow();
  if (q == null) return demoNow();
  const before = readStore();
  if (q === "off" || q === "") writeStore("off");
  else if (WALL.test(q)) writeStore(q.slice(0, 16).replace(" ", "T"));
  if (readStore() !== before) window.dispatchEvent(new Event("conflab:now"));
  return demoNow();
}

/** 시연 시각 "YYYY-MM-DDTHH:MM" 또는 null (실제 시각). */
export function demoNow() {
  const s = readStore();
  if (s === "off") return null;
  if (s && WALL.test(s)) return s;
  const env = import.meta.env.VITE_DEMO_NOW;
  return env && WALL.test(env) ? env.slice(0, 16).replace(" ", "T") : null;
}

export const isDemoClock = () => demoNow() != null;

/** 지금 (Date). 시연 시계가 켜져 있으면 그 시각을 이 기기 시간으로 만든 Date. 비교에는 clockAt()을 쓴다. */
export function now() {
  const d = demoNow();
  if (!d) return new Date();
  const [, y, mo, da, h, mi] = d.match(WALL).map(Number);
  return new Date(y, mo - 1, da, h, mi);
}

// ---------------------------------------------------------------- 벽시계 계산

const dayNumber = (day) => {
  const [y, m, d] = day.split("-").map(Number);
  return Math.round(Date.UTC(y, m - 1, d) / 86400000);
};

/** 날짜 문자열에 n일을 더한다 ("2026-10-15", 1 → "2026-10-16") */
export function addDays(day, n) {
  const t = new Date((dayNumber(day) + n) * 86400000);
  return t.toISOString().slice(0, 10);
}

/** 두 날짜 사이 일수 (b - a) */
export const daysBetween = (a, b) => dayNumber(b) - dayNumber(a);

/** 일정 시각 문자열 → 날짜 "YYYY-MM-DD" */
export const tsDay = (ts) => String(ts || "").slice(0, 10);
/** 일정 시각 문자열 → 그날 0시부터 분 */
export const tsMin = (ts) => {
  const m = String(ts || "").match(WALL);
  return m ? Number(m[4]) * 60 + Number(m[5]) : 0;
};
/** 일정 시각 문자열 → 비교용 절대 분 (날짜 포함) */
export const tsAbs = (ts) => dayNumber(tsDay(ts)) * 1440 + tsMin(ts);
/** "HH:MM" */
export const hhmm = (ts) => String(ts || "").slice(11, 16);
/** 분 → "HH:MM" */
export const fmtHM = (min) => `${String(Math.floor(min / 60) % 24).padStart(2, "0")}:${String(min % 60).padStart(2, "0")}`;

/**
 * 학회 시간대의 지금 벽시계.
 * @returns {{day: string, min: number, hhmm: string, abs: number, iso: string, demo: boolean}}
 */
export function clockAt(tz = DEFAULT_TZ) {
  const d = demoNow();
  let iso = d;
  if (!iso) {
    let parts;
    try {
      parts = new Intl.DateTimeFormat("en-CA", {
        timeZone: tz || DEFAULT_TZ, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
      }).formatToParts(new Date());
    } catch {
      parts = null; // 모르는 시간대: 이 기기 시간
    }
    if (parts) {
      const v = Object.fromEntries(parts.map((p) => [p.type, p.value]));
      iso = `${v.year}-${v.month}-${v.day}T${v.hour === "24" ? "00" : v.hour}:${v.minute}`;
    } else {
      const n = new Date();
      const p2 = (x) => String(x).padStart(2, "0");
      iso = `${n.getFullYear()}-${p2(n.getMonth() + 1)}-${p2(n.getDate())}T${p2(n.getHours())}:${p2(n.getMinutes())}`;
    }
  }
  const day = tsDay(iso);
  const min = tsMin(iso);
  return { day, min, hhmm: fmtHM(min), abs: dayNumber(day) * 1440 + min, iso, demo: !!d };
}

/**
 * 지금 벽시계를 주는 React 훅. 30초마다, 그리고 시연 시각이 바뀌면 다시 그린다.
 * @param {string} [tz] 학회 시간대 (conf.conference.timezone)
 */
export function useClock(tz = DEFAULT_TZ) {
  const [clock, setClock] = useState(() => clockAt(tz));
  useEffect(() => {
    const tick = () => setClock((prev) => {
      const next = clockAt(tz);
      return next.iso === prev.iso && next.demo === prev.demo ? prev : next;
    });
    tick();
    const id = window.setInterval(tick, 30000);
    window.addEventListener("conflab:now", tick);
    return () => {
      window.clearInterval(id);
      window.removeEventListener("conflab:now", tick);
    };
  }, [tz]);
  return clock;
}

// ---------------------------------------------------------------- 발표·시간대

/** ts까지 남은 분 (지났으면 음수) */
export const minutesUntil = (ts, clock) => tsAbs(ts) - clock.abs;
/** 끝났는가 (ends_at ≤ 지금) */
export const isEnded = (item, clock) => tsAbs(item.ends_at) <= clock.abs;
/** 진행 중인가 (starts_at ≤ 지금 < ends_at) */
export const isLive = (item, clock) => tsAbs(item.starts_at) <= clock.abs && clock.abs < tsAbs(item.ends_at);
/** "past" | "live" | "future" */
export const timeState = (item, clock) => (isEnded(item, clock) ? "past" : isLive(item, clock) ? "live" : "future");
/** 같은 날인가. 일정 시각 문자열이나 clock 객체, 날짜 문자열 무엇이든 받는다 */
export const sameDay = (a, b) => {
  const d = (x) => (typeof x === "object" && x ? x.day : tsDay(x));
  return d(a) === d(b);
};

/**
 * 학회 단계. conference = conf.conference ({start_date, end_date}).
 * @returns {{phase: "before"|"during"|"after", dDay: number, dayNo: number, days: number}}
 *   before: dDay = 시작까지 남은 날 수 (D-n). during: dayNo = n일차 (1부터). days = 전체 일수.
 */
export function conferencePhase(conference, clock) {
  const start = conference?.start_date;
  const end = conference?.end_date || start;
  if (!start) return { phase: "during", dDay: 0, dayNo: 1, days: 1 };
  const days = daysBetween(start, end) + 1;
  if (clock.day < start) return { phase: "before", dDay: daysBetween(clock.day, start), dayNo: 0, days };
  if (clock.day > end) return { phase: "after", dDay: -daysBetween(end, clock.day), dayNo: days + 1, days };
  return { phase: "during", dDay: 0, dayNo: daysBetween(start, clock.day) + 1, days };
}

/**
 * 시간대 목록: 시작 시각이 같은 항목을 하나로 묶는다 (발표·공통 일정 아무것이나 {starts_at, ends_at}).
 * @returns {{key: string, day: string, start: string, end: string, startAbs: number, endAbs: number, items: object[]}[]}
 */
export function buildSlots(items) {
  const by = new Map();
  for (const it of items || []) {
    if (!it?.starts_at) continue;
    const k = String(it.starts_at).slice(0, 16).replace(" ", "T");
    if (!by.has(k)) by.set(k, { key: k, day: tsDay(k), start: it.starts_at, end: it.ends_at, startAbs: tsAbs(it.starts_at), endAbs: tsAbs(it.ends_at), items: [] });
    const s = by.get(k);
    s.items.push(it);
    if (tsAbs(it.ends_at) > s.endAbs) {
      s.end = it.ends_at;
      s.endAbs = tsAbs(it.ends_at);
    }
  }
  return [...by.values()].sort((a, b) => a.startAbs - b.startAbs);
}

/** 진행 중인 시간대 (없으면 null) */
export const currentSlot = (slots, clock) => slots.find((s) => s.startAbs <= clock.abs && clock.abs < s.endAbs) || null;
/** 아직 시작하지 않은 첫 시간대 (없으면 null) */
export const nextSlot = (slots, clock) => slots.find((s) => s.startAbs > clock.abs) || null;

/**
 * 화면을 열 때 보여 줄 시간대 (D7·D10): 진행 중 시간대가 threshold분 이하로 남았으면 '다음' 시간대, 아니면 진행 중 시간대.
 * @returns {{slot: object|null, mode: "live"|"next"|null, minutesLeft?: number, minutesUntil?: number}}
 */
export function focusSlot(slots, clock, threshold = 10) {
  const cur = currentSlot(slots, clock);
  const nxt = nextSlot(slots, clock);
  if (cur && (cur.endAbs - clock.abs > threshold || !nxt)) return { slot: cur, mode: "live", minutesLeft: cur.endAbs - clock.abs };
  if (nxt) return { slot: nxt, mode: "next", minutesUntil: nxt.startAbs - clock.abs };
  return { slot: null, mode: null };
}

// ---------------------------------------------------------------- 표기

/** "2026-10-15" → "10.15 (목)" · style "short" → "10.15 목" · "md" → "10.15" */
export function fmtDay(day, style = "paren") {
  const d = tsDay(day);
  if (!d) return "";
  const [, m, dd] = d.split("-");
  const w = WEEK[new Date(`${d}T00:00:00Z`).getUTCDay()];
  const md = `${m}.${dd}`;
  return style === "short" ? `${md} ${w}` : style === "md" ? md : `${md} (${w})`;
}

/** "11:00–11:20" */
export const fmtRange = (a, b) => `${hhmm(a)}–${hhmm(b)}`;

/** 남은 분 → "8분 뒤" · "1시간 5분 뒤" · "곧" */
export function fmtIn(min) {
  if (min <= 0) return "곧";
  if (min < 60) return `${min}분 뒤`;
  const h = Math.floor(min / 60);
  const m = min % 60;
  return m ? `${h}시간 ${m}분 뒤` : `${h}시간 뒤`;
}

/**
 * DB 시각(UTC, "YYYY-MM-DD HH:MM:SS") → 이 기기 시각. 오늘이면 'HH:MM', 아니면 'M.D HH:MM' (dateOnly면 'M.D').
 * 결과를 만든 시각·추천을 만든 시각처럼 서버가 기록한 시각에 쓴다 (학회 벽시계가 아님).
 * 시연 시계가 켜져 있으면 늘 날짜를 붙인다: 실제 시각 '04:39'가 시연하는 날의 시각(예: 10.15 10:52보다 앞)처럼 읽히지 않게.
 */
export function stamp(ts, { dateOnly = false } = {}) {
  const d = new Date(`${String(ts || "").replace(" ", "T")}Z`);
  if (Number.isNaN(d.getTime())) return "";
  const p2 = (x) => String(x).padStart(2, "0");
  const hm = `${p2(d.getHours())}:${p2(d.getMinutes())}`;
  const md = `${d.getMonth() + 1}.${d.getDate()}`;
  if (dateOnly) return md;
  return !isDemoClock() && d.toDateString() === new Date().toDateString() ? hm : `${md} ${hm}`;
}
