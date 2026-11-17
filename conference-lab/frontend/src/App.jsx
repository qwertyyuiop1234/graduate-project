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
  const [toast, setToast] = useState("");
  const route = useRoute();

  const notify = useCallback((msg) => {
    setToast(msg);
    window.clearTimeout(window.__toast);
    window.__toast = window.setTimeout(() => setToast(""), 2600);
  }, []);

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
      notify(`불러오지 못함 · ${e.message}`);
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
      notify(`저장 실패 · ${e.message}`);
    }
  };

  if (me === undefined) {
    return error ? <div className="info warn">불러오지 못함 · {error} <button className="link" onClick={load}>다시 시도</button></div>
      : <div className="center muted">불러오는 중…</div>;
  }
  if (me === null) return <Login onDone={load} />;

  const ctx = { me, conf, talks, saved, otherDays, conflictsOf, setSchedule, notify, profile: mine?.profile, base };
  const isOrganizer = !!conf?.roles?.includes("organizer");
  return (
    <div className="app">
      <header className="top">
        <a className="brand" href="#/">Conference Lab</a>
        {conf && <a className="badge" href="#/" title="내 학회 목록">{conf.conference.name} ▾</a>}
        {conf && (
          <nav>
            <a className={route.page === "tt" ? "on" : ""} href={`${base}/`}>시간표</a>
            <a className={route.page === "mine" ? "on" : ""} href={`${base}/mine`}>내 일정 {shown ? `(${shown})` : ""}</a>
          </nav>
        )}
        <span className="grow" />
        {isOrganizer && (
          <a className={`btn ${route.page === "admin" ? "primary" : "ghost"}`} href={`${base}/admin/members`}>관리</a>
        )}
        <button className="btn ghost" onClick={() => setShowProfile(true)}>연구 프로필</button>
        <button className="btn ghost" onClick={async () => {
          try {
            await flushPending(me.id); // 못 보낸 노트를 먼저 보내고
            await api("POST", "/api/logout");
            clearPending(me.id); // 남은 보관본은 이 브라우저에서 지운다
            setMe(null);
          } catch (e) {
            notify(`로그아웃 실패 · ${e.message}`);
          }
        }}>로그아웃</button>
      </header>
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
      {toast && <div className="toast" role="status">{toast}</div>}
    </div>
  );
}
