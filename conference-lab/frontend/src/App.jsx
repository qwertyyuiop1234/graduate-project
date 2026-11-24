// 앱 틀 (v4): 로그인 · 학회 데이터 · 머리줄(휴대폰 48 / 데스크톱 56) · 하단 탭 4칸 · 알림 · 위치 시트 · 연구 프로필.
// 화면은 모두 같은 ctx를 props로 받는다 (아래 ctx 설명). 공용 컴포넌트는 같은 ctx를 useShell()로 읽는다.
// 권한 검사는 서버가 한다 (AGENTS.md §3). 화면은 서버가 준 데이터만 보여 준다.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { LayerProvider } from "@astryxdesign/core/Layer";
import { useToast } from "@astryxdesign/core/Toast";
import { TopNav, TopNavItem } from "@astryxdesign/core/TopNav";
import { Button } from "@astryxdesign/core/Button";
import { Banner } from "@astryxdesign/core/Banner";
import { Spinner } from "@astryxdesign/core/Spinner";
import {
  DropdownMenu, DropdownMenuDivider, DropdownMenuItem,
} from "@astryxdesign/core/DropdownMenu";
import { api, ApiError, DEFAULT_SLUG, clearPending, flushPending } from "./api.js";
import { conferencePhase, fmtDay, hhmm, isEnded, isLive, sameDay, syncDemoNow, tsAbs, useClock } from "./now.js";
import {
  BottomBarContext, Ico, LocationSheet, ShellContext, conflictGroups, dismissRecommendation, findConflicts, flushDismissals, roomLabel,
  routeOf, useHash, useHiddenRecs, useIsPhone,
} from "./ui/index.js";
import Login from "./Login.jsx";
import Home from "./Home.jsx";
import Timetable from "./Timetable.jsx";
import MySchedule from "./MySchedule.jsx";
import Talk from "./Talk.jsx";
import Research from "./Research.jsx";
import ProfileDialog from "./ProfileDialog.jsx";
import ProfileSetup, { laterKey } from "./ProfileSetup.jsx";
import Admin from "./admin/Admin.jsx";
import ConferenceList from "./admin/ConferenceList.jsx";
import MyTalks from "./MyTalks.jsx";

const ST_TOAST = { attend: "내 일정에 추가함 · 참석", material_only: "자료만 저장으로 바꿈" };
const NAV = [["home", "홈", "home", ""], ["timetable", "시간표", "grid", "timetable"], ["mine", "내 일정", "cal", "mine"], ["research", "내 연구", "user", "research"]];
const SPEAKER_NAV = ["my-talks", "내 발표", "present", "my-talks"]; // 발표자 역할이 있을 때만 '내 연구' 옆에
const ADMIN_NAV = ["admin", "관리", "gear", "admin/members"]; // 주최자: 내 일정·내 연구 대신 관리 (2026-11-19 사용자 결정)

export default function App() {
  const phone = useIsPhone();
  // 휴대폰 하단 탭(60px)을 토스트·떠 있는 층이 가리지 않게
  return (
    <LayerProvider inset={phone ? { blockEnd: 64 } : undefined} toast={{ position: phone ? "bottomStart" : "bottomEnd", maxVisible: 3 }}>
      <Shell phone={phone} />
    </LayerProvider>
  );
}

function Shell({ phone }) {
  const hash = useHash();
  const route = routeOf(hash, DEFAULT_SLUG);
  const [me, setMe] = useState(undefined); // undefined = 확인 중, null = 로그인 필요
  const [conf, setConf] = useState(null);
  const [mine, setMine] = useState(null);
  const [error, setError] = useState("");
  const [noAccess, setNoAccess] = useState(false); // 없는 학회이거나 멤버가 아님 (서버는 둘 다 404로 답한다)
  const [profileOpen, setProfileOpen] = useState(false); // 연구 프로필 수정 창 (처음 입력은 profile-setup 화면)
  const [loc, setLoc] = useState(null); // 위치 시트 대상 (호실 코드 또는 장소 이름)
  const [bottomBar, setBottomBar] = useState(null);
  const [skipping, setSkipping] = useState(false);
  const firstHash = useRef(window.location.hash || "#/");
  const skipDone = useRef(false);
  const setupAsked = useRef(false);
  const showToast = useToast();
  const slug = route.slug;
  const base = `#/c/${slug}`;

  // 시연 시계 (?now=) 와 예전 주소
  useEffect(() => {
    syncDemoNow();
    if (route.redirect) window.location.replace(route.redirect);
  }, [hash]); // eslint-disable-line react-hooks/exhaustive-deps
  // 화면이 바뀌면 맨 위로
  const pageKey = `${route.page}:${route.slug}:${route.id}`;
  useEffect(() => { window.scrollTo(0, 0); }, [pageKey]);
  // 발표 상세의 '‹ 시간표 / ‹ 홈 / ‹ 내 일정' (들어온 곳, §2.1): 발표가 아닌 마지막 화면을 기억한다
  const lastPage = useRef({ page: "timetable", hash: null });
  if (["home", "timetable", "mine", "research", "my-talks", "admin"].includes(route.page)) lastPage.current = { page: route.page, hash: window.location.hash };

  // 알림: Astryx 토스트. 오류는 닫기를 눌러야 닫힌다. opts.undo가 있으면 [되돌리기], opts.action {label, href|onClick}이면 그 버튼
  const notify = useCallback((msg, tone, opts = {}) => {
    const error = tone === "error";
    let dismiss = () => {};
    const act = opts.undo ? { label: "되돌리기", onClick: opts.undo } : opts.action || null;
    const endContent = act ? (
      <Button size="sm" variant="ghost" label={act.label} href={act.href}
        onClick={() => { dismiss(); act.onClick?.(); }} />
    ) : undefined;
    dismiss = showToast({
      body: error ? <span className="v4-toast-msg"><Ico name="warn" />{msg}</span> : msg,
      type: error ? "error" : "info",
      endContent,
      autoHideDuration: act ? 8000 : 4000,
      uniqueID: opts.id,
    });
  }, [showToast]);

  const load = useCallback(async () => {
    try {
      const user = await api("GET", "/api/me");
      // 로그인이 끊겨 저장하지 못한 노트를 먼저 보낸다 (그 뒤 화면이 서버 값을 읽는다)
      const { saved: flushed, stale } = await flushPending(user.id);
      setMe(user); // 학회 정보를 못 불러와도 오류를 보여 줄 수 있게 먼저 정한다
      setError("");
      setNoAccess(false);
      if (!slug) {
        setConf(null);
        setMine(null);
        return;
      }
      const [cv, m] = await Promise.all([api("GET", `/api/conferences/${slug}`), api("GET", `/api/conferences/${slug}/mine`)]);
      setConf(cv);
      setMine(m);
      if (flushed || stale) {
        notify(`저장하지 못했던 노트 ${flushed}개를 저장함${stale ? ` · ${stale}개는 다른 곳에서 더 새로 써서 버림` : ""}`);
      }
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) setMe(null);
      else {
        setConf(null);
        if (e.status === 404 || e.status === 403) setNoAccess(true);
        else setError(e.message);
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

  // D1: 처음 #/ 로 들어왔고 학회가 1개면 학회 목록을 건너뛰고 그 학회 홈으로 (메뉴로 목록을 연 경우는 그대로)
  useEffect(() => {
    if (!me || route.page !== "list" || skipDone.current) return;
    skipDone.current = true;
    const first = routeOf(firstHash.current, DEFAULT_SLUG);
    const asked = (q) => Object.keys(q).some((k) => k !== "now"); // ?join=1 · ?create=1 처럼 목록에서 할 일이 있으면 건너뛰지 않음
    if (first.page !== "list" || asked(first.query) || asked(route.query)) return;
    setSkipping(true);
    api("GET", "/api/conferences").then((list) => {
      if (list.length === 1) window.location.replace(`#/c/${list[0].slug}/`);
    }).catch(() => {}).finally(() => setSkipping(false));
  }, [me, route.page]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (route.page !== "list") skipDone.current = true; }, [route.page]);

  const refreshMine = useCallback(async () => {
    if (!slug) return;
    try {
      setMine(await api("GET", `/api/conferences/${slug}/mine`));
    } catch (e) {
      notify(`불러오지 못함 · ${e.message}`, "error");
    }
  }, [notify, slug]);

  // ---------------------------------------------------------------- 학회 데이터 파생값
  const clock = useClock(conf?.conference?.timezone);
  const rooms = useMemo(() => conf?.timetable?.rooms || [], [conf]);
  const commons = useMemo(() => conf?.timetable?.common_events || [], [conf]);
  const talks = useMemo(() => {
    const out = {};
    for (const r of rooms) {
      for (const s of r.sessions) {
        for (const t of s.talks) {
          out[t.id] = { ...t, room: r.code, roomName: r.name, roomFloor: r.floor, roomTrack: r.track, roomId: r.id, session: s.name, sessionId: s.id };
        }
      }
    }
    return out;
  }, [rooms]);
  const talkList = useMemo(() => Object.values(talks)
    .sort((a, b) => tsAbs(a.starts_at) - tsAbs(b.starts_at) || String(a.room).localeCompare(String(b.room))), [talks]);
  const saved = useMemo(() => new Map((mine?.schedule || []).map((s) => [s.talk_id, s.status])), [mine]);
  const savedRef = useRef(saved); // 되돌리기처럼 나중에 부르는 함수가 최신 상태를 보게
  savedRef.current = saved;
  const conflicts = useMemo(() => findConflicts(talks, saved), [talks, saved]);
  const groups = useMemo(() => conflictGroups(talks, saved, conflicts), [talks, saved, conflicts]);
  // '관심 없음'을 누르고 되돌리기를 기다리는 추천은 바로 뺀다 (ui/recs.js: 시간표 거르기·표시 줄·홈 추천이 같이 바뀜)
  const hiddenRecs = useHiddenRecs();
  const recs = useMemo(() => new Map((mine?.recommendations?.items || []).filter((it) => !hiddenRecs.has(it.talk_id))
    .map((it) => [it.talk_id, { ...it, ai: it.reason_source === "ai" }])), [mine, hiddenRecs]);
  // 시간표는 첫날만 불러온다. 다른 날 저장한 발표는 개수만 알린다
  const shown = [...saved.keys()].filter((id) => talks[id]).length;
  const otherDays = saved.size - shown;
  const conflictsOf = useCallback((id) => conflicts.get(id) || [], [conflicts]);
  const recOf = useCallback((id) => recs.get(id) || null, [recs]);

  // 오늘 내 일정: 진행 중 · 다음(겹침이면 묶음) · 끝난 것
  const myDay = useMemo(() => {
    const attendToday = talkList.filter((t) => saved.get(t.id) === "attend" && sameDay(t.starts_at, clock));
    const live = attendToday.find((t) => isLive(t, clock)) || null;
    const first = attendToday.find((t) => tsAbs(t.starts_at) > clock.abs) || null;
    let next = null;
    if (first) {
      const items = [first, ...(conflicts.get(first.id) || [])]
        .filter((t, i, a) => a.findIndex((x) => x.id === t.id) === i)
        .sort((a, b) => String(a.room).localeCompare(String(b.room)));
      next = { start: first.starts_at, end: items.reduce((e, t) => (tsAbs(t.ends_at) > tsAbs(e) ? t.ends_at : e), first.ends_at),
        items, conflict: items.length > 1 };
    }
    const ended = talkList.filter((t) => saved.has(t.id) && isEnded(t, clock));
    return { live, next, ended, attendToday };
  }, [talkList, saved, clock, conflicts]);

  // ---------------------------------------------------------------- 내 일정 바꾸기
  const applyLocal = (changes) => setMine((m) => {
    if (!m) return m;
    let sch = [...(m.schedule || [])];
    for (const [id, st] of changes) {
      sch = sch.filter((s) => s.talk_id !== id);
      if (st) sch.push({ talk_id: id, status: st });
    }
    return { ...m, schedule: sch };
  });
  const putStatus = (id, st) => (st ? api("PUT", `/api/schedule/${id}`, { status: st }) : api("DELETE", `/api/schedule/${id}`));

  // 상태 바꾸기: status = "attend" | "material_only" | null(빼기). 빼면 [되돌리기]. 성공하면 true
  const setSchedule = useCallback(async (id, status, opts = {}) => {
    const prev = savedRef.current.get(id) || null;
    if (prev === (status || null)) return true;
    applyLocal([[id, status || null]]);
    try {
      await putStatus(id, status || null);
      await refreshMine();
      if (!opts.quiet) {
        if (!status) notify("내 일정에서 뺌", undefined, { undo: () => setSchedule(id, prev, { quiet: true }) });
        else notify(prev === "material_only" && status === "attend" ? "참석으로 바꿈" : ST_TOAST[status]);
      }
      return true;
    } catch (e) {
      await refreshMine();
      notify("바꾸지 못함 · 다시 시도", "error");
      return false;
    }
  }, [refreshMine, notify]); // eslint-disable-line react-hooks/exhaustive-deps

  // 겹침 해결 (D25): 이 발표만 참석, 겹치는 '참석' 발표는 '자료만 저장'. [되돌리기]
  const attendOnly = useCallback(async (id) => {
    const t = talks[id];
    if (!t) return false;
    const saved = savedRef.current;
    const others = findConflicts(talks, new Map([...saved, [id, "attend"]])).get(id) || [];
    const changes = [[id, "attend"], ...others.map((o) => [o.id, "material_only"])];
    const before = changes.map(([tid]) => [tid, saved.get(tid) || null]);
    applyLocal(changes);
    try {
      for (const [tid, st] of changes) if ((saved.get(tid) || null) !== st) await putStatus(tid, st);
      await refreshMine();
      const restore = async () => {
        applyLocal(before);
        try {
          for (const [tid, st] of before) await putStatus(tid, st);
        } catch {
          notify("되돌리지 못함 · 다시 시도", "error");
        }
        await refreshMine();
      };
      notify(`${t.room}호만 참석함${others.length ? ` · ${others.map((o) => `${o.room}호`).join("·")}는 자료만 저장` : ""}`, undefined, { undo: restore });
      return true;
    } catch {
      await refreshMine();
      notify("바꾸지 못함 · 다시 시도", "error");
      return false;
    }
  }, [talks, refreshMine, notify]); // eslint-disable-line react-hooks/exhaustive-deps

  // 추천에서 빼기 ('관심 없음', D9): 바로 숨기고 [되돌리기]. 되돌리지 않으면 잠시 뒤 서버에 기록한다 (평가 데이터로 남음).
  // 누른 사람의 id를 같이 넘겨, 기다리는 동안 계정이 바뀌면 그 계정에 기록하지 않게 한다
  const meId = me?.id;
  const dismissRec = useCallback((id) => dismissRecommendation(id, { notify, refreshMine, userId: meId }), [refreshMine, notify, meId]);

  const logout = async () => {
    try {
      await flushPending(me.id); // 못 보낸 노트를 먼저 보내고
      await flushDismissals(me.id); // 되돌리기를 기다리던 '관심 없음'도 이 계정으로 바로 기록한다 (다음 사람 계정에 남지 않게)
      await api("POST", "/api/logout");
      clearPending(me.id); // 남은 보관본은 이 브라우저에서 지운다
      setMe(null);
      setConf(null);
      setMine(null);
    } catch (e) {
      notify(`로그아웃하지 못함 · ${e.message}`, "error");
    }
  };

  // §2.2: 연구 프로필이 없으면 홈 전에 처음 한 번 프로필 입력 화면 (#/c/<slug>/profile-setup, '나중에 입력' 가능, 이 탭에서는 다시 묻지 않음)
  useEffect(() => {
    if (!me || !mine || mine.profile || setupAsked.current || route.page !== "home") return;
    setupAsked.current = true;
    let later = false;
    try { later = window.sessionStorage.getItem(laterKey(me.id)) === "1"; } catch { /* 없음 */ }
    if (!later) window.location.replace(`${base}/profile-setup`);
  }, [me, mine, route.page]); // eslint-disable-line react-hooks/exhaustive-deps

  const fictional = !!conf && (!!conf.conference.is_fictional || /\(가상\)/.test(conf.conference.name || ""));
  const BACK_LABEL = { home: "홈", timetable: "시간표", mine: "내 일정", research: "내 연구", "my-talks": "내 발표", admin: "관리" };
  const back = lastPage.current;
  const backTo = { page: back.page, label: BACK_LABEL[back.page], href: back.hash || `${base}/timetable` };
  const phase = conf ? conferencePhase(conf.conference, clock) : null;
  const isOrganizer = !!conf?.roles?.includes("organizer");
  const isSpeaker = !!conf?.roles?.includes("speaker");
  const nav = [
    ...(isOrganizer ? NAV.filter(([k]) => k !== "mine" && k !== "research") : NAV),
    ...(isSpeaker ? [SPEAKER_NAV] : []),
    ...(isOrganizer ? [ADMIN_NAV] : []),
  ];

  const ctx = conf && me ? {
    me, conf, mine, profile: mine?.profile || null, slug, base, route, query: route.query,
    talks, talkList, rooms, commons, saved, otherDays, conflictsOf, conflictGroups: groups, recOf,
    clock, phase, myDay, fictional, isOrganizer, isPhone: phone, backTo,
    setSchedule, attendOnly, dismissRec, notify, refreshMine, reload: load,
    openProfile: () => setProfileOpen(true), openLocation: (target) => setLoc(target ?? null), logout,
  } : null;

  // ---------------------------------------------------------------- 그리기
  if (me === undefined) {
    return error ? (
      <main className="v4-main"><Banner status="error" title={`불러오지 못함 · ${error}`} endContent={<Button size="sm" label="다시 시도" onClick={load} />} /></main>
    ) : <div className="v4-center" role="status" aria-label="불러오는 중"><Spinner size="lg" /></div>;
  }
  if (me === null) return <Login onDone={load} />;

  const page = route.page;
  const pill = ctx && ["timetable", "mine", "research"].includes(page) ? <NextPill ctx={ctx} /> : null;
  // 시연 시계가 켜져 있으면 늘 보여 준다 (실제 시각처럼 보이지 않게). 휴대폰은 폭이 좁아 '시연 10:52'로 줄이고,
  // 다음 내 발표 알약과 같이 있으면 시계 아이콘만 남긴다 (학회 이름이 잘리지 않게. 이름은 aria-label · title이 그대로 맡음)
  const demoIconOnly = phone && !!pill;
  const demoTag = ctx?.clock.demo ? (
    <span className={`v4-demo ${demoIconOnly ? "v4-demo--icon" : ""}`} role="note" aria-label={`시연 시각 ${ctx.clock.hhmm} · 실제 시각이 아님`}
      title={`시연 시각 ${ctx.clock.hhmm} · 실제 시각이 아니라 시연용으로 고정한 시각`}>
      <Ico name="clock" />{!demoIconOnly && <span aria-hidden="true">{phone ? "시연" : "시연 시각"} {ctx.clock.hhmm}</span>}
    </span>
  ) : null;
  // 휴대폰 발표 상세는 화면이 앱바를 그린다 (D16). 휴대폰 처음 1회 프로필 입력은 머리줄 없이 학회 이름만 화면 위에 (§3.1, 목업 m02)
  const showHeader = !(phone && ctx && (page === "talk" || page === "profile-setup"));

  let body = null;
  if (page === "list") body = skipping ? <div className="v4-center" role="status" aria-label="불러오는 중"><Spinner size="lg" /></div> : <ConferenceList notify={notify} />;
  else if (page === "notfound") body = <main className="v4-main"><Banner status="warning" title="없는 주소임" endContent={<Button size="sm" label="내 학회 목록" href="#/" />} /></main>;
  else if (noAccess) {
    body = (
      <main className="v4-main">
        <Banner status="warning" title="없거나 들어갈 수 없는 학회" description="참가 코드가 있으면 입장할 수 있음"
          endContent={<><Button size="sm" variant="primary" label="참가 코드로 입장" href="#/?join=1" /><Button size="sm" label="내 학회 목록" href="#/" /></>} />
      </main>
    );
  } else if (error) body = <main className="v4-main"><Banner status="error" title={`불러오지 못함 · ${error}`} endContent={<Button size="sm" label="내 학회 목록" href="#/" />} /></main>;
  else if (!ctx) body = <div className="v4-center" role="status" aria-label="불러오는 중"><Spinner size="lg" /></div>;
  else if (page === "home") body = <Home {...ctx} />;
  else if (page === "timetable") body = <Timetable {...ctx} />;
  else if (page === "mine") body = <MySchedule {...ctx} />;
  else if (page === "research") body = <Research {...ctx} />;
  else if (page === "my-talks") body = <MyTalks {...ctx} onChanged={load} />;
  else if (page === "profile-setup") body = <ProfileSetup {...ctx} />;
  else if (page === "talk") body = <Talk key={`${me.id}:${route.id}`} talkId={route.id} tab={route.tab} {...ctx} />;
  else if (page === "admin") {
    body = <Admin slug={slug} tab={route.adminTab} isOrganizer={isOrganizer} notify={notify} onChanged={load} base={base} />;
  }

  const confMenu = <ConfMenu conf={conf} />;
  const acctMenu = <AccountMenu me={me} ctx={ctx} base={base} isOrganizer={isOrganizer} onProfile={() => setProfileOpen(true)} onLogout={logout} phone={phone} />;
  const navOn = (k) => (page === k ? "page" : undefined);

  return (
    <ShellContext value={ctx}>
      <BottomBarContext value={setBottomBar}>
        <button type="button" className="v4-skip" onClick={() => { const m = document.querySelector("main"); if (m) { m.setAttribute("tabindex", "-1"); m.focus(); } }}>
          본문으로 건너뛰기
        </button>
        {showHeader && (phone ? (
          <header className="v4-hdr">
            <div className="v4-hdr-l">{ctx ? confMenu : <a className="v4-confbtn" href="#/">Conference Lab</a>}</div>
            <div className="v4-hdr-r">
              {demoTag}
              {ctx && page === "home" && <span className="v4-hdr-time">{fmtDay(ctx.clock.day, "short")}{ctx.clock.demo ? "" : ` ${ctx.clock.hhmm}`}</span>}
              {pill}
              {(!ctx || page === "admin") && acctMenu}
            </div>
          </header>
        ) : (
          <header className="v4-dhdr">
            <div className="v4-dhdr-in">
              <TopNav label="주 메뉴"
                heading={(
                  <div className="v4-brand">
                    <a className="v4-logo" href={ctx ? `${base}/` : "#/"} aria-label="Conference Lab 홈">CL</a>
                    {ctx ? confMenu : <span className="v4-brand-name">Conference Lab</span>}
                  </div>
                )}
                startContent={ctx ? (
                  <div className="v4-dtabs">
                    {nav.map(([k, label, , path]) => (
                      <TopNavItem key={k} className="v4-dtab" label={label} href={`${base}/${path}`} isSelected={page === k} />
                    ))}
                  </div>
                ) : null}
                endContent={(
                  <div className="v4-hdr-end">
                    {page !== "talk" && pill}
                    {demoTag}
                    {fictional && <span className="v4-fict">가상 데이터</span>}
                    {acctMenu}
                  </div>
                )} />
            </div>
          </header>
        ))}

        {body}

        {phone && ctx && page !== "profile-setup" && (bottomBar ? <div className="v4-bbar">{bottomBar}</div> : (
          <nav className="v4-bnav" aria-label="주 메뉴">
            {nav.map(([k, label, ic, path]) => (
              <a key={k} href={`${base}/${path}`} aria-current={navOn(k)}><Ico name={ic} size={24} /><span>{label}</span></a>
            ))}
          </nav>
        ))}

        {ctx && <LocationSheet target={loc} onClose={() => setLoc(null)} ctx={ctx} />}
        <ProfileDialog isOpen={profileOpen} profile={mine?.profile} onClose={() => setProfileOpen(false)}
          onSaved={async () => { setProfileOpen(false); await refreshMine(); notify("프로필 저장함"); }} />
      </BottomBarContext>
    </ShellContext>
  );
}

// ---------------------------------------------------------------- 머리줄 조각

/** 학회 이름 ▾ 메뉴: 내 학회 목록 · 참가 코드로 입장 · 학회 만들기 */
function ConfMenu({ conf }) {
  const name = conf?.conference?.name || "";
  // '(가상)'은 잘리지 않는 접미사 (D5): 앞부분만 말줄임
  const [, stem, suffix] = name.match(/^(.*?)(\s*\(가상\))?$/) || [null, name, ""];
  return (
    <DropdownMenu alignment="start" menuWidth={240}
      renderTrigger={(p) => (
        <button {...p} type="button" className="v4-confbtn" aria-label={`${name}, 학회 메뉴`}>
          <span className="v4-confbtn-name"><span className="v4-trunc">{stem}</span>{suffix && <span className="v4-nw">&nbsp;(가상)</span>}</span>
          <Ico name="chevD" />
        </button>
      )}>
      <DropdownMenuItem label="내 학회 목록" href="#/" />
      <DropdownMenuItem label="참가 코드로 입장" href="#/?join=1" />
      <DropdownMenuDivider />
      <DropdownMenuItem label="학회 만들기 (주최자)" href="#/?create=1" />
    </DropdownMenu>
  );
}

/** 계정 ▾ 메뉴: 연구 프로필 · 내 연구(주최자 아님) · 내 학회 목록 · 로그아웃. 관리는 머리줄 탭으로 (주최자) */
function AccountMenu({ me, ctx, base, isOrganizer, onProfile, onLogout, phone }) {
  const name = me?.name || "계정";
  return (
    <DropdownMenu alignment="end" menuWidth={220}
      header={<p className="v4-t-meta v4-ink2" style={{ margin: 0, padding: "8px 12px 4px" }}>{name} · {me?.email}</p>}
      renderTrigger={(p) => (
        <button {...p} type="button" className="v4-acct" aria-label={`계정 메뉴: ${name}`}>
          <span className="v4-av" aria-hidden="true">{name.slice(0, 1)}</span>
          {!phone && <span>{name}</span>}
          <Ico name="chevD" />
        </button>
      )}>
      {ctx && <DropdownMenuItem label="연구 프로필" onClick={onProfile} />}
      {ctx && !isOrganizer && <DropdownMenuItem label="내 연구" href={`${base}/research`} />}
      <DropdownMenuItem label="내 학회 목록" href="#/" />
      <DropdownMenuDivider />
      <DropdownMenuItem label="로그아웃" onClick={onLogout} />
    </DropdownMenu>
  );
}

/** 다음 내 발표 알약 (D4): 다음 · 겹침 · 없음 · 학회 전 · 학회 끝남 */
function NextPill({ ctx }) {
  const { phase, myDay, base, conf } = ctx;
  if (phase.phase === "before") {
    const first = conf.timetable.common_events[0]?.starts_at || ctx.talkList[0]?.starts_at;
    return (
      <a className="v4-pill" href={`${base}/mine`} aria-label={`학회 ${fmtDay(conf.conference.start_date)} 시작, 내 일정 보기`}>
        <span className="v4-pill-t">{fmtDay(conf.conference.start_date)} 시작{first ? ` ${hhmm(first)}` : ""}</span><Ico name="chevR" />
      </a>
    );
  }
  if (phase.phase === "after") return <span className="v4-pill v4-pill--plain">학회 끝남</span>;
  const g = myDay.next;
  if (!g) return <span className="v4-pill v4-pill--plain">오늘 남은 내 발표 없음</span>;
  if (g.conflict) {
    return (
      <a className="v4-pill v4-pill--conflict" href={`${base}/mine`} aria-label={`${hhmm(g.start)} 겹침, 내 일정에서 하나 고르기`}>
        <Ico name="warn" /><span className="v4-pill-t">{hhmm(g.start)} 겹침</span><Ico name="chevR" />
      </a>
    );
  }
  const t = g.items[0];
  return (
    <a className="v4-pill" href={`${base}/talk/${t.id}`} aria-label={`다음 내 발표 ${hhmm(t.starts_at)}, ${roomLabel(t)}, ${t.title}`}>
      <span className="v4-pill-t v4-pill-fit"><span>다음 {hhmm(t.starts_at)}</span><span className="v4-pill-x">{"\u00a0· "}{roomLabel(t)}</span></span>
      <Ico name="chevR" />
    </a>
  );
}
