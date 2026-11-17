// FastAPI (backend/conflab_api) 호출. 로그인 세션은 httpOnly 쿠키라 credentials만 같이 보낸다.
// 권한 검사는 서버가 한다 (AGENTS.md §3). 화면은 서버가 준 것만 보여 준다.

// 예전 주소(#/talk/<id>)로 들어오면 이 학회로 보낸다
export const DEFAULT_SLUG = import.meta.env.VITE_CONF_SLUG || "acl2026-fictional";

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

export async function api(method, path, body) {
  const res = await fetch(path, {
    method,
    credentials: "same-origin",
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    // 세션이 끊기면(서버 재시작·만료) 어느 화면에서든 로그인으로 돌아가게 알린다. 로그인 요청 자체의 401은 제외
    if (res.status === 401 && path !== "/api/login") window.dispatchEvent(new Event("conflab:401"));
    let msg = res.statusText;
    try {
      msg = (await res.json()).detail || msg;
    } catch {
      /* 본문 없음 */
    }
    throw new ApiError(res.status, typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return res.json();
}

// 저장하지 못한 노트 (보내는 중 로그인이 끊긴 경우). 이 브라우저에만, 사용자별로 남기고 다시 로그인하면 보낸다.
// 다른 사람이 같은 브라우저로 로그인해도 그 사람 계정으로 보내지 않는다 (userId가 같은 것만).
const PENDING = "conflab:pending-notes";
const pendKey = (userId, talkId, slideId) => `${userId}:${talkId}:${slideId ?? "memo"}`;

export function readPending() {
  try {
    return JSON.parse(window.localStorage.getItem(PENDING) || "{}") || {};
  } catch {
    return {};
  }
}

function writePending(p) {
  try {
    if (Object.keys(p).length) window.localStorage.setItem(PENDING, JSON.stringify(p));
    else window.localStorage.removeItem(PENDING);
  } catch {
    /* 저장소를 못 쓰면 보관하지 않는다 */
  }
}

export function keepPending(userId, talkId, slideId, body) {
  const p = readPending();
  p[pendKey(userId, talkId, slideId)] = { userId, talkId, slideId: slideId ?? null, body, at: new Date().toISOString() };
  writePending(p);
}

// 로그아웃할 때 이 사용자의 보관 노트를 브라우저에서 지운다 (공용 컴퓨터)
export function clearPending(userId) {
  const p = readPending();
  for (const [k, v] of Object.entries(p)) if (v.userId === userId) delete p[k];
  writePending(p);
}

// 보낸 내용이 그대로일 때만 지운다 (그 사이 더 쓴 내용은 남긴다)
export function dropPending(userId, talkId, slideId, body) {
  const p = readPending();
  const k = pendKey(userId, talkId, slideId);
  if (p[k] && p[k].body === body) {
    delete p[k];
    writePending(p);
  }
}

// 저장을 다시 시도해도 소용없는 응답 (권한 없음·발표 없음·형식 오류). 이때만 보관본을 버린다
export const GIVE_UP = [403, 404, 422];

// 다시 로그인한 뒤 이 사용자의 보관 노트를 서버에 저장. {saved, stale}: 저장한 수, 서버에 더 새 노트가 있어 버린 수
export async function flushPending(userId) {
  const p = readPending();
  let saved = 0;
  let stale = 0;
  for (const [k, v] of Object.entries(p)) {
    if (v.userId !== userId) continue;
    try {
      await api("PUT", `/api/talks/${v.talkId}/notes`,
        { slide_id: v.slideId, body: v.body, expect_user_id: userId, written_at: v.at || null });
      delete p[k];
      saved += 1;
    } catch (e) {
      if (e.status === 401) break; // 다시 끊겼으면 그대로 둔다
      if (e.status === 409) { delete p[k]; stale += 1; } // 다른 기기에서 더 새로 쓴 노트가 있다
      else if (GIVE_UP.includes(e.status)) delete p[k];
    }
  }
  writePending(p);
  return { saved, stale };
}

export const hhmm = (ts) => (ts || "").slice(11, 16);
export const day = (ts) => (ts || "").slice(0, 10);
export const minutes = (ts) => {
  const [h, m] = hhmm(ts).split(":").map(Number);
  return h * 60 + m;
};
