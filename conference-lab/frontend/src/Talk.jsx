// 발표 상세 (#/c/<slug>/talk/<id>[/link|slides|summary|saved][?ev=…&ref=…&rs=…&sl=…&slide=…]) — v4 명세 §3.4, D15–D24, D38, D40.
// ?slide=n: 그 쪽을 열어 둔다 (내 연구의 근거 칩 · 참고 슬라이드 링크).
// 휴대폰: 앱바(‹ 들어온 곳 · 위치 · ★ 상태) → 머리 → 고정 탭 [내 연구 연결][슬라이드·노트][요약] → 내용. 담기 1개 이상이면 하단 탭 자리에 트레이.
// 데스크톱: 머리 → 7:5 (왼쪽 고정 뷰어·썸네일·노트 / 오른쪽 탭 [내 연구 연결][요약][저장한 항목 n] + 트레이).
// 서버가 준 것만 보여 준다 (권한·AI 게이트는 서버가 판단). AI 결과는 자동 저장하지 않고, 사용자가 담은 항목만 저장한다.
import "./talk.css";
import { useEffect, useMemo, useRef, useState } from "react";
import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { IconButton } from "@astryxdesign/core/IconButton";
import { Spinner } from "@astryxdesign/core/Spinner";
import { Tab, TabList } from "@astryxdesign/core/TabList";
import { api, dropPending, GIVE_UP, keepPending, readPending, waitJob } from "./api.js";
import { fmtDay, fmtIn, fmtRange, minutesUntil, sameDay, timeState, tsDay } from "./now.js";
import {
  AI_REASON, Ico, RealBadge, RoomBadge, StarButton, aiReason, isReal, qs, setQuery, speakerLabel, useBottomBar,
} from "./ui/index.js";
import { LinkPanel } from "./talk/LinkPanel.jsx";
import { SummaryPanel } from "./talk/SummaryPanel.jsx";
import { EvidenceBand, EvidenceSheet } from "./talk/Evidence.jsx";
import { MemoField, SavedDisclosure, SavedList, SlideNote } from "./talk/NotesPanel.jsx";
import { Pager, SlideFace, SourceText, Thumbs } from "./talk/SlideView.jsx";
import {
  FB, blockedOf, evidenceList, findEvidence, noteCounts, nowHM, readPicks, scrollToEl, slideCounts, splitItems, writePicks,
} from "./talk/format.js";

const PHONE_TABS = [["link", "내 연구 연결"], ["slides", "슬라이드·노트"], ["summary", "요약"]];

export default function Talk(ctx) {
  const {
    me, talkId, tab: routeTab, talks, base, query, notify, profile, isPhone, clock, backTo, conflictsOf, attendOnly, openProfile,
  } = ctx;
  const q = query || {};
  const [d, setD] = useState(null);
  const [loadError, setLoadError] = useState("");
  const [initTab, setInitTab] = useState(null); // 주소에 탭이 없을 때 처음 정한 기본 탭 (D15). 결과가 생겨도 바꾸지 않는다
  const [cur, setCur] = useState(1);
  const [touched, setTouched] = useState(false); // 사용자가 슬라이드를 직접 넘겼으면 데스크톱 첫 근거 자동 보기를 끈다
  const [bandOff, setBandOff] = useState(false); // 데스크톱 근거 띠를 닫았음
  const [running, setRunning] = useState(false);
  const [step, setStep] = useState(null); // 실시간 분석 진행 단계 (job.step)
  const [sumStep, setSumStep] = useState(null); // 요약 작업 진행 단계 (null = 안 하는 중)
  const [withNotes, setWithNotes] = useState(false); // 실행할 때마다 다시 고른다 (AGENTS §11). 기본 꺼짐
  const [runError, setRunError] = useState("");
  const [sumError, setSumError] = useState("");
  const [rerunOpen, setRerunOpenRaw] = useState(false);
  const [pickState, setPickState] = useState({ a: null, ids: [] }); // 담은 항목 (결과 id별)
  const [saving, setSaving] = useState(false);
  const [drafts, setDrafts] = useState({}); // 쪽 번호 → 입력 중인 노트. 서버 응답으로 덮어쓰지 않는다
  const [memoDraft, setMemoDraft] = useState("");
  const [noteStat, setNoteStat] = useState({}); // 저장 대상 → {s: saving|saved|error, at, kept}
  const [showAbs, setShowAbs] = useState(false);
  const [focusNext, setFocusNext] = useState(null); // 그린 뒤 포커스를 옮길 요소 id
  const noteTimers = useRef({}); // 저장 대상(슬라이드 id 또는 memo)마다 따로 기다린다
  const gone = useRef(false); // 화면을 떠나면 작업 상태 확인을 멈춘다
  const following = useRef(new Set()); // 이미 상태를 확인 중인 작업 (같은 작업을 두 번 따라가지 않게)
  const tabRef = useRef(null);
  useEffect(() => { // StrictMode(개발)는 마운트를 두 번 하므로 다시 들어올 때 되돌린다
    gone.current = false;
    return () => { gone.current = true; };
  }, []);

  // 노트 입력값(drafts·memoDraft)은 처음 한 번만 서버 값으로 채운다. 그 뒤 다시 불러와도 입력 중인 글을 덮지 않는다
  const reload = async () => {
    const data = await api("GET", `/api/talks/${talkId}`);
    setD(data);
    return data;
  };
  const load = () => {
    setLoadError("");
    reload().then((data) => {
      // 아직 보내지 못한 이 발표의 노트가 브라우저에 남아 있으면 그것을 보여 준다
      const page = Object.fromEntries((data.slides || []).map((s) => [s.id, s.page_no]));
      const pend = Object.values(readPending()).filter((p) => p.userId === me?.id && p.talkId === talkId);
      setMemoDraft(pend.find((p) => p.slideId === null)?.body ?? (data.memo || ""));
      setDrafts(Object.fromEntries(pend.filter((p) => page[p.slideId]).map((p) => [page[p.slideId], p.body])));
      // 기본 탭 (D15): 근거 자료가 없으면 슬라이드·노트, 끝났거나 결과가 있으면 내 연구 연결, 그 밖은 슬라이드·노트
      const tt = talks[talkId];
      const usable = data.access === "ok" && !aiReason(tt);
      const ended = tt ? timeState(tt, clock) === "past" : false;
      setInitTab(!usable ? "slides" : ended || data.analysis ? "link" : "slides");
      // 내 연구에서 근거 칩으로 들어왔으면 그 쪽을 연다 (데스크톱은 첫 근거 자동 보기 대신 그 쪽)
      const want = Number(q.slide);
      if (Number.isInteger(want) && want >= 1 && want <= (data.slides || []).length) {
        setCur(want);
        setTouched(true);
      }
      // 새로고침 전에 요청한 작업이 아직 끝나지 않았으면 계속 진행 상황을 보여 준다
      if (data.jobs?.analysis) follow(data.jobs.analysis.id);
      if (data.jobs?.summary) followSummary(data.jobs.summary.id);
    }).catch((e) => {
      if (e.status === 401) return; // 로그인 화면으로 간다
      setLoadError(e.status === 404 ? "발표를 찾을 수 없음" : e.status === 403 ? "이 발표를 볼 권한 없음" : e.message);
    });
  };
  useEffect(load, [talkId]); // eslint-disable-line react-hooks/exhaustive-deps

  // 그린 뒤 포커스 옮기기 (실행 → 단계 표시, 결과 도착 → 출처 줄, 저장 → '저장함 n', 빼기 → 저장한 항목 머리 …).
  // 누른 버튼이 사라지는 곳에서 포커스가 <body>로 떨어지지 않게 한다. 배열이면 처음 찾은 요소로
  useEffect(() => {
    if (!focusNext) return;
    const el = [focusNext].flat().map((id) => document.getElementById(id)).find(Boolean);
    if (el) el.focus();
    setFocusNext(null);
  }, [focusNext, d, running]);

  // 실시간 작업자 상태(live_ai)는 화면을 연 때 한 번 읽는다. 다른 창에 다녀오면 다시 읽어 버튼과 SendLine을 맞춘다
  // (서버도 화면이 보여 준 방식(live)을 받아 꺼짐 상태로 누른 요청은 줄 세우지 않는다)
  useEffect(() => {
    const refresh = () => {
      if (document.visibilityState === "hidden") return;
      api("GET", `/api/talks/${talkId}`).then((data) => {
        if (!gone.current) setD((prev) => (prev && prev.live_ai !== data.live_ai ? { ...prev, live_ai: data.live_ai } : prev));
      }).catch(() => {});
    };
    window.addEventListener("focus", refresh);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      window.removeEventListener("focus", refresh);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [talkId]);

  // ---------------------------------------------------------------- 파생값
  const t0 = talks[talkId];
  // 시간표는 첫날만 불러온다. 다른 날 발표면 서버가 준 제목만으로 그린다
  const t = t0 || (d ? {
    id: talkId, title: d.talk.title, demo_label: d.talk.demo_label,
    ai_reason: d.access === "ok" ? null : d.access === "no_material" ? "no_material" : "not_viewable",
  } : null);
  const slides = d?.slides || [];
  const total = slides.length;
  const counts = useMemo(() => slideCounts(slides), [slides]);
  const result = d?.analysis || null;
  const split = useMemo(() => splitItems(result?.items || []), [result]);
  const evList = useMemo(() => evidenceList(split.facts), [split]);
  const itemsById = useMemo(() => Object.fromEntries((result?.items || []).map((i) => [i.id, i])), [result]);
  const reason = t ? aiReason(t) : null;
  const blocked = d && t ? blockedOf(t, d.access, reason) : null;
  const live = !!d?.live_ai;
  const tab = routeTab || initTab || "slides";
  tabRef.current = tab;
  const phoneTab = tab === "saved" ? "slides" : tab;
  const deskTab = tab === "slides" ? "link" : tab;

  // 담은 항목: 발표별로 이 탭(sessionStorage)에 남긴다 (D16). 결과가 바뀌면 버린다
  useEffect(() => {
    if (result?.id != null && pickState.a !== result.id) setPickState({ a: result.id, ids: readPicks(me.id, talkId, result.id) });
  }, [result?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const pickIds = (pickState.a === result?.id ? pickState.ids : []).filter((id) => itemsById[id] && !itemsById[id].saved);
  const picks = new Set(pickIds);
  const setPicks = (ids) => {
    if (!result) return;
    setPickState({ a: result.id, ids });
    writePicks(me.id, talkId, result.id, ids);
  };
  const onPick = (id, on) => setPicks(on ? [...new Set([...pickIds, id])] : pickIds.filter((x) => x !== id));

  // 노트 (화면에 보이는 값 = 입력 중인 값 우선)
  const notesShown = useMemo(() => {
    const out = { ...(d?.notes || {}) };
    for (const [p, b] of Object.entries(drafts)) out[String(p)] = b;
    return out;
  }, [d, drafts]);
  // 함께 보낼 노트 개수: 서버에 저장된 노트 중 작업자가 실제로 보내는 것만 (추출 실패 쪽 노트 · 아직 못 보낸 입력은 빼고 셈)
  const notes = noteCounts(d?.notes, d?.memo, slides);

  // ---------------------------------------------------------------- 주소 (탭 · 근거 시트)
  const goTab = (k, extra = {}) => {
    window.location.replace(`${base}/talk/${talkId}/${k}${qs({ ...q, ev: null, ref: null, rs: null, sl: null, slide: null, ...extra })}`);
  };
  const closeSheet = () => setQuery({ ev: null, ref: null, rs: null, sl: null });
  const openEv = (id) => { setBandOff(false); setQuery({ ev: id, ref: null, rs: null, sl: null }); };
  const openRef = (id, page) => setQuery({ ref: id, rs: page, ev: null, sl: null });
  const go = (n) => {
    setCur(Math.min(Math.max(1, n), Math.max(1, total)));
    setTouched(true);
    if (q.ev || q.ref || q.sl) closeSheet();
  };
  const openSlidesAt = (n) => {
    setCur(n);
    setTouched(true);
    goTab("slides");
  };
  const openSlide = (n) => { // 요약·저장 항목의 근거 슬라이드
    if (isPhone) setQuery({ sl: n, ev: null, ref: null, rs: null });
    else go(n);
  };

  // 근거 보기 상태 (?ev= 사실 근거, ?ref= AI 제안 참고 슬라이드, ?sl= 요약 근거)
  let mode = null;
  const evi = findEvidence(evList, q.ev);
  if (evi >= 0) mode = { kind: "ev", ev: evList[evi], i: evi, n: evList.length, page: evList[evi].page };
  else if (q.ref && itemsById[q.ref] && itemsById[q.ref].kind !== "fact") {
    const item = itemsById[q.ref];
    const g = split.groups.find((x) => x.items.includes(item));
    const pages = item.pages || [];
    const rs = Number(q.rs);
    mode = { kind: "ref", item, page: pages.includes(rs) ? rs : pages[0] || 1, name: g ? `${g.name} ${g.items.indexOf(item) + 1}` : "AI 제안" };
  } else if (q.sl && Number(q.sl) >= 1 && Number(q.sl) <= total) mode = { kind: "sl", page: Number(q.sl) };
  // 데스크톱: 결과가 있으면 처음에는 사실 1의 근거를 뷰어에 띄운다 (사용자가 넘기거나 닫기 전까지)
  if (!mode && !isPhone && deskTab === "link" && result && evList.length && !touched && !bandOff && !q.ev && !q.ref) {
    mode = { kind: "ev", ev: evList[0], i: 0, n: evList.length, page: evList[0].page, auto: true };
  }
  const deskMode = mode && mode.kind !== "sl" ? mode : null;
  const vslide = !isPhone && deskMode ? deskMode.page : cur; // 데스크톱 뷰어가 보여 주는 쪽

  // ---------------------------------------------------------------- 노트 저장
  // 저장 대상마다 0.5초 기다렸다 보낸다. 보내기 전에 브라우저에 보관해 두고, 저장되면 지운다 (로그인이 끊겨도 남는다)
  const stat = (key, v) => setNoteStat((s) => ({ ...s, [key]: v }));
  const saveNote = (body, slideId, page, delay = 500) => {
    const key = slideId ?? "memo";
    window.clearTimeout(noteTimers.current[key]);
    noteTimers.current[key] = window.setTimeout(async () => {
      keepPending(me?.id, talkId, slideId, body);
      stat(key, { s: "saving" });
      try {
        await api("PUT", `/api/talks/${talkId}/notes`, { slide_id: slideId ?? null, body, expect_user_id: me?.id ?? null });
        dropPending(me?.id, talkId, slideId, body);
        stat(key, { s: "saved", at: nowHM() });
        // 다시 불러오지 않고 이 값만 반영한다 (그 사이 입력한 글을 덮지 않게)
        setD((prev) => (slideId == null ? { ...prev, memo: body } : { ...prev, notes: { ...prev.notes, [String(page)]: body } }));
      } catch (e) {
        if (e.status === 401) return; // 로그인 화면으로 간다. 보관한 노트는 다시 로그인하면 저장한다
        if (e.status === 409) { // 다른 탭에서 계정이 바뀌었다. 보관본은 원래 사용자가 다시 로그인하면 저장한다
          stat(key, { s: "error", kept: true, body, slideId, page });
          notify(e.message, "error");
          window.dispatchEvent(new Event("conflab:session"));
          return;
        }
        if (GIVE_UP.includes(e.status)) {
          dropPending(me?.id, talkId, slideId, body);
          stat(key, { s: "error", body, slideId, page });
          notify(`노트 저장 실패 · ${e.message}`, "error");
        } else { // 연결 끊김·서버 오류: 이 브라우저에 남겨 두고 새로고침하거나 다시 로그인하면 보낸다
          stat(key, { s: "error", kept: true, body, slideId, page });
          notify("노트를 아직 못 보냄 · 이 브라우저에 보관함 (새로고침하면 다시 보냄)", "error", { id: "talk-note-err" });
        }
      }
    }, delay);
  };
  const retryNote = (key) => {
    const st = noteStat[key];
    if (st?.s === "error") saveNote(st.body, st.slideId ?? null, st.page, 0);
  };

  // ---------------------------------------------------------------- 실시간 작업 (분석 · 요약)
  // 실시간 분석 작업이 끝날 때까지 기다렸다가 결과를 다시 읽는다
  async function follow(jobId) {
    if (following.current.has(jobId)) return;
    following.current.add(jobId);
    setRunning(true);
    setRunError("");
    setStep("대기 중");
    try {
      const r = await waitJob(jobId, { onStep: setStep, cancelled: () => gone.current });
      if (r) {
        await reload();
        setFocusNext("talk-prov");
        if (tabRef.current !== "link" && !gone.current) {
          notify("내 연구 연결 결과가 나옴", undefined, { action: { label: "보기", onClick: () => goTab("link") } });
        }
      }
    } catch (e) {
      if (!gone.current) {
        setRunError(e.message);
        setRerunOpenRaw(true); // 다시 실행 실패면 패널을 펼쳐 둔다 (결과가 없으면 쓰이지 않음)
      }
    }
    following.current.delete(jobId);
    setStep(null);
    setRunning(false);
  }

  async function followSummary(jobId) {
    if (following.current.has(jobId)) return;
    following.current.add(jobId);
    setSumError("");
    setSumStep("대기 중");
    try {
      const r = await waitJob(jobId, { onStep: setSumStep, cancelled: () => gone.current });
      if (r) {
        await reload();
        if (tabRef.current === "summary") setFocusNext("talk-sum-h");
      }
    } catch (e) {
      if (!gone.current) {
        setSumError(e.message);
        if (tabRef.current === "summary") setFocusNext("runS");
      }
    }
    following.current.delete(jobId);
    setSumStep(null);
  }

  const run = async () => {
    const include = live && withNotes && notes.total > 0;
    setWithNotes(false); // 다음 실행에서 다시 고른다
    setRunning(true);
    setRunError("");
    setFocusNext(result ? "talk-prov" : "talk-run-h");
    try {
      // live: 누를 때 화면이 보여 준 방식. 꺼짐('외부로 보내지 않음')으로 누르면 그 사이 작업자가 켜졌어도 서버가 줄 세우지 않는다
      const r = await api("POST", `/api/talks/${talkId}/analysis`, { include_notes: include, live });
      if (r.job) {
        setRerunOpenRaw(false);
        return follow(r.job.id); // 작업자가 처리한다
      }
      await reload(); // 작업자가 꺼져 있으면 미리 만든 결과·예시를 바로 받는다
      setRerunOpenRaw(false);
      setFocusNext("talk-prov");
    } catch (e) {
      setRunError(e.message);
      setRerunOpenRaw(true);
      setFocusNext(null);
    }
    setRunning(false);
  };

  const makeSummary = async () => {
    setSumError("");
    setSumStep("대기 중");
    setFocusNext("talk-sum-busy"); // 누른 버튼이 '만드는 중' 카드로 바뀌므로 그 카드로
    try {
      const r = await api("POST", `/api/talks/${talkId}/summary`);
      if (r.job) return followSummary(r.job.id);
      await reload();
      setFocusNext("talk-sum-h");
    } catch (e) {
      setSumError(e.message);
      setFocusNext("runS");
    }
    setSumStep(null);
  };

  // 다시 실행 패널은 펼칠 때마다 노트를 꺼짐으로 되돌린다 (D23)
  const setRerunOpen = (open) => {
    if (open) setWithNotes(false);
    setRerunOpenRaw(open);
  };
  const openRerunSetup = () => {
    setRerunOpen(true);
    window.setTimeout(() => scrollToEl(document.getElementById("talk-rerun-h")), 0);
  };

  // ---------------------------------------------------------------- 피드백 · 저장
  const patchItem = (id, patch) => setD((prev) => (prev?.analysis ? {
    ...prev, analysis: { ...prev.analysis, items: prev.analysis.items.map((i) => (i.id === id ? { ...i, ...patch } : i)) },
  } : prev));
  const onFeedback = async (it, label) => {
    const prev = it.feedback || null;
    patchItem(it.id, { feedback: label });
    try {
      await api("POST", `/api/analysis-items/${it.id}/feedback`, { label });
      notify(`${FB[label]}으로 기록함`, undefined, { id: "talk-fb" });
    } catch (e) {
      patchItem(it.id, { feedback: prev });
      notify(`기록하지 못함 · ${e.message}`, "error");
    }
  };

  const savePicks = async () => {
    const ids = pickIds;
    if (!ids.length || saving) return;
    setSaving(true);
    let n = 0;
    try {
      for (const id of ids) {
        await api("POST", `/api/analysis-items/${id}/save`);
        n += 1;
      }
      await reload();
      setPicks([]);
      setFocusNext(["talk-savedlink", "talk-prov"]); // 트레이가 사라지므로 '저장함 n ›'으로
      notify(`내 연구에 ${n}개 저장함`, undefined, { action: { label: "보기", href: `${base}/research` } });
    } catch (e) {
      await reload().catch(() => {}); // 저장된 것은 '저장됨'으로 바뀌고, 남은 것은 담은 채로 둔다
      notify(`저장하지 못함${n ? ` · ${n}개만 저장함` : ""} · ${e.message}`, "error");
    }
    setSaving(false);
  };
  const saveRef = useRef(savePicks);
  saveRef.current = savePicks;
  const clearRef = useRef(null);
  clearRef.current = () => setPicks([]);

  const unsave = async (it) => {
    try {
      await api("DELETE", `/api/analysis-items/${it.id}/save`);
      await reload();
      setFocusNext(["talk-saved-h", "talk-saved-btn"]); // 누른 줄이 사라지므로 저장한 항목 머리로
      notify("내 연구에서 뺌", undefined, {
        undo: async () => {
          try {
            await api("POST", `/api/analysis-items/${it.id}/save`);
            await reload();
          } catch (e) {
            notify(`되돌리지 못함 · ${e.message}`, "error");
          }
        },
      });
    } catch (e) {
      notify(`빼지 못함 · ${e.message}`, "error");
    }
  };

  // 휴대폰: 담기 1개 이상이면 하단 탭 자리에 트레이 (D16·D20)
  const pickCount = pickIds.length;
  const trayNode = pickCount > 0 ? (
    <Tray n={pickCount} saving={saving} onClear={() => clearRef.current()} onSave={() => saveRef.current()} />
  ) : null;
  useBottomBar(isPhone ? trayNode : null, [isPhone, pickCount, saving]);

  // ---------------------------------------------------------------- 그리기
  const appBar = isPhone ? <AppBar t={t} backTo={backTo} clock={clock} /> : null;
  if (!t || !d) {
    return (
      <>
        {appBar}
        <main className="v4-main talk-page">
          {loadError ? (
            <Banner status="error" title={loadError === "발표를 찾을 수 없음" ? loadError : `불러오지 못함 · ${loadError}`}
              endContent={loadError === "발표를 찾을 수 없음" ? <Button size="sm" label="시간표 보기" href={`${base}/timetable`} />
                : <Button size="sm" label="다시 시도" onClick={load} />} />
          ) : <div className="v4-center" role="status" aria-label="불러오는 중"><Spinner size="lg" /></div>}
        </main>
      </>
    );
  }

  const savedItems = d.saved_items || [];
  const p = {
    t, d, isPhone, profile, live, blocked, counts, notes, withNotes, setWithNotes, running, step, runError, result, split,
    picks, onPick, pickCount, saving, savePicks, rerunOpen, setRerunOpen, openRerunSetup, openProfile, run, base,
    savedCount: savedItems.length, onFeedback, openEv, openRef,
    viewingEv: !isPhone && deskMode?.kind === "ev" ? deskMode.ev : null,
    viewingRef: !isPhone && deskMode?.kind === "ref" ? deskMode.item.id : null,
    goSlides: () => goTab("slides"),
    // 요약
    summary: d.summary, sumStep, sumError, makeSummary, openSlide, goLink: () => goTab("link"),
  };

  const head = <Head t={t} d={d} counts={counts} reason={reason} clock={clock} isPhone={isPhone} backTo={backTo}
    showAbs={showAbs} setShowAbs={setShowAbs} conflicts={conflictsOf ? conflictsOf(t.id) : []} attendOnly={attendOnly} />;

  const noteKey = (n) => slides[n - 1]?.id ?? null;
  const slideNote = (n) => (
    <SlideNote n={n} value={drafts[n] ?? d.notes?.[String(n)] ?? ""} st={noteStat[noteKey(n)]}
      onRetry={() => retryNote(noteKey(n))}
      onChange={(v) => { setDrafts((x) => ({ ...x, [n]: v })); saveNote(v, noteKey(n), n); }} />
  );
  const memo = (force) => (
    <MemoField force={force} value={memoDraft} st={noteStat.memo} onRetry={() => retryNote("memo")}
      onChange={(v) => { setMemoDraft(v); saveNote(v, null); }} />
  );
  const marksOf = (n) => {
    const m = [];
    if (evList.some((e) => e.page === n && e.item.evidence_status === "verified")) m.push("ok");
    if (evList.some((e) => e.page === n && e.item.evidence_status !== "verified")) m.push("weak");
    if (String(notesShown[String(n)] || "").trim()) m.push("note");
    if (slides[n - 1]?.failed) m.push("fail");
    return m;
  };
  const noMat = (
    <>
      <p className="talk-card talk-nomat">
        <Ico name="na" />{d.access === "denied" ? "자료 열람 권한 없음" : "자료 없음"} · 발표 전체 메모는 쓸 수 있음
      </p>
      {memo(true)}
    </>
  );

  // ------------------------------------------------ 휴대폰
  if (isPhone) {
    let panel;
    if (phoneTab === "link") panel = <LinkPanel p={p} />;
    else if (phoneTab === "summary") panel = <SummaryPanel p={p} />;
    else {
      panel = total === 0 ? noMat : (
        <div className="talk-slides">
          <SlideFace key={slides[cur - 1]?.id} s={slides[cur - 1]} n={cur} />
          <Pager cur={cur} total={total} go={go} />
          <Thumbs slides={slides} cur={cur} go={go} marksOf={marksOf} />
          {slideNote(cur)}
          {memo(false)}
          <SavedDisclosure items={savedItems} onSlide={openSlide} onUnsave={unsave} defaultOpen={tab === "saved"} />
        </div>
      );
    }
    return (
      <>
        {appBar}
        <main className="v4-main talk-page">
          {head}
          <div className="talk-tabs v4-sticky">
            <TabList value={phoneTab} onChange={(k) => goTab(k)} role="tablist" layout="fill" hasDivider>
              {PHONE_TABS.map(([k, label]) => <Tab key={k} value={k} label={label} panelId="talk-panel" />)}
            </TabList>
          </div>
          <section id="talk-panel" role="tabpanel" className="talk-panel"
            aria-label={PHONE_TABS.find(([k]) => k === phoneTab)?.[1]}>
            {panel}
          </section>
        </main>
        <EvidenceSheet mode={mode} slides={slides} onClose={closeSheet}
          onNav={(i) => setQuery({ ev: evList[i]?.id })} onRefGo={(n) => setQuery({ rs: n })}
          onOpenSlides={openSlidesAt} onFeedback={onFeedback} />
      </>
    );
  }

  // ------------------------------------------------ 데스크톱 (7:5)
  const deskTabs = [["link", "내 연구 연결"], ["summary", "요약"], ["saved", `저장한 항목 ${savedItems.length}`]];
  let panel;
  if (deskTab === "summary") panel = <SummaryPanel p={p} />;
  else if (deskTab === "saved") panel = <div className="talk-card"><SavedList items={savedItems} onSlide={openSlide} onUnsave={unsave} heading /></div>;
  else panel = <LinkPanel p={p} />;
  const vs = slides[vslide - 1];
  const left = total === 0 ? noMat : (
    <>
      <EvidenceBand mode={deskMode} onClose={() => { setBandOff(true); closeSheet(); }}
        onRefGo={(n) => setQuery({ rs: n })} onFeedback={onFeedback} />
      <div className={`talk-viewer ${deskMode ? `is-${deskMode.kind}` : ""}`}>
        <SlideFace key={vs?.id} s={vs} n={vslide} quote={deskMode?.kind === "ev" ? deskMode.ev.quote : null} />
      </div>
      {deskMode?.kind === "ev" && <SourceText s={vs} quote={deskMode.ev.quote} />}
      <Pager cur={vslide} total={total} go={go} />
      <Thumbs slides={slides} cur={vslide} go={go} marksOf={marksOf} />
      {slideNote(vslide)}
      {memo(false)}
    </>
  );
  return (
    <main className="v4-main talk-page">
      {head}
      <div className="talk-grid">
        <div className="talk-left v4-sticky">{left}</div>
        <div className="talk-right">
          <div className="talk-tabs-d v4-sticky">
            <TabList value={deskTab} onChange={(k) => goTab(k)} role="tablist" layout="fill" hasDivider>
              {deskTabs.map(([k, label]) => <Tab key={k} value={k} label={label} panelId="talk-panel" />)}
            </TabList>
          </div>
          <section id="talk-panel" role="tabpanel" className="talk-panel"
            aria-label={deskTabs.find(([k]) => k === deskTab)?.[1]}>
            {panel}
          </section>
          {pickCount > 0 && (
            <div className="talk-dtray v4-sticky">
              <Tray n={pickCount} saving={saving} onClear={() => setPicks([])} onSave={savePicks} desk />
            </div>
          )}
        </div>
      </div>
    </main>
  );
}

// ---------------------------------------------------------------- 머리

/** 휴대폰 앱바 (48, 고정): '‹ 홈' · (시연 시각) · RoomBadge · [★ 참석 ▾] */
function AppBar({ t, backTo, clock }) {
  return (
    <header className="talk-appbar">
      <a className="talk-back" href={backTo.href} aria-label={`뒤로: ${backTo.label}`}>
        <Ico name="chevL" /><span>{backTo.label}</span>
      </a>
      {clock?.demo && <DemoTag clock={clock} />}
      <span className="talk-appbar-r">
        {t?.room && <RoomBadge room={t} />}
        {t && <StarButton talk={t} variant="label" />}
      </span>
    </header>
  );
}

/** 시연 시계 표시 (휴대폰 발표 상세에는 앱 머리줄이 없으므로 화면이 그린다). 아주 좁은 폭에서는 머리 쪽으로 옮긴다 */
function DemoTag({ clock, where = "bar" }) {
  return (
    <span className={`v4-demo talk-demo talk-demo--${where}`} role="note" aria-label={`시연 시각 ${clock.hhmm} · 실제 시각이 아님`}>
      <Ico name="clock" /><span aria-hidden="true">{clock.hhmm}</span>
    </span>
  );
}

/** 가용성 줄 (D29) */
function Avail({ d, counts, reason }) {
  if (d.access === "no_material" || reason === "no_material") return <><Ico name="na" />자료 미공개 · 근거 자료 없음</>;
  if (d.access === "denied") return <><Ico name="na" />자료 열람 권한 없음 · 근거 자료 없음</>;
  const n = `자료 ${counts.total}쪽`;
  if (reason === "ai_not_allowed") return <>{n} · <Ico name="na" />AI 처리 비허용 · 근거 자료 없음</>;
  if (reason) return <>{n} · <Ico name="na" />{AI_REASON[reason]?.[0] || "근거 자료 없음"}</>;
  return (
    <>
      {n} · AI 분석 가능
      {counts.failed > 0 && <> · <Ico name="na" />{counts.failed}쪽 텍스트 추출 실패</>}
    </>
  );
}

/** 시각 상태: '끝남' / '진행 중' / '8분 뒤' */
function whenOf(t, clock) {
  if (!t.starts_at || !clock) return null;
  const st = timeState(t, clock);
  if (st === "past") return "끝남";
  if (st === "live") return "진행 중";
  return sameDay(t.starts_at, clock) ? fmtIn(minutesUntil(t.starts_at, clock)) : null;
}

function Head({ t, d, counts, reason, clock, isPhone, backTo, showAbs, setShowAbs, conflicts, attendOnly }) {
  const real = isReal(t);
  const other = t.starts_at && clock && !sameDay(t.starts_at, clock);
  const time = t.starts_at ? `${other ? `${fmtDay(tsDay(t.starts_at), "short")} ` : ""}${fmtRange(t.starts_at, t.ends_at)}` : null;
  const who = speakerLabel(t);
  const when = whenOf(t, clock);
  const absBtn = t.abstract ? (
    <button type="button" className="talk-absbtn" aria-expanded={showAbs} aria-controls="talk-abs" onClick={() => setShowAbs(!showAbs)}>
      초록<Ico name={showAbs ? "chevU" : "chevD"} />
    </button>
  ) : null;
  const abs = showAbs && t.abstract ? <p id="talk-abs" className="talk-abs">{t.abstract}</p> : null;
  const conflict = conflicts.length ? <ConflictLine t={t} conflicts={conflicts} attendOnly={attendOnly} /> : null;
  const join = (xs) => xs.filter(Boolean).flatMap((x, i) => (i ? [<span key={`s${i}`} className="talk-sep" aria-hidden="true">·</span>, x] : [x]));

  if (isPhone) {
    return (
      <div className="talk-head">
        <h1 className="talk-title">{t.title}</h1>
        {real && <p className="talk-realline"><RealBadge /></p>}
        <p className="talk-meta talk-head-meta">
          {join([time && <span key="t" className="v4-tnum">{time}</span>, when && <span key="w">{when}</span>, who && <span key="p">{who}</span>])}
          {clock?.demo && <DemoTag clock={clock} where="head" />}
        </p>
        <div className="talk-avail">
          <p className="talk-meta"><Avail d={d} counts={counts} reason={reason} /></p>
          {absBtn}
        </div>
        {abs}
        {conflict}
      </div>
    );
  }
  return (
    <div className="talk-dhead">
      <div className="talk-dtitle">
        <div className="talk-dtitle-t">
          <h1 className="talk-title-d">{t.title}</h1>
          {real && <p className="talk-realline"><RealBadge /></p>}
        </div>
        <StarButton talk={t} variant="label" />
      </div>
      <div className="talk-dmeta">
        <a className="talk-back talk-back--d" href={backTo.href} aria-label={`뒤로: ${backTo.label}`}>
          <Ico name="chevL" /><span>{backTo.label}</span>
        </a>
        <span className="talk-vbar" aria-hidden="true" />
        <p className="talk-meta talk-dmeta-t">
          {join([
            time && <span key="t" className="v4-tnum">{time}</span>,
            when && <span key="w">{when}</span>,
            t.room && <RoomBadge key="r" room={t} className="talk-room-inline" />,
            who && <span key="p">{who}</span>,
            !real && t.subtitle && <span key="s">{t.subtitle}</span>,
            <span key="a"><Avail d={d} counts={counts} reason={reason} /></span>,
          ])}
        </p>
        {absBtn}
      </div>
      {abs}
      {conflict}
    </div>
  );
}

/** '⚠ 105호 「CacheSlide…」와 겹침 [이 발표만 참석] 105호는 자료만 저장으로 바꿈' (D25) */
function ConflictLine({ t, conflicts, attendOnly }) {
  const o = conflicts[0];
  const rooms = conflicts.map((c) => `${c.room}호`).join("·");
  return (
    <div className="talk-conflict" role="group" aria-label="일정 겹침">
      <p className="talk-conflict-msg">
        <Ico name="warn" />
        <span className="talk-conflict-t">
          <span className="v4-nw">{o.room}호 「</span><span className="talk-conflict-name">{o.title}</span>
          <span className="v4-nw">」와 겹침{conflicts.length > 1 ? ` 외 ${conflicts.length - 1}개` : ""}</span>
        </span>
      </p>
      <div className="talk-conflict-act">
        <Button size="sm" variant="secondary" label={`이 발표만 참석: ${t.title}`} onClick={() => attendOnly(t.id)}>이 발표만 참석</Button>
        <span className="talk-meta">{rooms}는 자료만 저장으로 바꿈</span>
      </div>
    </div>
  );
}

/** 담기 트레이: [✕] 'n개 담음 / 자동 저장 안 함' [내 연구에 저장] (D20) */
function Tray({ n, saving, onClear, onSave, desk = false }) {
  return (
    <div className={`talk-tray ${desk ? "talk-tray--d" : ""}`} role="region" aria-label="담은 항목">
      <IconButton variant="ghost" label="담은 항목 모두 빼기" icon={<Ico name="x" size={20} />} onClick={onClear} />
      <p className="talk-tray-l" aria-live="polite">
        <b className="talk-row">{n}개 담음</b>
        <span className="talk-meta">{desk ? " · " : ""}자동 저장 안 함</span>
      </p>
      <Button variant="primary" label="내 연구에 저장" isLoading={saving} onClick={onSave} />
    </div>
  );
}
