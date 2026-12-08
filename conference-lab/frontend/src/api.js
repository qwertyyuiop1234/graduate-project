// FastAPI (backend/conflab_api) 호출. 로그인 세션은 httpOnly 쿠키라 credentials만 같이 보낸다.
// 권한 검사는 서버가 한다 (AGENTS.md §3). 화면은 서버가 준 것만 보여 준다.

// 예전 주소(#/talk/<id>)로 들어오면 이 학회로 보낸다
export const DEFAULT_SLUG = import.meta.env.VITE_CONF_SLUG || "224479240295";

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

const ERROR_MESSAGES = {
  400: "요청 내용을 확인해 주세요.",
  401: "로그인이 필요합니다. 다시 로그인해 주세요.",
  403: "이 작업을 수행할 권한이 없습니다.",
  404: "없거나 접근할 수 없는 항목입니다.",
  405: "지원하지 않는 요청입니다. 화면을 새로고침해 주세요.",
  409: "이미 등록되었거나 다른 변경 사항과 충돌합니다. 다시 확인해 주세요.",
  413: "파일이 너무 큽니다. 파일 크기를 확인해 주세요.",
  422: "입력값을 확인해 주세요.",
  429: "요청이 너무 많습니다. 잠시 뒤 다시 시도해 주세요.",
};

// 알 수 없는 서버·브라우저 영어 오류 대신 행동할 수 있는 한국어 안내를 보여 준다.
export function errorMessage(status, detail) {
  if (status >= 500) return "서버 오류 · 잠시 뒤 다시 시도";
  if (typeof detail === "string" && /[가-힣]/.test(detail)) return detail;
  if (status === "job") return "AI 작업을 완료하지 못했습니다. 잠시 뒤 다시 시도해 주세요.";
  return ERROR_MESSAGES[status] || "요청을 처리하지 못했습니다. 잠시 뒤 다시 시도해 주세요.";
}

export async function api(method, path, body) {
  // 파일 올리기는 FormData 그대로 보낸다 (브라우저가 multipart 경계를 붙인다)
  const isForm = body instanceof FormData;
  let res;
  try {
    res = await fetch(path, {
      method,
      credentials: "same-origin",
      headers: body && !isForm ? { "Content-Type": "application/json" } : {},
      body: isForm ? body : body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError("network", "서버에 연결하지 못했습니다. 인터넷 연결을 확인하고 다시 시도해 주세요.");
  }
  if (!res.ok) {
    // 세션이 끊기면(서버 재시작·만료) 어느 화면에서든 로그인으로 돌아가게 알린다. 로그인 요청 자체의 401은 제외
    if (res.status === 401 && path !== "/api/login") window.dispatchEvent(new Event("conflab:401"));
    let detail = null;
    try {
      detail = (await res.json()).detail;
    } catch {
      /* 본문 없음 */
    }
    // 5xx는 내부 문구 대신 정해진 말로, 형식 오류(목록·객체)는 입력을 다시 보게 한다
    throw new ApiError(res.status, errorMessage(res.status, detail));
  }
  try {
    return await res.json();
  } catch {
    throw new ApiError("response", "서버 응답을 읽지 못했습니다. 화면을 새로고침한 뒤 다시 시도해 주세요.");
  }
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

// 실시간 AI 작업(분석·요약·추천)이 끝날 때까지 상태를 확인한다. 서버가 작업을 줄 세우고, 작업자가 처리한다.
// onStep: 진행 단계 문구. cancelled(): true면 그만 본다 (화면을 떠난 경우). 실패하면 작업자가 남긴 이유로 오류.
// limit: 서버가 작업을 끝내는 상한(대기 QUEUE_MAX_AGE 600초 + 실행 RUN_MAX_AGE 900초, backend/conflab_db/jobs.py)보다
// 조금 길게 둔다. 서버는 그 안에 작업을 done 또는 failed로 끝내므로, 화면이 먼저 포기해 성공한 작업을 놓치지 않는다.
export async function waitJob(jobId, { onStep, cancelled, every = 1500, limit = 26 * 60 * 1000 } = {}) {
  const t0 = Date.now();
  for (;;) {
    if (cancelled?.()) return null;
    const r = await api("GET", `/api/jobs/${jobId}`);
    if (r.job.status === "done") return r;
    if (r.job.status === "failed") throw new ApiError("job", errorMessage("job", r.job.error));
    onStep?.(r.job.step || "대기 중");
    if (Date.now() - t0 > limit) throw new ApiError("timeout", "AI 작업이 오래 걸림 · 잠시 뒤 새로고침해 확인해 주세요");
    await new Promise((res) => window.setTimeout(res, every));
  }
}

// 관리 화면(admin/)이 쓰는 'HH:MM' (DB 시각 문자열에서 그대로 자름). 참가자 화면은 now.js의 시각 도우미를 쓴다
export const hhmm = (ts) => (ts || "").slice(11, 16);
