// 해시 라우터 도우미.
//
// 주소 (모두 해시):
//   #/                                   내 학회 목록 (학회가 1개면 처음 들어올 때만 그 학회 홈으로 건너뜀, D1)
//   #/c/<slug>/                          홈
//   #/c/<slug>/timetable?day=&filter=mine|rec&room=&past=open&view=list|grid
//   #/c/<slug>/mine                      내 일정 (#/c/<slug>/schedule 도 같은 화면)
//   #/c/<slug>/research                  내 연구
//   #/c/<slug>/my-talks                  내 발표 (발표자: 자료 올리기)
//   #/c/<slug>/profile-setup             연구 프로필 입력 (처음 1회, 프로필이 없으면 홈 전에 App이 보냄)
//   #/c/<slug>/talk/<id>[/link|slides|summary|saved][?ev=…&ref=…]
//   #/c/<slug>/admin/<members|schedule|info>
//   예전 주소 #/mine, #/talk/<id> → 기본 학회(VITE_CONF_SLUG)로 옮김
// 쿼리는 해시 안 '?' 뒤에 둔다. ?now= 는 시연 시계용 (now.js).
import { useEffect, useState } from "react";

export const PAGES = ["list", "home", "timetable", "mine", "research", "my-talks", "profile-setup", "talk", "admin", "notfound"];
export const TALK_TABS = ["link", "slides", "summary", "saved"];

/** 해시 → {parts, query}. query는 평범한 객체 ({day: "2026-10-15", filter: "rec"}) */
export function parseHash(hash = window.location.hash) {
  const h = String(hash || "").replace(/^#/, "");
  const qi = h.indexOf("?");
  const path = qi >= 0 ? h.slice(0, qi) : h;
  const query = Object.fromEntries(new URLSearchParams(qi >= 0 ? h.slice(qi + 1) : ""));
  return { path, parts: path.split("/").filter(Boolean), query };
}

/**
 * 해시 → 화면 정보.
 * @returns {{page: string, slug: string|null, id: number|null, tab: string|null, adminTab: string|null,
 *   query: object, path: string, redirect?: string}}
 */
export function routeOf(hash, defaultSlug) {
  const { path, parts, query } = parseHash(hash);
  const out = { page: "list", slug: null, id: null, tab: null, adminTab: null, query, path };
  if (parts[0] === "mine" || parts[0] === "talk") {
    return { ...out, redirect: `#/c/${defaultSlug}/${parts.join("/")}${qs(query)}` };
  }
  if (parts.length === 0) return out;
  if (parts[0] !== "c" || !parts[1]) return { ...out, page: "notfound" };
  const [, slug, page = "home", arg, arg2] = parts;
  out.slug = slug;
  switch (page) {
    case "home":
      return { ...out, page: "home" };
    case "timetable":
    case "tt":
      return { ...out, page: "timetable" };
    case "mine":
    case "schedule":
      return { ...out, page: "mine" };
    case "research":
      return { ...out, page: "research" };
    case "my-talks":
      return { ...out, page: "my-talks" };
    case "profile-setup":
      return { ...out, page: "profile-setup" };
    case "talk": {
      const id = Number(arg);
      if (!arg || !Number.isFinite(id)) return { ...out, page: "notfound" };
      return { ...out, page: "talk", id, tab: TALK_TABS.includes(arg2) ? arg2 : null };
    }
    case "admin":
      return { ...out, page: "admin", adminTab: arg || "members" };
    default:
      return { ...out, page: "notfound" };
  }
}

/** {a: 1, b: null} → "?a=1" (null·undefined·"" 는 뺀다) */
export function qs(query) {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(query || {})) {
    if (v !== null && v !== undefined && v !== "" && v !== false) p.set(k, String(v));
  }
  const s = p.toString();
  return s ? `?${s}` : "";
}

/** 경로와 쿼리로 해시 주소를 만든다. hrefOf("/c/x/timetable", {filter: "rec"}) → "#/c/x/timetable?filter=rec" */
export const hrefOf = (path, query) => `#${path.startsWith("/") ? path : `/${path}`}${qs(query)}`;

/**
 * 지금 해시의 쿼리를 고친다 (경로는 그대로). patch 값이 null이면 그 키를 지운다.
 * replace=true(기본)면 방문 기록을 늘리지 않는다.
 */
export function setQuery(patch, { replace = true } = {}) {
  const { path, query } = parseHash();
  const next = `#${path || "/"}${qs({ ...query, ...patch })}`;
  if (next === window.location.hash) return;
  if (replace) window.location.replace(next);
  else window.location.hash = next;
}

/** 해시 문자열을 상태로 들고, 바뀔 때마다 다시 그린다 */
export function useHash() {
  const [hash, setHash] = useState(window.location.hash || "#/");
  useEffect(() => {
    const on = () => setHash(window.location.hash || "#/");
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return hash;
}

/** 지금 해시 쿼리와 그것을 바꾸는 함수: const [query, set] = useHashQuery(); set({filter: "rec"}) */
export function useHashQuery() {
  const hash = useHash();
  return [parseHash(hash).query, setQuery];
}
