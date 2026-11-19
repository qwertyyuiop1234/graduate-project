// 홈 (#/c/<slug>/) — 명세 §3.2 · D6 · D7 · D25 · D36 · D37 · D39. "다음에 어디로 가나"에 답한다.
//
// 휴대폰 (D6 순서): [프로필 없음 안내] → 다음 내 발표 카드 → 끝난 내 발표 · 내 연구 연결 → 호실 현황 (첫 화면)
//                   → 내 연구와 가까운 발표 (Recs) → 오늘 남은 공통 일정
// 데스크톱 (4:8): 왼쪽 '나' = 다음 내 발표 · 끝난 내 발표 · 오늘 내 일정(지금 선) / 오른쪽 '학회' = 호실 현황 표 · 추천 5개
// 학회 단계: 학회 전이면 D-n 카드와 '내 일정 미리 보기', 끝난 뒤면 정리 카드와 끝난 내 발표(연결하러 가는 길).
//
// 데이터는 모두 서버 값: ctx(App)의 시간표·내 일정·추천, 끝난 발표의 노트 수·연결 상태는 발표마다 GET /api/talks/<id>.
// 시각은 학회 현지 벽시계(ctx.clock). 시연 시계가 켜져 있으면 머리줄에 '시연 시각'이 따로 보인다.
import { useEffect, useMemo, useState } from "react";
import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { SegmentedControl, SegmentedControlItem } from "@astryxdesign/core/SegmentedControl";
import { Skeleton } from "@astryxdesign/core/Skeleton";
import { VisuallyHidden } from "@astryxdesign/core/VisuallyHidden";
import { api, waitJob } from "./api.js";
import {
  buildSlots, currentSlot, fmtDay, fmtIn, fmtRange, focusSlot, hhmm, isEnded, isLive, minutesUntil, nextSlot, sameDay, tsAbs,
} from "./now.js";
import {
  Chip, FictionTag, Ico, Mark, NowChip, RealBadge, RecMark, RoomBadge, RoomTrack, TalkMarks, availability, isReal, roomLabel, talkAria,
} from "./ui/index.js";
import Recs from "./Recs.jsx";
import "./home.css";

const ST_LABEL = { attend: "참석", material_only: "자료만 저장" };

/** ' · ' 로 이은 표시 조각 (빈 값은 뺀다) */
function Dots({ items, className = "" }) {
  const list = items.filter(Boolean);
  return (
    <span className={className}>
      {list.map((x, i) => <span key={i} className="home-dot-i">{i > 0 && <span className="home-sep" aria-hidden="true">·</span>}{x}</span>)}
    </span>
  );
}

/** 발표자: 가상 발표는 잘리지 않는 '(가상)' 접미사, 실제 공개 발표는 이름 그대로 */
function Speaker({ t }) {
  const name = String(t.speaker_name || "").replace(/\s*\(가상\)$/, "");
  if (!name) return null;
  return isReal(t) ? <span>{name}</span> : <span>{name}<FictionTag /></span>;
}

/** 장소 이름이 가상이면 '(가상)'을 붙인다 */
function venueLabel(conf, fictional) {
  const v = conf.conference.venue || "";
  if (!v) return "";
  return fictional && !/\(가상/.test(v) ? `${v} (가상)` : v;
}

// ---------------------------------------------------------------- 끝난 내 발표: 노트 수 · 연결 상태 (발표마다 서버에서)

/**
 * 끝난 내 발표마다 GET /api/talks/<id> 로 노트 수와 내 연구 연결 상태를 읽는다.
 * 분석 작업이 진행 중이면 단계를 따라가고, 끝나면 다시 읽어 '결과 있음'으로 바꾸고 알린다 (다른 화면에서 시작한 작업도).
 */
function useLinkStates(talks, ctx) {
  const { base, notify } = ctx;
  const [map, setMap] = useState({});
  const key = talks.map((t) => t.id).join(",");
  useEffect(() => {
    let gone = false;
    const put = (id, v) => { if (!gone) setMap((m) => ({ ...m, [id]: { ...(m[id] || {}), ...v } })); };
    const load = async (t) => {
      try {
        const d = await api("GET", `/api/talks/${t.id}`);
        if (gone) return;
        const items = d.analysis?.items || [];
        const job = d.jobs?.analysis || null;
        put(t.id, {
          loading: false, error: false,
          notes: Object.values(d.notes || {}).filter((v) => String(v || "").trim()).length + (String(d.memo || "").trim() ? 1 : 0),
          result: d.analysis ? { facts: items.filter((i) => i.kind === "fact").length, ai: items.filter((i) => i.kind !== "fact").length } : null,
          job, step: job ? job.step : null, live: !!d.live_ai, prepared: d.has_prepared_analysis,
        });
        if (job) follow(t, job);
      } catch {
        put(t.id, { loading: false, error: true });
      }
    };
    const follow = async (t, job) => {
      try {
        const r = await waitJob(job.id, { onStep: (s) => put(t.id, { step: s }), cancelled: () => gone });
        if (!r || gone) return;
        await load(t);
        notify(`내 연구 연결 결과 준비됨 · ${t.title}`, undefined, { action: { label: "보기", href: `${base}/talk/${t.id}/link` } });
      } catch (e) {
        if (gone) return;
        await load(t);
        notify(`분석 실패 · ${e.message}`, "error");
      }
    };
    // 처음 보는 발표만 '불러오는 중'으로 (발표가 하나 끝나 목록이 늘어도 이미 있는 줄은 깜빡이지 않게)
    setMap((m) => {
      const n = { ...m };
      for (const t of talks) if (!n[t.id]) n[t.id] = { loading: true };
      return n;
    });
    for (const t of talks) void load(t);
    return () => { gone = true; };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  return map;
}

/** 끝난 줄의 연결 상태 글자와 갈 탭 */
function linkState(t, s) {
  const av = availability(t);
  if (av) return { text: `${av.short} · 슬라이드·노트 보기`, icon: "na", tab: "slides" };
  if (!s || s.loading) return { loading: true, tab: "link" };
  if (s.error) return { text: "", tab: "link" };
  if (s.job) return { text: s.step ? `${s.step} 중` : "분석 대기 중", tab: "link", busy: true };
  if (s.result) return { text: `결과 있음 · 사실 ${s.result.facts} · AI 제안 ${s.result.ai}`, tab: "link" };
  if (!s.live) {
    const action = isReal(t) ? (s.prepared ? "미리 만든 결과 보기" : "미리 만든 결과 없음") : "예시 결과 보기";
    return { text: `실시간 분석 꺼짐 · ${action}`, tab: "link" };
  }
  return { text: "연결 안 함", tab: "link" };
}

function EndedBlock({ ctx, list, idp }) {
  const states = useLinkStates(list, ctx);
  if (!list.length) return null;
  const hid = `${idp}-ended-h`;
  return (
    <section className="home-sec" aria-labelledby={hid}>
      <h2 id={hid} className="home-sec-h">끝난 내 발표 {list.length} · 내 연구 연결</h2>
      <ul className="home-group">
        {list.map((t) => {
          const s = states[t.id];
          const ls = linkState(t, s);
          const st = ctx.saved.get(t.id);
          const notes = s?.notes || 0;
          const aria = [t.title, `${hhmm(t.starts_at)} 끝남`, isReal(t) && "실제 공개 발표자료", notes && `노트 ${notes}`,
            st === "material_only" && "자료만 저장", ls.loading ? "연결 상태 불러오는 중" : ls.text].filter(Boolean).join(", ");
          return (
            <li key={t.id}>
              <a className="home-erow" href={`${ctx.base}/talk/${t.id}/${ls.tab}`} aria-label={aria}>
                <span className="home-erow-t" aria-hidden="true">
                  <span className="v4-t-row v4-trunc">{t.title}</span>
                  <Dots className="home-erow-m v4-t-meta" items={[
                    <span className="v4-tnum">{hhmm(t.starts_at)} 끝남</span>,
                    isReal(t) && <RealBadge />,
                    notes > 0 && <Mark icon="note">노트 {notes}</Mark>,
                    st === "material_only" && <Mark icon="saveonly">자료만 저장</Mark>,
                    ls.loading ? <Skeleton width={72} height={13} radius={1} />
                      : ls.text && <span className={`home-erow-st ${ls.busy ? "home-busy" : ""}`}>{ls.icon && <Ico name={ls.icon} />}{ls.text}</span>,
                  ]} />
                </span>
                <Ico name="chevR" className="v4-ink3" />
              </a>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

// ---------------------------------------------------------------- 다음 내 발표 카드

/** 겹침 선택 줄 (D25·D36, 66px): 호실 · ◆ 추천 n · [이것만 참석] / [실제 공개 발표자료] 제목 1줄 말줄임 (D39: 배지가 앞, 한 줄) */
function ChoiceRow({ t, ctx }) {
  return (
    <div className="home-choice">
      <div className="home-choice-top">
        <RoomBadge room={t} />
        {ctx.recOf(t.id) && <><span className="home-sep" aria-hidden="true">·</span><RecMark r={ctx.recOf(t.id)} /></>}
        <Button size="sm" label="이것만 참석" aria-label={`이것만 참석: ${t.title}`} className="home-choice-btn"
          onClick={() => { void ctx.attendOnly(t.id); }} />
      </div>
      <a className="home-choice-ttl" href={`${ctx.base}/talk/${t.id}`} aria-label={talkAria(t, ctx)}>
        {isReal(t) && <RealBadge />}
        <span className="v4-trunc">{t.title}</span>
      </a>
    </div>
  );
}

/** 카드 아래 [위치] [발표 열기 ›] */
function CardActions({ t, ctx }) {
  return (
    <div className="home-nc-acts">
      <Button label="위치" icon={<Ico name="pin" />} aria-label={`${roomLabel(t)} 위치 보기`} onClick={() => ctx.openLocation(t.room)} />
      <Button label="발표 열기" endContent={<Ico name="chevR" />} href={`${ctx.base}/talk/${t.id}`}
        aria-label={`발표 열기: ${t.title}${isReal(t) ? ", 실제 공개 발표자료" : ""}`} />
    </div>
  );
}

function NextCard({ ctx, idp }) {
  const { phase, myDay, clock, conf, base, talkList, saved, commons } = ctx;
  const hid = `${idp}-nc-h`;
  const start = conf.conference.start_date;

  // 학회 전: D-n · 개회 시각 · 첫 내 발표 · 겹침 미리 알림
  if (phase.phase === "before") {
    const firstEv = [...commons].sort((a, b) => tsAbs(a.starts_at) - tsAbs(b.starts_at))[0];
    const firstTalk = talkList[0];
    const opening = firstEv && (!firstTalk || tsAbs(firstEv.starts_at) <= tsAbs(firstTalk.starts_at))
      ? `${hhmm(firstEv.starts_at)} ${firstEv.name}` : firstTalk ? `${hhmm(firstTalk.starts_at)} 첫 발표` : "";
    const mineFirst = talkList.filter((t) => saved.get(t.id) === "attend");
    const first = mineFirst[0] || talkList.find((t) => saved.has(t.id));
    const groups = ctx.conflictGroups;
    return (
      <section className="home-card home-nc" aria-labelledby={hid}>
        <div className="home-nc-top"><h2 id={hid} className="home-nc-h">학회 전 · {fmtDay(start)} {opening}</h2></div>
        <p className="v4-t-time home-nc-time">D-{phase.dDay}</p>
        {first ? (
          <>
            <p className="v4-t-meta v4-ink2">첫 내 발표 {hhmm(first.starts_at)} · {roomLabel(first)}</p>
            <a className="home-nc-title" href={`${base}/talk/${first.id}`} aria-label={talkAria(first, ctx)}><span className="home-nc-title-t">{first.title}</span></a>
            {isReal(first) && <p className="home-nc-real"><RealBadge /></p>}
          </>
        ) : <p className="v4-t-meta v4-ink2 home-nc-gap">저장한 발표 없음 · 시간표에서 ☆를 눌러 추가함</p>}
        {groups.length > 0 && (
          <a className="home-nc-cf" href={`${base}/mine`}
            aria-label={`${hhmm(groups[0][0].starts_at)} 겹침 ${groups.length}건, 하나만 참석, 내 일정에서 고르기`}>
            <Ico name="warn" /><span>{hhmm(groups[0][0].starts_at)} 겹침 {groups.length} · 하나만 참석</span>
            <span className="home-nc-go">고르기<Ico name="chevR" /></span>
          </a>
        )}
        <div className="home-nc-acts">
          {first ? <Button label="내 일정 보기" endContent={<Ico name="chevR" />} href={`${base}/mine`} />
            : <Button label="시간표 보기" endContent={<Ico name="chevR" />} href={`${base}/timetable`} />}
        </div>
      </section>
    );
  }

  // 학회 끝남: 정리 + 연결하러 가는 길
  if (phase.phase === "after") {
    const a = [...saved.values()].filter((s) => s === "attend").length;
    const m = saved.size - a;
    return (
      <section className="home-card home-nc" aria-labelledby={hid}>
        <div className="home-nc-top">
          <h2 id={hid} className="home-nc-h">학회 끝남 · {fmtDay(start)}{conf.conference.end_date && conf.conference.end_date !== start ? `–${fmtDay(conf.conference.end_date)}` : ""}</h2>
        </div>
        {saved.size ? (
          <>
            <p className="v4-t-title home-nc-sum">참석 {a} · 자료만 저장 {m}</p>
            <p className="v4-t-meta v4-ink2">끝난 내 발표를 내 연구와 연결해 볼 수 있음 · 결과는 고른 것만 내 연구에 저장함</p>
          </>
        ) : <p className="v4-t-meta v4-ink2 home-nc-gap">저장한 발표 없음 · 시간표에서 발표를 골라 내 연구와 연결해 볼 수 있음</p>}
        <div className="home-nc-acts">
          <Button label="내 연구 보기" endContent={<Ico name="chevR" />} href={`${base}/research`} />
          {!saved.size && <Button label="시간표 보기" endContent={<Ico name="chevR" />} href={`${base}/timetable`} />}
        </div>
      </section>
    );
  }

  // 학회 중: 진행 중인 내 발표
  const g = myDay.next;
  if (myDay.live) {
    const t = myDay.live;
    return (
      <section className="home-card home-nc" aria-labelledby={hid}>
        <div className="home-nc-top">
          <h2 id={hid} className="home-nc-h">진행 중인 내 발표 · {hhmm(t.ends_at)} 끝남</h2>
          <NowChip>진행 중</NowChip>
        </div>
        <a className="home-nc-title" href={`${base}/talk/${t.id}`} aria-label={talkAria(t, ctx)}><span className="home-nc-title-t">{t.title}</span></a>
        <TalkMarks talk={t} layout="wrap" className="home-nc-marks" srPositive={false} hide={{ saveOnly: true }} />
        <p className="v4-t-meta v4-ink2"><Dots items={[roomLabel(t), <Speaker t={t} />]} /></p>
        {g && (
          <p className="v4-t-meta home-nc-then">
            그다음 · {hhmm(g.start)} · {g.conflict
              ? <a href={`${base}/mine`} className="home-nc-thencf"><Ico name="warn" />겹침 {g.items.length} · 하나만 참석</a>
              : roomLabel(g.items[0])}
          </p>
        )}
        <CardActions t={t} ctx={ctx} />
      </section>
    );
  }

  // 오늘 남은 내 발표 없음
  if (!g) {
    return (
      <section className="home-card home-nc" aria-labelledby={hid}>
        <h2 id={hid} className="home-nc-h">오늘 남은 내 발표 없음 · 시간표에서 추가함</h2>
        <div className="home-nc-acts"><Button label="시간표 보기" endContent={<Ico name="chevR" />} href={`${base}/timetable`} /></div>
      </section>
    );
  }

  const until = minutesUntil(g.start, clock);
  const head = (
    <>
      <div className="home-nc-top">
        <h2 id={hid} className="home-nc-h">다음 내 발표</h2>
        <Chip>{fmtIn(until)}</Chip>
      </div>
      <p className="v4-t-time home-nc-time">{fmtRange(g.start, g.end)}</p>
    </>
  );
  // 겹침: 선택 줄마다 [이것만 참석] (누르면 나머지는 자료만 저장 + 되돌리기 토스트)
  if (g.conflict) {
    return (
      <section className="home-card home-nc home-nc--cf" aria-labelledby={hid}>
        {head}
        <p className="home-nc-warn"><Ico name="warn" />겹침 · 하나만 참석 · 나머지는 자료만 저장</p>
        {g.items.map((t) => <ChoiceRow key={t.id} t={t} ctx={ctx} />)}
      </section>
    );
  }
  const t = g.items[0];
  return (
    <section className="home-card home-nc" aria-labelledby={hid}>
      {head}
      <a className="home-nc-title" href={`${base}/talk/${t.id}`} aria-label={talkAria(t, ctx)}><span className="home-nc-title-t">{t.title}</span></a>
      <TalkMarks talk={t} layout="wrap" className="home-nc-marks" srPositive={false} hide={{ saveOnly: true }} />
      <p className="v4-t-meta v4-ink2"><Dots items={[roomLabel(t), <Speaker t={t} />]} /></p>
      <CardActions t={t} ctx={ctx} />
    </section>
  );
}

// ---------------------------------------------------------------- 호실 현황 (D7)

/** 오늘 시간대와 호실별 발표 (휴대폰 줄 · 데스크톱 표가 같이 쓴다) */
function useBoard(ctx) {
  const { talkList, rooms, clock } = ctx;
  return useMemo(() => {
    const today = talkList.filter((t) => sameDay(t.starts_at, clock));
    const slots = buildSlots(today);
    const boardRooms = rooms.filter((r) => today.some((t) => t.room === r.code));
    // 그 시간대에 이 호실에서 하는 발표: 진행 중이면 지금 진행 중인 것, 아니면 그 시각에 시작하거나 걸쳐 있는 것
    const talkAt = (room, slot, live) => {
      const list = today.filter((t) => t.room === room.code);
      if (live) return list.find((t) => isLive(t, clock)) || null;
      return list.find((t) => tsAbs(t.starts_at) === slot.startAbs)
        || list.find((t) => tsAbs(t.starts_at) <= slot.startAbs && slot.startAbs < tsAbs(t.ends_at)) || null;
    };
    const floors = [...new Set(boardRooms.map((r) => r.floor).filter(Boolean))];
    return {
      slots, boardRooms, talkAt, floors,
      cur: currentSlot(slots, clock), nxt: nextSlot(slots, clock), focus: focusSlot(slots, clock, 10),
    };
  }, [talkList, rooms, clock]);
}

function RoomBoard({ ctx, idp }) {
  const b = useBoard(ctx);
  const [pick, setPick] = useState(null); // null = 규칙대로 (D7: 진행 중이 10분 이하로 남으면 '다음')
  if (!b.boardRooms.length || (!b.cur && !b.nxt)) return null;
  const mode = (pick === "live" && b.cur) || (pick === "next" && b.nxt) ? pick : b.focus.mode;
  const slot = mode === "live" ? b.cur : b.nxt;
  const hid = `${idp}-board-h`;
  const lbl = mode === "live" ? "진행 중" : "다음";
  const both = b.cur && b.nxt;
  return (
    <section className="home-sec home-board" aria-labelledby={hid}>
      <h2 id={hid} className="home-sec-h">호실 현황{b.floors.length === 1 ? ` · ${b.floors[0]}` : ""}</h2>
      {both ? (
        <SegmentedControl label="호실 현황 시간대" value={mode} onChange={setPick} layout="fill" size="sm">
          <SegmentedControlItem value="live" label={`진행 중 ${fmtRange(b.cur.start, b.cur.end)}`} icon={<Ico name="dot" size={10} />} />
          <SegmentedControlItem value="next" label={`다음 ${fmtRange(b.nxt.start, b.nxt.end)}`} />
        </SegmentedControl>
      ) : (
        <p className="home-board-one">
          {mode === "live" ? <NowChip>진행 중</NowChip> : <Chip>다음 · {fmtIn(minutesUntil(slot.start, ctx.clock))}</Chip>}
          <span className="v4-tnum">{fmtRange(slot.start, slot.end)}</span>
        </p>
      )}
      <ul className="home-group home-rrows">
        {b.boardRooms.map((r) => {
          const t = b.talkAt(r, slot, mode === "live");
          if (!t) {
            return (
              <li key={r.id} className="home-rrow home-rrow--none">
                <span className="home-rn v4-t-room">{r.code}</span><span className="v4-t-meta">발표 없음</span>
              </li>
            );
          }
          const rc = ctx.recOf(t.id);
          const st = ctx.saved.get(t.id);
          const real = isReal(t);
          const aria = [`${r.code}호`, `${lbl} ${hhmm(t.starts_at)}`, t.title, real && "실제 공개 발표자료",
            rc && (rc.ai ? `추천 ${rc.rank}위` : `추천 ${rc.rank}위, 초록 기준`), st && ST_LABEL[st]].filter(Boolean).join(", ");
          const stIco = st === "attend" ? <Ico name="star" className="home-rr-st home-rr-st--on" />
            : st === "material_only" ? <Ico name="saveonly" className="home-rr-st" /> : null;
          return (
            <li key={r.id}>
              <a className="home-rrow" href={`${ctx.base}/talk/${t.id}`} aria-label={aria}>
                <span className="home-rn v4-t-room" aria-hidden="true">{r.code}</span>
                {/* 한 줄 44px (D36·D39): 제목(말줄임) · [실제 공개 발표자료] · ◆ 추천 n · ★. 전체 제목은 줄 이름(aria-label)에 */}
                <span className="home-rr-b" aria-hidden="true">
                  <span className="home-rr-ttl v4-trunc">{t.title}</span>
                  {(real || rc) && <span className="home-rr-m">{real && <RealBadge />}{rc && <RecMark r={rc} />}</span>}
                </span>
                {stIco}
              </a>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/** 데스크톱 호실 현황 표: 행 = 호실, 열 = ● 진행 중 · 다음 · 그다음 (D37). 아래에 남은 공통 일정 한 줄 */
function RoomTable({ ctx, idp }) {
  const b = useBoard(ctx);
  if (!b.boardRooms.length || (!b.cur && !b.nxt)) return null;
  const startIdx = b.slots.indexOf(b.cur || b.nxt);
  const cols = b.slots.slice(startIdx, startIdx + 3);
  const hid = `${idp}-rt-h`;
  const commons = ctx.commons.filter((c) => sameDay(c.starts_at, ctx.clock) && !isEnded(c, ctx.clock))
    .sort((a, c) => tsAbs(a.starts_at) - tsAbs(c.starts_at)).slice(0, 2);
  const realRoom = (r) => r.sessions.some((s) => s.talks.some(isReal));
  return (
    <section className="home-card home-rt" aria-labelledby={hid}>
      <div className="home-rt-wrap">
        <table>
          <thead>
            <tr>
              <th scope="col" className="home-rt-cap"><h2 id={hid} className="v4-t-section">호실 현황</h2></th>
              {cols.map((s, i) => {
                const live = s === b.cur;
                const first = i === (b.cur ? 1 : 0);
                return (
                  <th key={s.key} scope="col">
                    <span className="home-rt-colh">
                      {live ? <NowChip>진행 중</NowChip> : first
                        ? <Chip>{b.cur ? "다음" : `다음 · ${fmtIn(minutesUntil(s.start, ctx.clock))}`}</Chip> : null}
                      <span className="v4-tnum">{fmtRange(s.start, s.end)}</span>
                    </span>
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {b.boardRooms.map((r) => (
              <tr key={r.id}>
                <th scope="row">
                  <b>{r.name || `${r.code}호`}{r.floor ? ` · ${r.floor}` : ""}</b>
                  <RoomTrack track={r.track} real={realRoom(r)} className="v4-t-meta v4-ink2 home-rt-track" />
                </th>
                {cols.map((s) => {
                  const t = b.talkAt(r, s, s === b.cur);
                  if (!t) return <td key={s.key}><span className="v4-t-meta home-rt-none">발표 없음</span></td>;
                  const st = ctx.saved.get(t.id);
                  return (
                    <td key={s.key}>
                      <a className="home-rcell" href={`${ctx.base}/talk/${t.id}`} aria-label={talkAria(t, ctx)}>
                        <span className="home-rc-t v4-trunc" aria-hidden="true">{t.title}</span>
                        <span className="home-rc-m" aria-hidden="true">
                          {isReal(t) && <RealBadge />}
                          {st === "attend" && <Mark icon="star" tone="accent"><VisuallyHidden>참석</VisuallyHidden></Mark>}
                          <TalkMarks talk={t} hide={{ real: true }} srPositive={false} />
                        </span>
                      </a>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {commons.length > 0 && (
        <p className="v4-t-meta v4-ink2 home-rt-common">
          <Dots items={commons.map((c) => `${hhmm(c.starts_at)} ${c.name}${c.place ? ` · ${c.place}` : ""}`)} />
        </p>
      )}
    </section>
  );
}

// ---------------------------------------------------------------- 학회 전: 내 일정 미리 보기

function PreviewMine({ ctx, idp }) {
  const { talkList, saved, base, conf } = ctx;
  const list = talkList.filter((t) => saved.has(t.id));
  const hid = `${idp}-pv-h`;
  if (!list.length) return null;
  return (
    <section className="home-sec" aria-labelledby={hid}>
      <h2 id={hid} className="home-sec-h">내 일정 미리 보기 · {fmtDay(conf.timetable.date || conf.conference.start_date)}</h2>
      <ul className="home-group">
        {list.map((t) => {
          const st = saved.get(t.id);
          const cs = ctx.conflictsOf(t.id);
          return (
            <li key={t.id}>
              <a className="home-erow" href={`${base}/talk/${t.id}`} aria-label={talkAria(t, ctx)}>
                <span className="home-erow-t" aria-hidden="true">
                  <span className="v4-t-row v4-trunc">{t.title}</span>
                  <Dots className="home-erow-m home-erow-m--wrap v4-t-meta" items={[
                    <span className="v4-tnum">{hhmm(t.starts_at)}</span>,
                    roomLabel(t),
                    isReal(t) && <RealBadge />,
                    st === "attend" ? <Mark icon="star" tone="accent">참석</Mark> : <Mark icon="saveonly">자료만 저장</Mark>,
                    cs.length > 0 && <Mark icon="warn" tone="conflict">겹침 {cs.map((c) => `${c.room}호`).join("·")}</Mark>,
                  ]} />
                </span>
                <Ico name="chevR" className="v4-ink3" />
              </a>
            </li>
          );
        })}
      </ul>
      {ctx.otherDays > 0 && <p className="v4-t-meta v4-ink2 home-note">다른 날 저장한 발표 {ctx.otherDays}개는 내 일정에서 확인함</p>}
    </section>
  );
}

// ---------------------------------------------------------------- 데스크톱: 오늘 내 일정 타임라인

function MyTimeline({ ctx, idp }) {
  const { talkList, saved, commons, clock, phase, base, conflictGroups, conf } = ctx;
  const day = phase.phase === "before" ? (conf.timetable.date || conf.conference.start_date) : clock.day;
  const mineToday = talkList.filter((t) => saved.has(t.id) && sameDay(t.starts_at, day));
  const evs = commons.filter((c) => sameDay(c.starts_at, day));
  if (!mineToday.length) return null;
  const a = mineToday.filter((t) => saved.get(t.id) === "attend").length;
  const items = [...evs.map((c) => ({ at: tsAbs(c.starts_at), c })), ...mineToday.map((t) => ({ at: tsAbs(t.starts_at), t }))]
    .sort((x, y) => x.at - y.at || (x.c ? -1 : 1));
  const showNow = phase.phase === "during" && sameDay(clock, day);
  const done = new Set();
  const rows = [];
  let nowPut = !showNow;
  for (const it of items) {
    if (!nowPut && it.at > clock.abs) {
      rows.push(<li key="now" className="home-tl-now"><NowChip>지금 {clock.hhmm}</NowChip></li>);
      nowPut = true;
    }
    if (it.c) {
      const c = it.c;
      rows.push(
        <li key={`c${c.id}`} className="home-tl-c">
          <span className="home-tl-tm v4-tnum">{hhmm(c.starts_at)}</span>
          <span className="home-tl-x">{c.name}{c.place ? ` · ${c.place}` : ""}</span>
          {isEnded(c, clock) && <span className="v4-t-meta v4-ink2">끝남</span>}
        </li>,
      );
      continue;
    }
    const t = it.t;
    if (done.has(t.id)) continue;
    const grp = conflictGroups.find((gr) => gr.some((x) => x.id === t.id));
    if (grp) {
      grp.forEach((x) => done.add(x.id));
      rows.push(
        <li key={`g${t.id}`}>
          <span className="home-tl-tm v4-tnum">{hhmm(t.starts_at)}</span>
          <a className="home-tl-x home-tl-cf" href={`${base}/mine`}><Ico name="warn" />겹침 {grp.length} · 하나만 참석</a>
          <span />
        </li>,
      );
      continue;
    }
    const st = saved.get(t.id);
    const ended = isEnded(t, clock);
    rows.push(
      <li key={t.id}>
        <span className="home-tl-tm v4-tnum">{hhmm(t.starts_at)}</span>
        <a className="home-tl-x home-tl-link" href={`${base}/talk/${t.id}`} aria-label={talkAria(t, ctx, { ended })}>
          {isReal(t) && <RealBadge />}<span className="v4-trunc">{t.title}</span>
        </a>
        <span className="v4-t-meta v4-ink2 v4-nw">
          {t.room}호{st === "material_only" && <> · <Mark icon="saveonly">자료만 저장</Mark></>}{ended ? " · 끝남" : ""}
        </span>
      </li>,
    );
  }
  if (!nowPut) rows.push(<li key="now" className="home-tl-now"><NowChip>지금 {clock.hhmm}</NowChip></li>);
  const hid = `${idp}-tl-h`;
  return (
    <section className="home-card home-tl" aria-labelledby={hid}>
      <h2 id={hid} className="v4-t-section">
        {phase.phase === "before" ? `내 일정 · ${fmtDay(day)}` : "오늘 내 일정"}
        <span className="v4-t-meta v4-ink2"> · 참석 {a} · 자료만 저장 {mineToday.length - a}</span>
      </h2>
      <ol className="home-tl-list">{rows}</ol>
    </section>
  );
}

// ---------------------------------------------------------------- 공통 일정 (휴대폰)

function Commons({ ctx, idp }) {
  const { commons, clock, phase, conf } = ctx;
  if (phase.phase === "after") return null;
  const before = phase.phase === "before";
  const day = before ? (conf.timetable.date || conf.conference.start_date) : clock.day;
  const list = commons.filter((c) => sameDay(c.starts_at, day) && (before || !isEnded(c, clock)))
    .sort((a, b) => tsAbs(a.starts_at) - tsAbs(b.starts_at));
  if (!list.length) return null;
  const hid = `${idp}-cm-h`;
  return (
    <section className="home-sec" aria-labelledby={hid}>
      <h2 id={hid} className="home-sec-h">{before ? `공통 일정 · ${fmtDay(day)}` : "오늘 남은 공통 일정"}</h2>
      <ul className="home-bands">
        {list.map((c) => (
          <li key={c.id ?? c.name} className="home-band">
            <span className="home-band-t v4-tnum">{hhmm(c.starts_at)}</span>
            <span>{c.name}{c.place ? ` · ${c.place}` : ""}</span>
            {isLive(c, clock) && <span className="home-band-live"><NowChip>진행 중</NowChip></span>}
          </li>
        ))}
      </ul>
    </section>
  );
}

// ---------------------------------------------------------------- 화면

function ProfileNotice({ ctx }) {
  if (ctx.profile) return null;
  return (
    <Banner status="info" title="연구 프로필 없음 · 추천과 내 연구 연결에 씀"
      endContent={<Button size="sm" label="프로필 입력" onClick={ctx.openProfile} />} />
  );
}

export default function Home(ctx) {
  const { conf, clock, phase, myDay, isPhone, fictional } = ctx;
  const idp = isPhone ? "hm" : "hd";
  const ended = phase.phase === "before" ? [] : myDay.ended;
  const venue = venueLabel(conf, fictional);
  const start = conf.conference.start_date;

  if (isPhone) {
    return (
      <main className="v4-main home-page">
        <VisuallyHidden as="h1">홈 · {conf.conference.name}</VisuallyHidden>
        <div className="home-col">
          <ProfileNotice ctx={ctx} />
          <NextCard ctx={ctx} idp={idp} />
          <EndedBlock ctx={ctx} list={ended} idp={idp} />
          {phase.phase === "before" ? <PreviewMine ctx={ctx} idp={idp} /> : phase.phase === "during" && <RoomBoard ctx={ctx} idp={idp} />}
          <Recs ctx={ctx} variant="phone" idp={`${idp}-rec`} />
          <Commons ctx={ctx} idp={idp} />
        </div>
      </main>
    );
  }

  // 데스크톱 위 줄: '10.15 (목) 1일차 · ● 지금 10:52 · A컨벤션센터 (가상)'
  const top = phase.phase === "during" ? (
    <>
      <span>{fmtDay(clock.day)} {phase.dayNo}일차</span><span className="home-sep" aria-hidden="true">·</span>
      <NowChip>지금 {clock.hhmm}</NowChip>
    </>
  ) : phase.phase === "before" ? (
    <>
      <span>{fmtDay(start)} 시작</span><span className="home-sep" aria-hidden="true">·</span>
      <Chip className="v4-chip--line">학회 전 · D-{phase.dDay} · 오늘 {fmtDay(clock.day)}</Chip>
    </>
  ) : (
    <>
      <span>{fmtDay(start)}{conf.conference.end_date && conf.conference.end_date !== start ? `–${fmtDay(conf.conference.end_date)}` : ""}</span>
      <span className="home-sep" aria-hidden="true">·</span>
      <Chip className="v4-chip--line">학회 끝남 · 오늘 {fmtDay(clock.day)}</Chip>
    </>
  );
  return (
    <main className="v4-main home-page">
      <h1 className="home-dtop">
        <VisuallyHidden>홈 · {conf.conference.name} · </VisuallyHidden>
        {top}
        {venue && <><span className="home-sep" aria-hidden="true">·</span><span>{venue}</span></>}
      </h1>
      {!ctx.profile && <div className="home-dnotice"><ProfileNotice ctx={ctx} /></div>}
      <div className="home-grid">
        <div className="home-col">
          <NextCard ctx={ctx} idp={idp} />
          <EndedBlock ctx={ctx} list={ended} idp={idp} />
          {phase.phase !== "after" && <MyTimeline ctx={ctx} idp={idp} />}
        </div>
        <div className="home-col">
          {phase.phase === "before" ? <PreviewMine ctx={ctx} idp={idp} /> : phase.phase === "during" && <RoomTable ctx={ctx} idp={idp} />}
          <Recs ctx={ctx} variant="desk" idp={`${idp}-rec`} className="home-card" />
        </div>
      </div>
    </main>
  );
}
