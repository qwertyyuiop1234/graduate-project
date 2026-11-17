import { useCallback, useEffect, useState } from "react";
import { api, ApiError, DEFAULT_SLUG, clearPending, day, flushPending, minutes } from "./api.js";
import Login from "./Login.jsx";
import Timetable from "./Timetable.jsx";
import MySchedule from "./MySchedule.jsx";
import Talk from "./Talk.jsx";
import ProfileDialog from "./ProfileDialog.jsx";
import Admin from "./admin/Admin.jsx";
import ConferenceList from "./admin/ConferenceList.jsx";

// 해시 라우터: #/ (내 학회 목록), #/c/<slug>/ (시간표), #/c/<slug>/mine, #/c/<slug>/talk/<id>, #/c/<slug>/admin/<tab>
// 예전 주소(#/mine, #/talk/<id>)는 기본 학회 주소로 바꾼다
function useRoute() {
  const [hash, setHash] = useState(window.location.hash || "#/");
  useEffect(() => {
    const on = () => setHash(window.location.hash || "#/");
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  const parts = hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  if (parts[0] === "mine" || parts[0] === "talk") {
    window.location.replace(`#/c/${DEFAULT_SLUG}/${parts.join("/")}`);
    return { page: "home", slug: null };
  }
  if (parts[0] !== "c" || !parts[1]) return { page: "home", slug: null };
  const [, slug, page = "tt", arg] = parts;
  return { slug, page, id: page === "talk" && arg ? Number(arg) : null, tab: page === "admin" ? arg || "members" : null };
}

export default function App() {
  const [me, setMe] = useState(undefined); // undefined = 확인 중, null = 로그인 필요
  const [conf, setConf] = useState(null);
  const [mine, setMine] = useState(null);
  const [error, setError] = useState("");
  const [showProfile, setShowProfile] = useState(false);
  const [toast, setToast] = useState({ msg: "", error: false });
  const route = useRoute();

  // 알림: 화면 낭독기는 늘 있는 상태 영역(.sr)으로 듣는다. 오류는 사라지지 않고 "닫기"를 눌러야 닫힌다
  const notify = useCallback((msg, tone) => {
    const error = tone === "error";
    setToast({ msg, error });
    window.clearTimeout(window.__toast);
    if (!error) window.__toast = window.setTimeout(() => setToast({ msg: "", error: false }), 2600);
  }, []);
  const closeToast = () => setToast({ msg: "", error: false });

  const slug = route.slug;
  const base = `#/c/${slug}`;

  const load = useCallback(async () => {
    try {
      const user = await api("GET", "/api/me");
      // 로그인이 끊겨 저장하지 못한 노트를 먼저 보낸다 (그 뒤 화면이 서버 값을 읽는다)
      const { saved: flushed, stale } = await flushPending(user.id);
      setMe(user); // 학회 정보를 못 불러와도 오류를 보여 줄 수 있게 먼저 정한다
      setError("");
      if (!slug) {
        setConf(null);
        setMine(null);
        return;
      }
      const [cv, m] = await Promise.all([api("GET", `/api/conferences/${slug}`), api("GET", `/api/conferences/${slug}/mine`)]);
      setConf(cv);
      setMine(m);
      if (flushed || stale) {
        notify(`저장하지 못했던 노트 ${flushed}개를 저장했어요${stale ? ` · ${stale}개는 다른 곳에서 더 새로 써서 버림` : ""}`);
      }
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) setMe(null);
      else {
        setConf(null);
        setError(e.status === 403 ? "이 학회의 멤버가 아니에요. 내 학회 목록에서 참가 코드로 입장할 수 있어요." : e.message);
      }
    }
  }, [notify, slug]);

  useEffect(() => {
    load();
  }, [load]);

  // 어느 요청이든 401이면 로그인 화면으로 (api.js가 알린다)
  useEffect(() => {
    const on = () => setMe(null);
    window.addEventListener("conflab:401", on);
    return () => window.removeEventListener("conflab:401", on);
  }, []);
  // 다른 탭에서 계정이 바뀌었으면 (노트 저장이 409) 지금 로그인한 계정으로 다시 불러온다
  useEffect(() => {
    const on = () => load();
    window.addEventListener("conflab:session", on);
    return () => window.removeEventListener("conflab:session", on);
  }, [load]);

  const refreshMine = async () => {
    try {
      setMine(await api("GET", `/api/conferences/${slug}/mine`));
    } catch (e) {
      notify(`불러오지 못함 · ${e.message}`, "error");
    }
  };

  const talks = {};
  if (conf) {
    for (const r of conf.timetable.rooms)
      for (const s of r.sessions)
        for (const t of s.talks) talks[t.id] = { ...t, room: r.code, roomName: r.name, session: s.name };
  }
  const saved = new Map((mine?.schedule || []).map((s) => [s.talk_id, s.status]));

  // 같은 날 다른 방의 "참석" 발표와 시간이 겹치면 충돌 ("자료만 저장"은 충돌로 보지 않는다)
  const conflictsOf = (id) => {
    const t = talks[id];
    if (!t || saved.get(id) !== "attend") return [];
    return [...saved]
      .filter(([o, st]) => o !== id && st === "attend" && talks[o] && talks[o].room !== t.room)
      .map(([o]) => talks[o])
      .filter((o) => day(o.starts_at) === day(t.starts_at)
        && minutes(o.starts_at) < minutes(t.ends_at) && minutes(t.starts_at) < minutes(o.ends_at));
  };
  // 시간표는 첫날만 불러온다. 다른 날 저장한 발표는 개수만 알린다
  const shown = [...saved.keys()].filter((id) => talks[id]).length;
  const otherDays = saved.size - shown;

  const setSchedule = async (id, status) => {
    try {
      if (status) await api("PUT", `/api/schedule/${id}`, { status });
      else await api("DELETE", `/api/schedule/${id}`);
      await refreshMine();
      notify(status ? (status === "attend" ? "내 일정에 저장했어요" : "자료만 저장했어요") : "내 일정에서 뺐어요");
    } catch (e) {
      notify(`저장 실패 · ${e.message}`, "error");
    }
  };

  // 휴대폰 폭에서 하단 내비가 있으면 본문 아래 여백을 둔다 (styles.css body.has-bnav)
  useEffect(() => {
    document.body.classList.toggle("has-bnav", !!(me && conf));
  }, [me, conf]);

  if (me === undefined) {
    return error ? <div className="info warn">불러오지 못함 · {error} <button className="link" onClick={load}>다시 시도</button></div>
      : <div className="center muted">불러오는 중…</div>;
  }
  if (me === null) return <><TopBar /><Login onDone={load} /></>;

  const ctx = { me, conf, talks, saved, otherDays, conflictsOf, setSchedule, notify, profile: mine?.profile, base, mine, refreshMine, openProfile: () => setShowProfile(true) };
  const isOrganizer = !!conf?.roles?.includes("organizer");
  const onTt = route.page === "tt" || route.page === "talk";
  return (
    <div className="app">
      <TopBar
        right={(
          <>
            {isOrganizer && (
              <a className={`btn sm ${route.page === "admin" ? "primary" : ""}`} href={`${base}/admin/members`}
                aria-current={route.page === "admin" ? "page" : undefined}>관리</a>
            )}
            <button className="profile-btn" onClick={() => setShowProfile(true)} aria-label="연구 프로필">
              <span className="avatar">{(me.name || "?").slice(0, 1)}</span><span className="pname">연구 프로필</span>
            </button>
            <button className="btn ghost sm" onClick={async () => {
              try {
                await flushPending(me.id); // 못 보낸 노트를 먼저 보내고
                await api("POST", "/api/logout");
                clearPending(me.id); // 남은 보관본은 이 브라우저에서 지운다
                setMe(null);
              } catch (e) {
                notify(`로그아웃 실패 · ${e.message}`, "error");
              }
            }}>로그아웃</button>
          </>
        )}
        tabs={conf && (
          <nav className="tabbar" aria-label="학회 메뉴">
            <a className="tab conf" href="#/" title="내 학회 목록">{conf.conference.name} <span className="chev">▾</span></a>
            <a className={`tab ${onTt ? "on" : ""}`} href={`${base}/`} aria-current={onTt ? "page" : undefined}>시간표</a>
            <a className={`tab ${route.page === "mine" ? "on" : ""}`} href={`${base}/mine`}
              aria-current={route.page === "mine" ? "page" : undefined}>내 일정 {shown ? `(${shown})` : ""}</a>
          </nav>
        )}
      />
      {error && <main><div className="info warn">불러오지 못함 · {error} <a href="#/">내 학회 목록</a></div></main>}
      {route.page === "home" && <ConferenceList notify={notify} />}
      {conf && route.page === "tt" && <Timetable {...ctx} />}
      {conf && route.page === "mine" && <MySchedule {...ctx} />}
      {conf && route.page === "talk" && route.id && <Talk key={`${me.id}:${route.id}`} talkId={route.id} {...ctx} />}
      {conf && route.page === "admin" && (
        <Admin slug={slug} tab={route.tab} isOrganizer={isOrganizer} notify={notify} onChanged={load} base={base} />
      )}
      {showProfile && (
        <ProfileDialog profile={mine?.profile} onClose={() => setShowProfile(false)}
          onSaved={async () => { setShowProfile(false); await refreshMine(); notify("연구 프로필을 저장했어요"); }} />
      )}
      {conf && (
        <nav className="bnav" aria-label="하단 메뉴">
          <a className={route.page === "home" ? "on" : ""} href="#/" aria-current={route.page === "home" ? "page" : undefined}><Icon d={ICON.home} /><span>내 학회</span></a>
          <a className={onTt ? "on" : ""} href={`${base}/`} aria-current={onTt ? "page" : undefined}><Icon d={ICON.grid} /><span>시간표</span></a>
          <a className={route.page === "mine" ? "on" : ""} href={`${base}/mine`} aria-current={route.page === "mine" ? "page" : undefined}><Icon d={ICON.star} /><span>내 일정</span></a>
        </nav>
      )}
      <div className="sr" role="status">{toast.msg}</div>
      {toast.msg && (
        <div className={`toast ${toast.error ? "error" : ""}`}>
          <span>{toast.msg}</span>
          {toast.error && <button className="link" onClick={closeToast}>닫기</button>}
        </div>
      )}
    </div>
  );
}

// 목업과 같은 선 아이콘 (mockups/index-v3.html ICO)
const ICON = {
  home: "M3 10.5 12 3l9 7.5 M5 9.5V21h14V9.5",
  grid: "M3 4h18v17H3z M3 9h18 M9 4v17 M15 4v17",
  star: "m12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2L12 17.3 6.4 20.2l1.1-6.2L3 9.6l6.2-.9z",
};
function Icon({ d }) {
  return (
    <svg className="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"
      strokeLinejoin="round" aria-hidden="true"><path d={d} /></svg>
  );
}

// 목업 상단바: 로고 · 가상 데이터 표시 · 오른쪽 버튼, 아래 학회 탭 줄
function TopBar({ right, tabs }) {
  return (
    <header className="topbar">
      <div className="topbar-in">
        <a className="logo" href="#/" aria-label="Conference Lab 내 학회"><span className="logo-mark">CL</span><span className="logo-text">Conference Lab</span></a>
        <span className="demo-badge"><span className="wide">데모 · </span>가상 데이터</span>
        <span className="spacer" />
        {right}
      </div>
      {tabs}
    </header>
  );
}
