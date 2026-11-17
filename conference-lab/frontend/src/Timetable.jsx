// 시간표 (v4 명세 §3.3 · D8 D10 D11 D12 D13 D37).
// - 휴대폰: 시간대별 목록. 위에 고정 막대 2줄(날짜 + ⓘ 표시 설명 / 거르기 칩 띠), 시간대 머리도 고정.
//   지난 시간대는 한 줄로 접고, 화면을 열면 진행 중 시간대(10분 이하로 남았으면 다음 시간대)로 이동한다 (D10).
// - 데스크톱: 격자(열 = 호실, 줄 = 시작 시각) + '● 지금 HH:MM' 선. 추천 거르기를 켜면 오른쪽 추천 패널(340px). 목록 보기도 있음.
// - 거르기·날짜·호실·지난 시간 펼침·보기 방식은 주소 쿼리에 둔다 (?day=&filter=mine|rec&room=&past=open&view=list|grid).
// - 호실 색은 쓰지 않는다 (D13). 지난 발표·거르기에서 빠진 칸은 글자색만 ink-3 (흐리게 하지 않음, 색 테두리 없음).
// - 추천은 mine.recommendations를 그대로 읽고, '관심 없음'은 ctx.dismissRec(추천 빼기 API)으로 보낸다.
import "./timetable.css";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Button } from "@astryxdesign/core/Button";
import { IconButton } from "@astryxdesign/core/IconButton";
import { ToggleButton } from "@astryxdesign/core/ToggleButton";
import { SegmentedControl, SegmentedControlItem } from "@astryxdesign/core/SegmentedControl";
import { DropdownMenu, DropdownMenuRadioGroup, DropdownMenuRadioItem } from "@astryxdesign/core/DropdownMenu";
import { Popover } from "@astryxdesign/core/Popover";
import { VisuallyHidden } from "@astryxdesign/core/VisuallyHidden";
import { api, localTime, waitJob } from "./api.js";
import { addDays, buildSlots, daysBetween, fmtDay, fmtIn, fmtRange, hhmm, isEnded, tsAbs } from "./now.js";
import {
  Chip, Ico, Mark, NowChip, RealBadge, RoomBadge, SendLine, StarButton as Star, TalkMarks,
  availability, isReal, setQuery, speakerLabel, talkAria,
} from "./ui/index.js";

const LEGEND_KEY = "conflab:tt-legend-seen"; // 표시 설명은 처음 한 번만 자동으로 펼친다 (이 브라우저)
const MAX_DAYS = 7;

// ---------------------------------------------------------------- 데이터 도우미

/** 학회 날짜 목록 ["2026-10-15", "2026-10-16"] (너무 길면 앞 7일만) */
function conferenceDays(c, fallback) {
  const start = c?.start_date || fallback;
  if (!start) return [];
  const n = c?.end_date ? Math.min(MAX_DAYS, Math.max(1, daysBetween(start, c.end_date) + 1)) : 1;
  return Array.from({ length: n }, (_, i) => addDays(start, i));
}

/** 시간대(같은 시각에 시작하는 발표 묶음)와 공통 일정을 시작 시각 순으로 */
function buildTimeline(dayTalks, dayCommons) {
  const out = buildSlots(dayTalks).map((s) => ({ kind: "slot", key: `s${s.key}`, start: s.start, end: s.end, startAbs: s.startAbs, endAbs: s.endAbs, talks: s.items }));
  for (const c of dayCommons) {
    out.push({ kind: "common", key: `c${c.id ?? c.name}${c.starts_at}`, start: c.starts_at, end: c.ends_at, startAbs: tsAbs(c.starts_at), endAbs: tsAbs(c.ends_at), c });
  }
  return out.sort((a, b) => a.startAbs - b.startAbs || (a.kind === "common" ? -1 : 1));
}

const roomHead = (r) => [r.name || `${r.code}호`, r.floor].filter(Boolean).join(" · ");

function scrollBehavior() {
  try {
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
  } catch {
    return "auto";
  }
}

// ---------------------------------------------------------------- 추천 작업 (다시 추천받기 · 새로고침 뒤 이어 보기)

function useRecJob({ slug, mine, refreshMine, notify }) {
  const pendingJob = mine?.jobs?.recommend;
  const [step, setStep] = useState(null);
  const gone = useRef(false);
  const following = useRef(new Set()); // 같은 작업을 두 번 따라가지 않게 (개발 모드는 효과를 두 번 실행한다)
  useEffect(() => { // StrictMode(개발)는 마운트를 두 번 하므로 다시 들어올 때 되돌린다
    gone.current = false;
    return () => { gone.current = true; };
  }, []);

  const follow = useCallback(async (jobId) => {
    if (following.current.has(jobId)) return;
    following.current.add(jobId);
    setStep("대기 중");
    try {
      const r = await waitJob(jobId, { onStep: (s) => { if (!gone.current) setStep(s); }, cancelled: () => gone.current });
      if (r) {
        await refreshMine();
        const n = r.recommendations?.items?.length;
        notify(n ? `추천 ${n}개 새로 만듦` : "추천 새로 만듦");
      }
    } catch (e) {
      if (!gone.current) {
        notify(`추천하지 못함 · ${e.message}`, "error");
        await refreshMine(); // 실패한 작업을 다시 '진행 중'으로 읽지 않게
      }
    }
    following.current.delete(jobId);
    if (!gone.current) setStep(null);
  }, [refreshMine, notify]);

  // 새로고침 전에(또는 홈에서) 요청한 추천이 아직 처리 중이면 이어서 따라간다
  useEffect(() => {
    if (pendingJob?.id && !following.current.has(pendingJob.id)) follow(pendingJob.id);
  }, [pendingJob?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const ask = useCallback(async () => {
    setStep("대기 중");
    try {
      const r = await api("POST", `/api/conferences/${slug}/recommendations`);
      await follow(r.job.id);
    } catch (e) {
      notify(`추천하지 못함 · ${e.message}`, "error");
      setStep(null);
    }
  }, [slug, follow, notify]);

  return { step, ask };
}

// ---------------------------------------------------------------- 화면

export default function Timetable(ctx) {
  const {
    conf, clock, talks, talkList, rooms, commons, saved, mine, profile, recOf, isPhone, query, base, slug, otherDays,
    dismissRec, openProfile, refreshMine, notify,
  } = ctx;
  const c = conf.conference;
  const loadedDay = conf.timetable?.date || c.start_date;
  const days = useMemo(() => conferenceDays(c, loadedDay), [c, loadedDay]);
  const defaultDay = days.includes(clock.day) ? clock.day : days[0] || loadedDay;
  const day = days.includes(query.day) ? query.day : defaultDay;
  const filter = query.filter === "mine" || query.filter === "rec" ? query.filter : "all";
  const room = rooms.some((r) => r.code === query.room) ? query.room : null;
  const view = isPhone ? "list" : query.view === "list" ? "list" : "grid";
  const pastOpen = query.past === "open";
  const dayLoaded = day === loadedDay;

  const dayTalks = useMemo(() => (dayLoaded ? talkList : []), [dayLoaded, talkList]);
  const dayCommons = useMemo(() => (dayLoaded ? commons : []), [dayLoaded, commons]);
  const timeline = useMemo(() => buildTimeline(dayTalks, dayCommons), [dayTalks, dayCommons]);

  const rec = mine?.recommendations || null;
  const recItems = useMemo(() => (rec?.items || []).filter((it) => talks[it.talk_id]).sort((a, b) => a.rank - b.rank), [rec, talks]);
  const recElsewhere = (rec?.items || []).length - recItems.length; // 시간표는 첫날만 불러온다
  const recJob = useRecJob({ slug, mine, refreshMine, notify });

  const match = useCallback((t) => {
    if (room && t.room !== room) return false;
    if (filter === "mine") return saved.has(t.id);
    if (filter === "rec") return !!recOf(t.id);
    return true;
  }, [room, filter, saved, recOf]);

  const counts = {
    mine: dayTalks.filter((t) => saved.has(t.id)).length,
    rec: dayTalks.filter((t) => recOf(t.id)).length,
  };

  // 추천 거르기에서 '관심 없음'을 누르면 줄이 사라지므로 포커스를 추천 머리로 돌린다
  const recHeadRef = useRef(null);
  const dismiss = useCallback(async (id) => {
    const ok = await dismissRec(id);
    if (ok) recHeadRef.current?.focus();
  }, [dismissRec]);

  const pick = (patch) => setQuery({ ...patch, past: null });
  const shared = {
    ctx, day, days, defaultDay, filter, room, counts, rooms, pick, dayLoaded, clock, timeline, match, pastOpen, base,
    rec, recItems, recElsewhere, recJob, profile, mine, openProfile, dismiss, recHeadRef, otherDays, isPhone, talks,
  };

  // D10: 휴대폰은 진행 중 시간대(10분 이하로 남았으면 다음 시간대) 머리로 이동한다. 지난 시간을 펼쳐 들어왔으면 위에서 시작
  const listRef = useRef(null);
  useEffect(() => {
    if (!isPhone || pastOpen || !dayLoaded || clock.day !== day) return undefined;
    const go = () => {
      const box = listRef.current;
      if (!box) return;
      const target = box.querySelector(".tt-slot[data-focus='1']");
      if (!target) return;
      const head = target.querySelector(".tt-slot-h");
      const stick = head ? parseFloat(getComputedStyle(head).top) || 0 : 0;
      const y = target.getBoundingClientRect().top + window.scrollY - stick;
      window.scrollTo({ top: Math.max(0, y), behavior: "auto" });
    };
    // 앱 틀이 화면을 바꿀 때 맨 위로 올리는 효과(부모 효과)보다 뒤에 움직인다
    let t = 0;
    const raf = window.requestAnimationFrame(() => { t = window.setTimeout(go, 0); });
    return () => { window.cancelAnimationFrame(raf); window.clearTimeout(t); };
  }, [isPhone, day, filter, room, dayLoaded]); // eslint-disable-line react-hooks/exhaustive-deps

  const recFilterNoProfile = filter === "rec" && !profile;

  if (isPhone) {
    return (
      <main className="v4-main tt-page tt-page--phone">
        <VisuallyHidden><h1>시간표</h1></VisuallyHidden>
        <div className="tt-bar">
          <div className="tt-r1">
            <DaySeg {...shared} />
            <LegendButton {...shared} />
          </div>
          <FilterRow {...shared} scroll />
        </div>
        {filter === "rec" && dayLoaded && <RecTop {...shared} />}
        <div className="tt-list" ref={listRef}>
          <DayBody {...shared}>
            <TalkList {...shared} />
          </DayBody>
        </div>
      </main>
    );
  }

  const panelOpen = view === "grid" && filter === "rec" && !recFilterNoProfile && dayLoaded;
  return (
    <main className="v4-main tt-page tt-page--desk">
      <div className="tt-tools">
        <h1 className="v4-t-title-d tt-h1">시간표</h1>
        <DaySeg {...shared} />
        <FilterRow {...shared} />
        <span className="tt-fill" />
        <SegmentedControl label="보기 방식" size="md" value={view} onChange={(v) => setQuery({ view: v === "grid" ? null : v })}>
          <SegmentedControlItem value="grid" label="격자" />
          <SegmentedControlItem value="list" label="목록" />
        </SegmentedControl>
      </div>
      <LegendLine {...shared} />
      <DayBody {...shared}>
        {view === "list" ? (
          <div className="tt-dlist">
            {filter === "rec" && <RecTop {...shared} />}
            <TalkList {...shared} />
          </div>
        ) : recFilterNoProfile ? (
          <>
            <ProfileMissing openProfile={openProfile} />
            <Grid {...shared} filter="all" />
          </>
        ) : panelOpen ? (
          <div className="tt-split">
            <Grid {...shared} tall />
            <RecPanel {...shared} />
          </div>
        ) : (
          <>
            {filter === "mine" && counts.mine === 0 && <MineEmpty />}
            <Grid {...shared} />
          </>
        )}
      </DayBody>
    </main>
  );
}

// ---------------------------------------------------------------- 도구: 날짜 · 거르기 · 표시 설명

function DaySeg({ days, day, defaultDay }) {
  if (days.length < 2) return <span className="tt-day1 v4-t-row v4-tnum">{fmtDay(day, "short")}</span>;
  return (
    <SegmentedControl label="날짜" value={day} onChange={(d) => setQuery({ day: d === defaultDay ? null : d, past: null })}>
      {days.map((d) => <SegmentedControlItem key={d} value={d} label={fmtDay(d, "short")} />)}
    </SegmentedControl>
  );
}

function FilterRow({ filter, room, counts, rooms, pick, scroll }) {
  const strip = useRef(null);
  // 칩 띠는 줄바꿈 없이 가로로 밀린다. 넘친 쪽 가장자리를 흐리게 해 더 있다는 것을 알린다
  useEffect(() => {
    const el = strip.current;
    if (!scroll || !el) return undefined;
    const fade = () => {
      const max = el.scrollWidth - el.clientWidth;
      el.classList.toggle("is-fade-l", max > 1 && el.scrollLeft > 1);
      el.classList.toggle("is-fade-r", max > 1 && el.scrollLeft < max - 1);
    };
    fade();
    el.addEventListener("scroll", fade, { passive: true });
    const ro = new ResizeObserver(fade);
    ro.observe(el);
    return () => { el.removeEventListener("scroll", fade); ro.disconnect(); };
  }, [scroll, counts.mine, counts.rec, room]);

  const used = rooms.filter((r) => r.sessions?.length);
  const picked = used.find((r) => r.code === room);
  return (
    <div className={`tt-filters ${scroll ? "tt-filters--scroll" : ""}`}>
      <div className="tt-chips" role="group" aria-label="거르기" ref={strip}>
        <ToggleButton size="sm" className="tt-chip" label="전체" isPressed={filter === "all"} onPressedChange={() => pick({ filter: null })} />
        <ToggleButton size="sm" className="tt-chip" label={`내 일정 ${counts.mine}`} icon={<Ico name="star" />}
          isPressed={filter === "mine"} onPressedChange={() => pick({ filter: "mine" })} />
        <ToggleButton size="sm" className="tt-chip" label={`추천 ${counts.rec}`} isPressed={filter === "rec"} onPressedChange={() => pick({ filter: "rec" })} />
        {used.length > 1 && (
          <DropdownMenu alignment="start" menuWidth={240}
            button={{
              label: `호실 거르기: ${picked ? `${picked.code}호` : "전체 호실"}`,
              children: picked ? `${picked.code}호` : "호실",
              size: "sm",
              className: `tt-chip tt-roomchip ${picked ? "is-on" : ""}`,
            }}>
            <DropdownMenuRadioGroup label="호실 거르기" value={room || ""} onChange={(v) => setQuery({ room: v || null })}>
              <DropdownMenuRadioItem value="" label="전체 호실" />
              {used.map((r) => (
                <DropdownMenuRadioItem key={r.code} value={r.code} label={[`${r.code}호`, r.track].filter(Boolean).join(" · ")} />
              ))}
            </DropdownMenuRadioGroup>
          </DropdownMenu>
        )}
      </div>
    </div>
  );
}

/** 이날 목록에 실제로 나오는 표시만 고른다 (§3.7 표시 설명) */
function legendOf({ ctx, timeline }) {
  const talksOf = timeline.flatMap((it) => (it.kind === "slot" ? it.talks : []));
  const av = new Set(talksOf.map((t) => availability(t)?.code).filter(Boolean));
  return {
    conflict: talksOf.some((t) => ctx.conflictsOf(t.id).length > 0),
    noEvidence: [...av].some((code) => code !== "no_material" && code !== "not_ready"),
    aiOff: av.has("ai_not_allowed"),
    noMaterial: av.has("no_material"),
    notReady: av.has("not_ready"),
    real: talksOf.some(isReal),
    saveOnly: talksOf.some((t) => ctx.saved.get(t.id) === "material_only"),
    recAi: talksOf.some((t) => ctx.recOf(t.id)?.ai),
    recAbs: talksOf.some((t) => { const r = ctx.recOf(t.id); return r && !r.ai; }),
  };
}

function LegendButton(props) {
  const lg = legendOf(props);
  const [open, setOpen] = useState(false);
  const [auto, setAuto] = useState(false);
  // 처음 한 번은 자동으로 펼친다. 포커스는 옮기지 않는다 (화면 낭독기 사용자가 갇히지 않게)
  useEffect(() => {
    let seen = true;
    try { seen = window.localStorage.getItem(LEGEND_KEY) === "1"; } catch { /* 저장소 없음: 펼치지 않음 */ }
    if (seen) return undefined;
    // 본 것으로 적는 일은 실제로 펼칠 때 한다 (개발 모드가 효과를 두 번 돌려도 한 번은 펼치게)
    const t = window.setTimeout(() => {
      try { window.localStorage.setItem(LEGEND_KEY, "1"); } catch { /* 없음 */ }
      setAuto(true);
      setOpen(true);
    }, 300);
    return () => window.clearTimeout(t);
  }, []);
  const rows = [
    [<b key="k" className="tt-lg-k">표시 없음</b>, "자료 있음 · AI 분석 가능"],
    lg.conflict && [<Mark key="k" icon="warn" tone="conflict">겹침</Mark>, "같은 시각에 참석 2개 이상"],
    lg.noEvidence && [<Mark key="k" icon="na">근거 자료 없음</Mark>, lg.aiOff ? "AI 처리 비허용 · 열람·노트는 가능" : "분석에 쓸 자료 없음 · 열람·노트는 가능"],
    lg.noMaterial && [<Mark key="k" icon="na">자료 미공개</Mark>, "발표자료 없음"],
    lg.notReady && [<Mark key="k" icon="na">자료 처리 중</Mark>, "자료 처리가 아직 끝나지 않음"],
    lg.real && [<RealBadge key="k" />, "실제 공개 발표의 자료"],
    [<Mark key="k" icon="star" tone="accent">참석</Mark>, "내 일정에 넣음 · 누르면 상태 바꾸기"],
    [<Mark key="k" icon="starO">추가 안 함</Mark>, "누르면 내 일정에 추가함"],
    lg.saveOnly && [<Mark key="k" icon="saveonly">자료만 저장</Mark>, "참석 안 함 · 자료만 받음"],
    lg.recAi && [<Mark key="k" icon="ai" tone="ai">추천 n</Mark>, "AI가 이유를 쓴 추천"],
    lg.recAbs && [<Mark key="k">추천 n · 초록 기준</Mark>, "초록으로 고른 추천 · AI 이유 없음"],
  ].filter(Boolean);
  const content = (
    <div className="tt-lg">
      <div className="tt-lg-h">
        <h2 className="v4-t-row">표시 설명</h2>
        <IconButton label="표시 설명 닫기" variant="ghost" icon={<Ico name="x" size={20} />} onClick={() => setOpen(false)} />
      </div>
      <ul className="tt-lg-list">
        {rows.map(([k, text], i) => <li key={i}>{k}<span>{text}</span></li>)}
      </ul>
    </div>
  );
  return (
    <div className="tt-lgwrap">
      <Popover label="표시 설명" content={content} isOpen={open} padding={0} width={320} alignment="end"
        hasAutoFocus={!auto} isModal={!auto}
        onOpenChange={(v) => { setOpen(v); if (!v) setAuto(false); }}>
        <button type="button" className="tt-lgbtn">
          <Ico name="info" /><span className="tt-lgbtn-t">표시 설명</span>
        </button>
      </Popover>
    </div>
  );
}

/** 데스크톱 범례 한 줄 (도구줄 아래) */
function LegendLine(props) {
  const lg = legendOf(props);
  const parts = [
    <b key="none">표시 없음 = 자료 있음 · AI 분석 가능</b>,
    lg.noEvidence && <Mark key="ne" icon="na">근거 자료 없음</Mark>,
    lg.noMaterial && <Mark key="nm" icon="na">자료 미공개</Mark>,
    lg.notReady && <Mark key="nr" icon="na">자료 처리 중</Mark>,
    lg.conflict && <Mark key="cf" icon="warn" tone="conflict">겹침</Mark>,
    <Mark key="st" icon="star" tone="accent">참석</Mark>,
    lg.saveOnly && <Mark key="so" icon="saveonly">자료만 저장</Mark>,
    lg.recAi && <Mark key="ra" icon="ai" tone="ai">추천(AI 이유)</Mark>,
    lg.recAbs && <Mark key="rb">추천 n · 초록 기준</Mark>,
    lg.real && <RealBadge key="rl" />,
  ].filter(Boolean);
  return (
    <p className="tt-legend v4-t-meta">
      <VisuallyHidden>표시 설명: </VisuallyHidden>
      {parts.map((p, i) => (
        <span key={i} className="tt-legend-i">{i > 0 && <span className="tt-sep" aria-hidden="true">·</span>}{p}</span>
      ))}
    </p>
  );
}

// ---------------------------------------------------------------- 본문 공통

/** 이날 데이터가 없으면 빈 상태, 있으면 children */
function DayBody({ dayLoaded, timeline, otherDays, children }) {
  if (!dayLoaded) {
    return (
      <p className="tt-empty">
        {otherDays > 0 ? `이 화면은 첫날 시간표만 보여 줌 · 다른 날 저장한 발표 ${otherDays}` : "이날 발표 없음"}
      </p>
    );
  }
  if (!timeline.length) return <p className="tt-empty">아직 등록된 일정 없음</p>;
  return children;
}

function MineEmpty() {
  return (
    <p className="tt-empty">
      내 일정에 저장한 발표 없음 · <Ico name="starO" /><VisuallyHidden>빈 별</VisuallyHidden>를 눌러 추가함
    </p>
  );
}

function ProfileMissing({ openProfile }) {
  return (
    <div className="tt-notice">
      <Ico name="info" />
      <p>연구 프로필 없음 · 프로필을 입력하면 추천받을 수 있음</p>
      <Button size="sm" label="프로필 입력" onClick={openProfile} />
    </div>
  );
}

// ---------------------------------------------------------------- 목록 (휴대폰 · 데스크톱 목록 보기)

function TalkList(props) {
  const { timeline, clock, match, filter, room, pastOpen, ctx, profile } = props;
  const showCommons = !room && filter !== "rec";
  const past = timeline.filter((it) => it.endAbs <= clock.abs);
  const rest = timeline.filter((it) => it.endAbs > clock.abs);
  const slots = timeline.filter((it) => it.kind === "slot");
  const matchedPast = past.flatMap((it) => (it.kind === "slot" ? it.talks.filter(match) : []));
  // 하루가 진행 중일 때만 접는다 (끝난 날·앞으로의 날은 그대로). 거르기 결과로 접을 것이 없으면 접은 줄도 없음
  const foldable = rest.length > 0 && (matchedPast.length > 0 || (showCommons && past.some((it) => it.kind === "common")));
  // 시간대 머리 표시: '● 진행 중' · '다음 · n분 뒤' (같은 날만, D37)
  const today = timeline.length > 0 && timeline[0].start.slice(0, 10) === clock.day;
  const live = today ? slots.find((s) => s.startAbs <= clock.abs && clock.abs < s.endAbs) : null;
  const next = today ? slots.find((s) => s.startAbs > clock.abs) : null;
  // 화면을 열 때 갈 시간대 (D10): 진행 중이 10분 넘게 남았으면 진행 중, 아니면 다음
  const focusKey = live && (live.endAbs - clock.abs > 10 || !next) ? live.key : next?.key || live?.key;

  const render = (it) => {
    if (it.kind === "common") return showCommons ? <CommonRow key={it.key} it={it} clock={clock} /> : null;
    const rows = it.talks.filter(match);
    if (!rows.length) return null;
    return (
      <SlotSection key={it.key} it={it} rows={rows} live={live?.key === it.key} next={next?.key === it.key ? next : null}
        focus={focusKey === it.key} {...props} />
    );
  };

  const matchedAll = slots.flatMap((it) => it.talks.filter(match));
  let lbl;
  if (filter === "rec") lbl = `추천 ${matchedPast.length}`;
  else if (filter === "mine") lbl = `내 일정 ${matchedPast.length}`;
  else lbl = `발표 ${matchedPast.length} · 내 일정 ${matchedPast.filter((t) => ctx.saved.has(t.id)).length}`;
  const pastEnd = past.reduce((e, it) => (it.endAbs > e.endAbs ? it : e), past[0]);

  let empty = null;
  if (!matchedAll.length) {
    if (filter === "mine") empty = <MineEmpty />;
    else if (filter === "rec") empty = profile ? null : <p className="tt-empty">추천 없음</p>;
    else empty = <p className="tt-empty">조건에 맞는 발표 없음</p>;
  }
  const body = foldable ? rest.map(render) : timeline.map(render); // 접지 않을 때는 모두 그린다 (하루가 끝났거나 지난 항목 중 거르기에 맞는 것이 없을 때)
  return (
    <>
      {foldable && (
        <button type="button" className="tt-fold" aria-expanded={pastOpen} onClick={() => setQuery({ past: pastOpen ? null : "open" })}>
          <span>
            지난 시간 <span className="v4-tnum v4-nw">{fmtRange(past[0].start, pastEnd.end)}</span> · {lbl} · {pastOpen ? "접기" : "펼치기"}
          </span>
          <Ico name={pastOpen ? "chevU" : "chevR"} />
        </button>
      )}
      {foldable && pastOpen && past.map(render)}
      {body}
      {empty}
    </>
  );
}

function SlotSection({ it, rows, live, next, focus, clock, filter, ctx, dismiss }) {
  const id = `tt-sl-${it.key.replace(/[^0-9a-z]/gi, "")}`;
  return (
    <section className="tt-slot" aria-labelledby={id} data-focus={focus ? "1" : undefined}>
      <h2 className="tt-slot-h" id={id}>
        <span className="v4-tnum">{fmtRange(it.start, it.end)}</span>
        {live && <NowChip>진행 중</NowChip>}
        {next && <Chip>다음 · {fmtIn(next.startAbs - clock.abs)}</Chip>}
      </h2>
      <div className="tt-group">
        {rows.map((t) => <TalkRow key={t.id} t={t} clock={clock} ctx={ctx} withWhy={filter === "rec"} dismiss={dismiss} />)}
      </div>
    </section>
  );
}

/** 이 발표 줄에 보일 표시가 있는가 (TalkMarks와 같은 조건) */
const hasMarks = (t, ctx) => ctx.conflictsOf(t.id).length > 0 || !!availability(t) || isReal(t)
  || ctx.saved.get(t.id) === "material_only" || !!ctx.recOf(t.id);

/** 줄 이름 (§6 예) 뒤에 발표자를 붙인다. 메타 줄은 화면 낭독기에서 숨기므로 이름이 모두 맡는다 */
const rowName = (t, ctx, ended) => [talkAria(t, ctx, { ended }), speakerLabel(t)].filter(Boolean).join(", ");

function TalkRow({ t, clock, ctx, withWhy, dismiss }) {
  const ended = isEnded(t, clock);
  const sp = speakerLabel(t);
  const marks = hasMarks(t, ctx);
  const r = withWhy ? ctx.recOf(t.id) : null;
  return (
    <div className={`tt-row ${ended ? "is-past" : ""}`}>
      <div className="tt-rc" aria-hidden="true">
        <span className="v4-t-room">{t.room}</span>
        {t.roomFloor && <span className="v4-t-meta">{t.roomFloor}</span>}
      </div>
      <div className="tt-rm">
        <a className="tt-ttl" href={`${ctx.base}/talk/${t.id}`} aria-label={rowName(t, ctx, ended)}>{t.title}</a>
        {(sp || marks) && (
          <p className="tt-meta v4-t-meta" aria-hidden="true">
            {sp && <span>{sp}</span>}
            {sp && marks && <span className="tt-dot">·</span>}
            {marks && <TalkMarks talk={t} srPositive={false} />}
          </p>
        )}
        {r && <WhyLine r={r} t={t} dismiss={dismiss} />}
      </div>
      <Star talk={t} className="tt-star" />
    </div>
  );
}

/** 추천 이유 한 줄 + '관심 없음' (D9: 이유 줄 오른쪽 끝, 44px 영역) */
function WhyLine({ r, t, dismiss, compact }) {
  return (
    <div className={`tt-why ${compact ? "tt-why--compact" : ""}`}>
      <p>
        {r.ai
          ? <span className="tt-why-ai"><Ico name="ai" />AI 이유</span>
          : <span className="tt-why-abs">추천 이유 · 초록 기준:</span>}{" "}
        {r.reason}
      </p>
      {!compact && <NotInterested t={t} dismiss={dismiss} />}
    </div>
  );
}

function NotInterested({ t, dismiss }) {
  return (
    <Button variant="ghost" size="sm" className="tt-notint" label={`관심 없음: ${t.title}`} onClick={() => dismiss(t.id)}>
      관심 없음
    </Button>
  );
}

function CommonRow({ it, clock }) {
  const ended = it.endAbs <= clock.abs;
  return (
    <div className={`tt-band ${ended ? "is-past" : ""}`}>
      <span className="v4-tnum tt-band-t">{fmtRange(it.start, it.end)}</span>
      <span className="tt-band-n">{it.c.name}</span>
      {it.c.place && <RoomBadge room={it.c.place} className="tt-band-place" />}
      {ended && <span className="v4-t-meta tt-band-end">끝남</span>}
    </div>
  );
}

// ---------------------------------------------------------------- 추천 (휴대폰 위 · 데스크톱 목록 위 · 데스크톱 패널)

function RecHead({ rec, recItems, recHeadRef, id }) {
  return (
    <div className="tt-rechead">
      <h2 className="v4-t-section" id={id} ref={recHeadRef} tabIndex={-1}>추천 {recItems.length}</h2>
      {rec?.created_at && <span className="v4-t-meta v4-ink2">{localTime(rec.created_at)} 프로필 기준</span>}
    </div>
  );
}

/** 추천 상태 줄 + [다시 추천받기] + SendLine */
function RecTools({ rec, recItems, recElsewhere, recJob, profile, mine, openProfile, idPrefix }) {
  if (!profile) return <ProfileMissing openProfile={openProfile} />;
  const live = !!mine?.live_ai;
  const busy = !!recJob.step;
  const sendId = `${idPrefix}-send`;
  return (
    <div className="tt-rectools">
      {rec?.stale && <p className="tt-recnote"><Ico name="info" />추천을 만든 뒤 프로필이 바뀜</p>}
      {!rec && !busy && <p className="tt-recnote tt-recnote--muted">아직 추천 없음{live ? "" : " · 실시간 추천 꺼짐"}</p>}
      {rec && recItems.length === 0 && recElsewhere === 0 && <p className="tt-recnote tt-recnote--muted">추천한 발표를 모두 관심 없음으로 뺌</p>}
      {recElsewhere > 0 && <p className="tt-recnote tt-recnote--muted">다른 날 발표 {recElsewhere}개도 추천됨 · 이 화면은 첫날 시간표만 보여 줌</p>}
      {busy && <p className="tt-recnote" role="status" aria-live="polite">추천 만드는 중 · {recJob.step}</p>}
      {live || busy ? (
        <>
          <Button label={busy ? "추천 만드는 중" : rec ? "다시 추천받기" : "추천받기"} isLoading={busy} onClick={recJob.ask} aria-describedby={sendId} />
          <SendLine kind="rec" id={sendId} />
        </>
      ) : rec ? (
        <p className="tt-recnote tt-recnote--muted"><Ico name="na" />실시간 추천 꺼짐 · 저장된 추천을 보여 줌</p>
      ) : null}
    </div>
  );
}

function RecTop(props) {
  if (!props.profile) return <ProfileMissing openProfile={props.openProfile} />;
  return (
    <section className="tt-rectop" aria-labelledby="tt-rec-h">
      <RecHead {...props} id="tt-rec-h" />
      <RecTools {...props} idPrefix="tt-rt" />
    </section>
  );
}

function RecPanel(props) {
  const { recItems, talks, clock, dismiss } = props;
  const reveal = (id) => {
    document.getElementById(`tt-c-${id}`)?.scrollIntoView({ block: "nearest", behavior: scrollBehavior() });
  };
  const goCell = (id) => document.getElementById(`tt-c-${id}`)?.focus();
  return (
    <aside className="tt-recpanel" aria-labelledby="tt-rp-h">
      <RecHead {...props} id="tt-rp-h" />
      {recItems.length > 0 && (
        <ol className="tt-rplist">
          {recItems.map((it) => {
            const t = talks[it.talk_id];
            const r = { ...it, ai: it.reason_source === "ai" };
            const ended = isEnded(t, clock);
            const av = availability(t);
            return (
              <li key={t.id} className="tt-rprow">
                <span className="tt-rprank v4-t-room" aria-hidden="true">{it.rank}</span>
                <div className="tt-rpb">
                  <button type="button" className="tt-rpttl" onFocus={() => reveal(t.id)} onClick={() => goCell(t.id)}
                    aria-label={`추천 ${it.rank}위 ${t.title}, 격자에서 보기`}>
                    {t.title}
                  </button>
                  <div className="tt-rpm">
                    <p className="v4-t-meta v4-ink2">
                      <span className="v4-tnum">{hhmm(t.starts_at)}</span>{ended ? " 끝남" : ""} · {t.room}호
                      {isReal(t) && <> · <RealBadge /></>}
                      {av && <> · <Mark icon="na">{av.short}</Mark></>}
                    </p>
                    <NotInterested t={t} dismiss={dismiss} />
                  </div>
                  <WhyLine r={r} t={t} dismiss={dismiss} compact />
                </div>
              </li>
            );
          })}
        </ol>
      )}
      <RecTools {...props} idPrefix="tt-rp" />
    </aside>
  );
}

// ---------------------------------------------------------------- 격자 (데스크톱)

function Grid({ ctx, timeline, rooms, clock, filter, room, tall, day }) {
  const cols = rooms.filter((r) => r.sessions?.length);
  // 거르기에서 빠진 칸은 글자만 ink-3 (빼지 않음). filter="all"로 부르면 호실 거르기만 본다
  const out = (t) => (room && t.room !== room) || (filter === "mine" && !ctx.saved.has(t.id)) || (filter === "rec" && !ctx.recOf(t.id));
  const today = clock.day === day;
  const rows = [];
  let nowPut = !today;
  const nowRow = (
    <div key="now" className="tt-gnow" role="row">
      <div role="cell" className="tt-gnow-in"><NowChip>지금 {clock.hhmm}</NowChip></div>
    </div>
  );
  for (const it of timeline) {
    if (!nowPut && it.startAbs > clock.abs) { rows.push(nowRow); nowPut = true; }
    if (it.kind === "common") {
      const ended = it.endAbs <= clock.abs;
      rows.push(
        <div key={it.key} className={`tt-gr tt-gcommon ${ended ? "is-past" : ""}`} role="row">
          <div className="tt-gtime v4-tnum" role="rowheader">{hhmm(it.start)}</div>
          <div className="tt-gspan" role="cell" aria-colspan={cols.length}>
            <span>{it.c.name} · <span className="v4-tnum">{fmtRange(it.start, it.end)}</span>{ended ? " · 끝남" : ""}</span>
            {it.c.place && <RoomBadge room={it.c.place} className="tt-gplace" />}
          </div>
        </div>,
      );
    } else {
      rows.push(
        <div key={it.key} className="tt-gr" role="row">
          <div className="tt-gtime v4-tnum" role="rowheader">{hhmm(it.start)}</div>
          {cols.map((r) => {
            const here = it.talks.filter((t) => t.roomId === r.id);
            return (
              <div key={r.id} className="tt-gc" role="cell">
                {here.map((t) => <Cell key={t.id} t={t} ctx={ctx} clock={clock} dim={out(t)} />)}
              </div>
            );
          })}
        </div>,
      );
    }
  }
  if (!nowPut && timeline.length) rows.push(nowRow);
  return (
    <div className={`tt-grid ${tall ? "is-tall" : ""}`} role="table" aria-label={`${fmtDay(day)} 시간표`} style={{ "--tt-cols": cols.length }}>
      <div className="tt-gr tt-ghead" role="row">
        <div className="tt-gtime" role="columnheader"><VisuallyHidden>시각</VisuallyHidden></div>
        {cols.map((r) => {
          const all = r.sessions.flatMap((s) => s.talks);
          const real = all.length > 0 && all.every(isReal);
          return (
            <div key={r.id} className="tt-gch" role="columnheader">
              <b className="v4-t-row">{roomHead(r)}</b>
              {real ? <RealBadge /> : r.track ? <span className="v4-t-meta v4-ink2">{r.track}</span> : null}
            </div>
          );
        })}
      </div>
      {rows}
    </div>
  );
}

function Cell({ t, ctx, clock, dim }) {
  const ended = isEnded(t, clock);
  const st = ctx.saved.get(t.id);
  const sp = speakerLabel(t);
  return (
    <a className={`tt-cell ${ended ? "is-past" : ""} ${dim ? "is-dim" : ""}`} href={`${ctx.base}/talk/${t.id}`} id={`tt-c-${t.id}`}
      aria-label={rowName(t, ctx, ended)}>
      <span className="tt-cttl">{t.title}</span>
      {sp && <span className="tt-csp">{sp}</span>}
      <span className="tt-cmk">
        {st === "attend" && <span className="tt-cstar"><Ico name="star" /></span>}
        <TalkMarks talk={t} srPositive={false} />
      </span>
    </a>
  );
}
