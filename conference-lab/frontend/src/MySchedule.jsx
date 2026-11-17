// 내 일정 (#/c/<slug>/mine, 명세 §3.5 · D14 · D25 · D37)
// - 하루 시간순 목록: 공통 일정(회색 띠) · 저장한 발표 줄(참석 ★ / 자료만 저장 ⎘ 상태 메뉴) · 겹침 묶음(빨간 막대, 줄마다 [이것만 참석]).
// - 지금 시각 선 '● 지금 10:52'은 학회 현지 시각의 오늘에만 긋는다 (D37: '지금'은 현재 시각에만).
// - 끝난 발표에는 '연결 안 함 [내 연구 연결 ›]' 또는 '결과 있음 · 사실 3 · AI 제안 5 ›' (내 연구 데이터, 이 사용자 것만).
// - 층이 바뀌는 이동에는 '2층 연회장으로 이동 · 40분 여유'.
// - 데스크톱 오른쪽: 층 탭 + 예시 배치(이동 순서 번호) + 오늘 이동 순서 목록 (D14). 층을 모르는 곳은 목록에만 둔다.
// 시간표 데이터는 첫날만 불러온다(App). 다른 날은 저장한 개수만 알 수 있다.
import "./schedule.css";
import { useEffect, useState } from "react";
import { Button } from "@astryxdesign/core/Button";
import { SegmentedControl, SegmentedControlItem } from "@astryxdesign/core/SegmentedControl";
import { VisuallyHidden } from "@astryxdesign/core/VisuallyHidden";
import { addDays, fmtDay, fmtIn, fmtRange, hhmm, isEnded, isLive, minutesUntil, tsAbs, tsDay } from "./now.js";
import {
  Ico, Mark, NowChip, RealBadge, RoomBadge, StarButton, TalkMarks, availability, isReal, placeFloor, placeLabel, roomLabel,
  setQuery, talkAria,
} from "./ui/index.js";
import { floorsOf } from "./FloorPlan.jsx";
import { useMyResearch } from "./Research.jsx";

// '…으로/…로' (받침이 없거나 ㄹ이면 '로'). 숫자로 끝나면 읽는 소리로 (101 → 일 → 로)
const DIGIT_BATCHIM = { 0: true, 1: false, 2: false, 3: true, 4: false, 5: false, 6: true, 7: false, 8: false, 9: false };
function ro(word) {
  const ch = String(word || "").trim().slice(-1);
  if (/\d/.test(ch)) return DIGIT_BATCHIM[ch] ? "으로" : "로";
  const code = ch.charCodeAt(0) - 0xac00;
  if (code < 0 || code > 11171) return "(으)로";
  const jong = code % 28;
  return jong === 0 || jong === 8 ? "로" : "으로";
}

const placeOf = (t) => t.roomName || `${t.room}호`;

export default function MySchedule(ctx) {
  const { conf, talks, saved, commons, conflictGroups, clock, otherDays, base, slug, isPhone, query } = ctx;
  const research = useMyResearch(slug);
  const info = conf.conference;
  const loadedDay = conf.timetable.date || info.start_date;

  // 날짜: 학회 기간의 날마다. 기본은 오늘(학회 중이면), 아니면 불러온 날(첫날)
  const days = [];
  for (let d = info.start_date; d && d <= (info.end_date || info.start_date) && days.length < 14; d = addDays(d, 1)) days.push(d);
  const defaultDay = days.includes(clock.day) ? clock.day : loadedDay;
  const day = days.includes(query.day) ? query.day : defaultDay;
  const isLoadedDay = day === loadedDay;

  // 이날 저장한 발표 (참석·자료만 저장)
  const mine = [...saved].map(([id, st]) => (talks[id] ? { ...talks[id], status: st } : null))
    .filter((t) => t && tsDay(t.starts_at) === day)
    .sort((a, b) => tsAbs(a.starts_at) - tsAbs(b.starts_at) || String(a.room).localeCompare(String(b.room)));
  // 겹침 묶음은 아직 끝나지 않은 것만 (끝난 겹침은 고를 일이 없으므로 보통 줄로, 표시 줄에 '⚠ 겹침'만 남긴다)
  const groups = conflictGroups.filter((g) => tsDay(g[0].starts_at) === day && g.some((t) => !isEnded(t, clock)));
  const inGroup = new Set(groups.flat().map((t) => t.id));
  const nAttend = mine.filter((t) => t.status === "attend").length;
  const nMat = mine.length - nAttend;
  const dayCommons = commons.filter((c) => tsDay(c.starts_at) === day);
  const today = clock.day === day;

  // 시간순 항목: 공통 일정 · 발표 줄 · 겹침 묶음. 같은 시각이면 공통 일정이 먼저
  const entries = [
    ...dayCommons.map((c) => ({ kind: "common", at: tsAbs(c.starts_at), end: tsAbs(c.ends_at), c, floor: placeFloor(c.place), place: c.place })),
    ...mine.filter((t) => !inGroup.has(t.id)).map((t) => ({
      kind: "talk", at: tsAbs(t.starts_at), end: tsAbs(t.ends_at), t, floor: t.roomFloor, place: roomLabel(t), moves: t.status === "attend",
    })),
    ...groups.map((g) => ({
      kind: "group", at: tsAbs(g[0].starts_at), end: Math.max(...g.map((t) => tsAbs(t.ends_at))), g,
      floor: g[0].roomFloor, place: roomLabel(g[0]),
    })),
  ].sort((a, b) => a.at - b.at || (a.kind === "common" ? -1 : b.kind === "common" ? 1 : 0));

  const out = [];
  let nowPut = !today;
  let prev = null;
  for (const e of entries) {
    if (!nowPut && e.at > clock.abs) {
      out.push({ kind: "now" });
      nowPut = true;
    }
    const moves = e.kind !== "talk" || e.moves; // '자료만 저장'은 가지 않으므로 이동 안내에서 뺀다
    // 아직 시작하지 않은 곳으로 가는 이동만 알린다 (지난 이동은 할 일이 없음)
    if (moves && prev && e.floor && prev.floor && e.floor !== prev.floor && e.at - prev.end > 0 && e.at > clock.abs) {
      out.push({ kind: "move", text: `${e.place}${ro(e.place)} 이동 · ${e.at - prev.end}분 여유`, key: `mv${e.at}` });
    }
    out.push(e);
    if (moves) prev = { floor: e.floor, end: e.end };
  }
  if (!nowPut && entries.length) out.push({ kind: "now" });

  const hasAny = saved.size > 0;
  const title = `내 일정 · ${fmtDay(day)}`;

  const head = (
    <div className="sch-head">
      <h1 className={isPhone ? "v4-t-title" : "v4-t-title-d"}>{title}</h1>
      {isLoadedDay && mine.length > 0 && (
        <p className="v4-t-meta v4-ink2 sch-sum">
          <span>참석 {nAttend}</span><span aria-hidden="true"> · </span><span>자료만 저장 {nMat}</span>
          {groups.length > 0 && <><span aria-hidden="true"> · </span><Mark icon="warn" tone="conflict">겹침 {groups.length}</Mark></>}
        </p>
      )}
      {days.length > 1 && (
        <SegmentedControl label="날짜" value={day} onChange={(d) => setQuery({ day: d === defaultDay ? null : d })}>
          {days.map((d) => <SegmentedControlItem key={d} value={d} label={fmtDay(d, "short")} />)}
        </SegmentedControl>
      )}
    </div>
  );

  let body;
  if (!hasAny) {
    body = (
      <div className="sch-empty">
        <p>저장한 발표 없음 · 시간표에서 <Ico name="starO" /><VisuallyHidden>빈 별</VisuallyHidden>를 눌러 추가함</p>
        <Button size="sm" label="시간표 보기" href={`${base}/timetable`} />
      </div>
    );
  } else if (!isLoadedDay) {
    body = (
      <div className="sch-empty">
        <p>{otherDays > 0 ? `다른 날 저장한 발표 ${otherDays}개는 이 화면에 없음 · 첫날 시간표만 불러옴` : "이날 저장한 발표 없음"}</p>
        {otherDays > 0 && <Button size="sm" label="첫날 보기" onClick={() => setQuery({ day: loadedDay === defaultDay ? null : loadedDay })} />}
      </div>
    );
  } else if (mine.length === 0) {
    body = <p className="sch-empty">이날 저장한 발표 없음</p>;
  } else {
    body = (
      <div className="sch-list">
        {out.map((e, i) => {
          if (e.kind === "now") {
            return (
              <div key="now" className="sch-now" role="separator" aria-label={`지금 ${clock.hhmm}`}>
                <NowChip>지금 {clock.hhmm}</NowChip>
              </div>
            );
          }
          if (e.kind === "move") return <p key={e.key} className="sch-move v4-t-meta v4-ink2"><Ico name="pin" /><span>{e.text}</span></p>;
          if (e.kind === "common") return <CommonBand key={`c${e.c.id ?? i}`} c={e.c} clock={clock} />;
          if (e.kind === "group") return <ConflictGroup key={`g${e.g[0].id}`} g={e.g} ctx={ctx} onChosen={focusTalk} />;
          return <TalkRow key={e.t.id} t={e.t} ctx={ctx} research={research} />;
        })}
      </div>
    );
  }

  const showRoute = !isPhone && isLoadedDay && mine.some((t) => t.status === "attend");

  return (
    <main className="v4-main sch-page">
      <div className={`sch-grid ${showRoute ? "has-side" : ""}`}>
        <div className="sch-l">
          {head}
          {body}
        </div>
        {showRoute && (
          <aside className="sch-r" aria-labelledby="sch-route-h">
            <RoutePanel ctx={ctx} mine={mine} dayCommons={dayCommons} />
          </aside>
        )}
      </div>
    </main>
  );
}

/** 겹침을 푼 뒤 고른 발표 줄의 제목으로 포커스를 옮긴다 (누른 버튼이 묶음과 함께 사라지므로) */
function focusTalk(id) {
  window.requestAnimationFrame(() => {
    const a = document.querySelector(`[data-sch-talk="${id}"] .sch-ttl`);
    if (a) a.focus();
  });
}

/** 공통 일정 회색 띠 */
function CommonBand({ c, clock }) {
  const ended = isEnded(c, clock);
  return (
    <div className={`sch-band ${ended ? "is-past" : ""}`}>
      <span className="sch-band-t v4-tnum">{fmtRange(c.starts_at, c.ends_at)}</span>
      <span className="sch-band-n">{c.name}{c.place ? ` · ${c.place}` : ""}</span>
      {ended && <span className="sch-band-end v4-t-meta">끝남</span>}
      {!ended && isLive(c, clock) && <NowChip>진행 중</NowChip>}
    </div>
  );
}

/** 저장한 발표 한 줄: 시각 · 제목(링크) · 호실 · 상태 · 노트 · 표시 · [상태 메뉴]. 끝난 발표는 내 연구 연결 상태를 붙인다 */
function TalkRow({ t, ctx, research }) {
  const { clock, base } = ctx;
  const ended = isEnded(t, clock);
  const live = !ended && isLive(t, clock);
  const note = research.data?.notes?.find((n) => n.talk_id === t.id);
  const nNotes = note ? note.slide_notes + note.memo : 0;

  const meta = [<span key="room">{roomLabel(t)}</span>];
  if (ended) meta.push(<span key="st">끝남</span>);
  else if (live) meta.push(<NowChip key="st">진행 중</NowChip>);
  else if (clock.day === tsDay(t.starts_at)) meta.push(<span key="st">{fmtIn(minutesUntil(t.starts_at, clock))}</span>);
  if (nNotes) meta.push(<span key="nt" className="sch-note"><Ico name="note" />노트 {nNotes}</span>);
  const marks = <TalkMarks key="mk" talk={t} hide={{ saveOnly: true }} srPositive={false} />;

  return (
    <div className={`sch-row ${ended ? "is-past" : ""}`} data-sch-talk={t.id}>
      <span className="sch-tm v4-tnum" aria-hidden="true">{hhmm(t.starts_at)}</span>
      <div className="sch-main">
        <a className="sch-ttl" href={`${base}/talk/${t.id}`} aria-label={talkAria(t, ctx, { ended })}>{t.title}</a>
        <p className="sch-meta v4-t-meta v4-ink2">
          {meta.map((m, i) => <span key={i} className="sch-mi">{i > 0 && <span aria-hidden="true" className="sch-sep">·</span>}{m}</span>)}
          {marks}
        </p>
        <div className="sch-acts">
          {ended && <Connect t={t} ctx={ctx} research={research} />}
          <span className="sch-grow" />
          <StarButton talk={t} variant="label" />
        </div>
      </div>
    </div>
  );
}

/** 끝난 발표의 내 연구 연결 상태 (EndedTalkRow와 같은 말) */
function Connect({ t, ctx, research }) {
  const { base } = ctx;
  const href = `${base}/talk/${t.id}/link`;
  if (availability(t)) return null; // '⊘ 근거 자료 없음'은 표시 줄에 이미 있음
  if (!research.data) return null; // 불러오는 동안 '연결 안 함'으로 잘못 보이지 않게
  const job = research.data.jobs?.find((j) => j.talk_id === t.id);
  if (job) {
    return (
      <a className="sch-conn" href={href} aria-label={`분석 중: ${t.title}`}>
        분석 중<Ico name="chevR" />
      </a>
    );
  }
  const a = research.data.analyses?.find((x) => x.talk_id === t.id);
  if (a) {
    return (
      <a className="sch-conn" href={href} aria-label={`결과 있음, 사실 ${a.facts}, AI 제안 ${a.suggestions}: ${t.title}`}>
        결과 있음 · 사실 {a.facts} · AI 제안 {a.suggestions}<Ico name="chevR" />
      </a>
    );
  }
  return (
    <>
      <span className="v4-t-meta v4-ink2">연결 안 함</span>
      <Button size="sm" label={`내 연구 연결: ${t.title}`} href={href}>
        <span className="sch-btn-in">내 연구 연결<Ico name="chevR" /></span>
      </Button>
    </>
  );
}

/** 겹침 묶음 (D25): 머리 한 줄로 규칙을 알리고, 줄마다 호실 · 추천 · [이것만 참석] · 제목 · 실제 공개 배지 */
function ConflictGroup({ g, ctx, onChosen }) {
  const { base, attendOnly } = ctx;
  const start = g[0].starts_at;
  const end = g.reduce((e, t) => (tsAbs(t.ends_at) > tsAbs(e) ? t.ends_at : e), g[0].ends_at);
  const hid = `sch-cg-${g[0].id}`;
  const choose = async (t) => {
    if (await attendOnly(t.id)) onChosen(t.id);
  };
  return (
    <section className="sch-cg" aria-labelledby={hid}>
      <h2 id={hid} className="sch-cg-h">
        <Ico name="warn" />
        <span><span className="v4-tnum">{fmtRange(start, end)}</span> 겹침 · 하나만 참석 · 나머지는 자료만 저장</span>
      </h2>
      {g.map((t) => (
        <div key={t.id} className="sch-ch">
          <div className="sch-ch-top">
            <RoomBadge room={t} />
            <TalkMarks talk={t} hide={{ conflict: true, real: true, saveOnly: true }} srPositive={false} />
            <span className="sch-grow" />
            <Button size="sm" label={`이것만 참석: ${roomLabel(t)} ${t.title}`} onClick={() => choose(t)}>이것만 참석</Button>
          </div>
          <a className="sch-ch-ttl" href={`${base}/talk/${t.id}`} aria-label={talkAria(t, ctx)}>
            <span className="v4-trunc">{t.title}</span>
          </a>
          {isReal(t) && <p className="sch-ch-real"><RealBadge /></p>}
        </div>
      ))}
    </section>
  );
}

/**
 * 데스크톱 오른쪽 위치 패널 (D14): 층 탭 · 예시 배치(이동 순서 번호) · 오늘 이동 순서 목록.
 * 순서 = 참석 발표(같은 시각이면 '101호 또는 105호 (겹침)') + 첫 참석과 마지막 참석 사이의 공통 일정.
 */
function RoutePanel({ ctx, mine, dayCommons }) {
  const { rooms, commons } = ctx;
  const attend = mine.filter((t) => t.status === "attend");
  const first = Math.min(...attend.map((t) => tsAbs(t.starts_at)));
  const last = Math.max(...attend.map((t) => tsAbs(t.ends_at)));
  const steps = [];
  for (const t of attend) {
    const s = steps.find((x) => x.kind === "talk" && x.at === tsAbs(t.starts_at));
    if (s) s.talks.push(t);
    else steps.push({ kind: "talk", at: tsAbs(t.starts_at), start: t.starts_at, talks: [t] });
  }
  for (const c of dayCommons) {
    const at = tsAbs(c.starts_at);
    if (at > first && at < last) steps.push({ kind: "common", at, start: c.starts_at, c });
  }
  steps.sort((a, b) => a.at - b.at);
  steps.forEach((s, i) => { s.n = i + 1; });

  // 칸마다 이동 순서 번호 (층을 아는 곳만)
  const marks = {};
  for (const s of steps) {
    const codes = s.kind === "talk" ? s.talks.map((t) => t.room) : placeFloor(s.c.place) ? [s.c.place] : [];
    for (const code of codes) (marks[code] = marks[code] || []).push(s.n);
  }
  const floors = floorsOf(rooms, commons);
  const firstFloor = steps.map((s) => (s.kind === "talk" ? s.talks[0].roomFloor : placeFloor(s.c.place))).find(Boolean);
  const [floor, setFloor] = useState(firstFloor || floors[0] || null);
  useEffect(() => { if (floor && !floors.includes(floor)) setFloor(floors[0] || null); }, [floors.join("|")]); // eslint-disable-line react-hooks/exhaustive-deps

  const text = (s) => {
    if (s.kind === "talk") {
      return s.talks.length > 1 ? `${s.talks.map(placeOf).join(" 또는 ")} (겹침)` : placeOf(s.talks[0]);
    }
    return placeLabel(s.c.place) || s.c.name;
  };

  return (
    <div className="sch-loc">
      <h2 id="sch-route-h" className="v4-t-section">위치 · 오늘 이동 순서</h2>
      {floors.length > 1 && floor && (
        <SegmentedControl label="층" value={floor} onChange={setFloor}>
          {floors.map((f) => <SegmentedControlItem key={f} value={f} label={f} />)}
        </SegmentedControl>
      )}
      {floor && <RouteFloor rooms={rooms} commons={commons} floor={floor} marks={marks} />}
      <p className="v4-t-meta v4-ink2">예시 배치 · 실제 배치와 다를 수 있음</p>
      <ol className="sch-route">
        {steps.map((s) => (
          <li key={`${s.kind}${s.at}${s.c?.id ?? ""}`}>
            <span className="sch-rn" aria-hidden="true">{s.n}</span>
            <span className="sch-rt v4-tnum">{hhmm(s.start)}</span>
            <span className="sch-rx">{text(s)}</span>
          </li>
        ))}
      </ol>
      <p className="v4-t-meta v4-ink2">평면도에는 층을 아는 곳만 표시함</p>
    </div>
  );
}

/** 한 층의 예시 배치 (FloorMap과 같은 칸 모양) + 칸마다 이동 순서 번호. 번호는 글자로도 읽힌다 */
function RouteFloor({ rooms, commons, floor, marks }) {
  const cells = [
    ...rooms.filter((r) => r.floor === floor).map((r) => ({ key: `r${r.id}`, code: r.code, name: r.name || `${r.code}호`, sub: r.track || "" })),
    ...[...new Set(commons.map((c) => c.place).filter((p) => placeFloor(p) === floor))]
      .map((p) => ({ key: `p${p}`, code: p, name: p.replace(/^\S*층\s+/, ""), sub: commons.filter((c) => c.place === p).map((c) => c.name).join(" · ") })),
  ];
  return (
    <div className="v4-floor">
      <p className="v4-floor-h">{floor}</p>
      <ul className="v4-floor-grid sch-fp" aria-label={`${floor} 예시 배치`}>
        {cells.map((c) => {
          const ns = marks[c.code] || [];
          return (
            <li key={c.key} className={`v4-floor-cell ${ns.length ? "sch-fp-on" : ""}`}>
              {ns.length > 0 && (
                <span className="sch-fp-mks" aria-hidden="true">{ns.map((n) => <span key={n} className="sch-fp-mk">{n}</span>)}</span>
              )}
              <span className="v4-floor-name">{c.name}</span>
              {c.sub && <span className="v4-floor-sub">{c.sub}</span>}
              {ns.length > 0 && <VisuallyHidden>, 이동 순서 {ns.join(", ")}</VisuallyHidden>}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
