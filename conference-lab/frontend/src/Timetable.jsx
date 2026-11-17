import { useEffect, useRef, useState } from "react";
import { api, hhmm, localTime, minutes, waitJob } from "./api.js";
import FloorPlan from "./FloorPlan.jsx";

// 실제 공개 발표(demo_label)는 "(가상)" 대신 실제 자료 표시 (AGENTS.md §11)
export function Speaker({ t }) {
  return t.demo_label ? (
    <span>{t.speaker_name} · <b className="real">{t.demo_label}</b></span>
  ) : (
    <span>{(t.speaker_name || "").replace(/ \(가상\)$/, "")} (가상)</span>
  );
}

// AI 게이트가 분석을 막는 이유 (backend material.ai_usable_slides의 reason)
export const AI_REASON = {
  not_viewable: ["연구 연결 불가", "볼 수 있는 자료 중 AI 처리를 허용한 자료가 없음 · 근거 자료 없음"],
  no_material: ["자료 미공개", "발표자료가 공개되지 않음 · 근거 자료 없음"],
  ai_not_allowed: ["AI 처리 비허용", "발표자가 AI 처리를 허용하지 않음 · 열람만 가능"],
  not_ready: ["자료 처리 중", "자료 처리가 아직 끝나지 않음 · 지금은 분석할 수 없음"],
  no_usable_slides: ["추출된 텍스트 없음", "텍스트를 추출한 슬라이드가 없음 · 근거 자료 없음"],
};

export const aiReason = (t) => (t.ai_reason !== undefined ? t.ai_reason
  : t.no_material ? "no_material" : t.ai_allowed ? null : "ai_not_allowed");

// 연구 연결이 되는 발표는 표시하지 않고, 안 되는 경우(예외)만 회색 글자로 알린다
export function AiMark({ t }) {
  const r = aiReason(t);
  return r ? <span className="tag muted">{AI_REASON[r]?.[0] || "분석 불가"}</span> : null;
}

export function StarButton({ id, title, saved, setSchedule }) {
  const st = saved.get(id);
  return (
    // 켜고 끄는 버튼: 이름은 고정하고 상태는 aria-pressed로만 알린다 ("빼기, 눌림"처럼 겹쳐 읽히지 않게)
    <button className={`star ${st ? "on" : ""}`} aria-pressed={!!st} title={st ? "내 일정에서 빼기" : "내 일정에 저장"}
      aria-label={`내 일정: ${title}`}
      onClick={(e) => { e.preventDefault(); setSchedule(id, st ? null : "attend"); }}>
      <span aria-hidden="true">{st ? "★" : "☆"}</span>
    </button>
  );
}

// 호실 색: 작은 사각 점과 세션 왼쪽 띠에만 쓴다 (목업 규칙). 보라·초록 계열은 연구 연결 패널 전용이라 피한다
const ROOM_COLORS = ["#0e7490", "#a16207", "#4d7c0f", "#be185d", "#57534e", "#0f766e", "#b45309", "#0369a1"];
export const roomColor = (i) => ROOM_COLORS[i % ROOM_COLORS.length];

// 세로 시간축: 세션 구간은 비례(1분 = PPM px), 공통 일정·빈 시간은 고정 높이로 압축 (목업과 같은 방식)
const PPM = 2.7;
const HDR = 24;
const CMP_EVENT = 44;
const CMP_GAP = 16;
const fmt = (m) => `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;

function buildAxis(spans, commons) {
  const pts = [...new Set([...spans, ...commons].flatMap((x) => [x.a, x.b]))].sort((x, y) => x - y);
  const segs = [];
  let y = 0;
  for (let i = 0; i < pts.length - 1; i++) {
    const a = pts[i];
    const b = pts[i + 1];
    if (spans.some((s) => s.a === a)) y += HDR; // 세션 이름 줄
    const lin = spans.some((s) => s.a <= a && b <= s.b);
    const ev = commons.some((c) => c.a <= a && b <= c.b);
    const h = lin ? (b - a) * PPM : ev ? CMP_EVENT : CMP_GAP;
    segs.push({ a, b, y, h });
    y += h;
  }
  const yOf = (m) => {
    const s = segs.find((x) => x.a <= m && m < x.b) || segs[segs.length - 1];
    if (!s) return 0;
    return s.y + ((Math.min(m, s.b) - s.a) / (s.b - s.a)) * s.h;
  };
  // 공통 일정 상자 높이: 그 구간의 세그먼트 높이만 (세션 이름 줄은 넣지 않는다)
  const spanOf = (a, b) => segs.filter((x) => x.a >= a && x.b <= b).reduce((sum, x) => sum + x.h, 0);
  return { yOf, spanOf, total: y, start: pts[0], end: pts[pts.length - 1] };
}

function Grid({ rooms, commons, base, saved, conflictsOf, setSchedule, focus }) {
  const spans = rooms.flatMap((r) => r.sessions.map((s) => ({ a: minutes(s.starts_at), b: minutes(s.ends_at) })));
  const evs = commons.map((c) => ({ ...c, a: minutes(c.starts_at), b: minutes(c.ends_at) }));
  const ax = buildAxis(spans, evs);
  const hours = [];
  for (let h = Math.ceil(ax.start / 60) * 60; h <= ax.end; h += 60) hours.push(h);
  return (
    <div className="vt-scroll">
      <div className="vt" style={{ "--n": rooms.length, "--hdr": `${HDR}px` }}>
        <div className="vt-head">
          <div />
          {rooms.map((r) => (
            <div key={r.id} className="vt-col-h">
              <b><i className="swatch" style={{ background: r.color }} />{r.name || `${r.code}호`}</b>
              <span>{r.track || " "}</span>
            </div>
          ))}
        </div>
        <div className="vt-body" style={{ height: ax.total }}>
          {hours.map((m) => (
            <div key={m}>
              <div className="vt-line" style={{ top: ax.yOf(m) }} />
              <span className="vt-hr" style={{ top: ax.yOf(m) }}>{fmt(m)}</span>
            </div>
          ))}
          <div className="vt-cols">
            {rooms.map((r) => (
              <div key={r.id} className="vt-col">
                {r.sessions.map((s) => {
                  const top = ax.yOf(minutes(s.starts_at)) - HDR;
                  return (
                    <div key={s.id} className="vt-sess" style={{ "--c": r.color, top, height: ax.yOf(minutes(s.ends_at)) - top }}>
                      <div className="vt-sess-h" title={`${s.name} 세션`}>{s.name}</div>
                      {s.talks.map((t) => {
                        const st = saved.get(t.id);
                        const cf = conflictsOf(t.id).length;
                        const y0 = ax.yOf(minutes(t.starts_at)) - top;
                        return (
                          <a key={t.id} href={`${base}/talk/${t.id}`} title={t.demo_label ? `${t.title} · ${t.demo_label}` : t.title}
                            className={`talk vt-talk ${t.demo_label ? "realtalk" : ""} ${st ? "starred" : ""} ${focus === "mine" && !st ? "dim" : ""}`}
                            style={{ top: y0, height: ax.yOf(minutes(t.ends_at)) - top - y0 }}>
                            <span className="vt-tm">
                              {hhmm(t.starts_at)}
                              {cf > 0 && <i className="mk-cf">겹침</i>}
                              {st === "material_only" && <i className="mk-mat">자료만</i>}
                            </span>
                            <span className="vt-ttl">{t.title}</span>
                            <StarButton id={t.id} title={t.title} saved={saved} setSchedule={setSchedule} />
                          </a>
                        );
                      })}
                    </div>
                  );
                })}
              </div>
            ))}
          </div>
          <div className="vt-commons">
            {evs.map((c) => (
              <div key={c.id ?? c.name + c.a} className="vt-common" style={{ top: ax.yOf(c.a) + 2, height: ax.spanOf(c.a, c.b) - 4 }}>
                <b>{c.name}</b><span>{hhmm(c.starts_at)}–{hhmm(c.ends_at)}{c.place ? ` · ${c.place}` : ""}</span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

function Agenda({ rooms, commons, base, saved, conflictsOf, setSchedule, focus }) {
  const slots = new Map();
  const slot = (m) => {
    if (!slots.has(m)) slots.set(m, { talks: [], commons: [] });
    return slots.get(m);
  };
  rooms.forEach((r) => r.sessions.forEach((s) => s.talks.forEach((t) => {
    if (focus === "mine" && !saved.get(t.id)) return;
    slot(minutes(t.starts_at)).talks.push({ ...t, room: r, color: r.color, session: s.name });
  })));
  commons.forEach((c) => slot(minutes(c.starts_at)).commons.push(c));
  const keys = [...slots.keys()].sort((a, b) => a - b);
  if (!keys.length) return <div className="info">조건에 맞는 발표가 없음</div>;
  return keys.map((m) => (
    <div key={m}>
      <div className="ag-time">{fmt(m)}</div>
      {slots.get(m).commons.map((c) => (
        <div key={c.id ?? c.name} className="ag-common"><b>{c.name}</b> · {hhmm(c.starts_at)}–{hhmm(c.ends_at)}{c.place ? ` · ${c.place}` : ""}</div>
      ))}
      {slots.get(m).talks.map((t) => {
        const st = saved.get(t.id);
        const cf = conflictsOf(t.id);
        const hasTags = aiReason(t) || cf.length > 0 || st === "material_only";
        return (
          <a key={t.id} href={`${base}/talk/${t.id}`} className={`talk ag-card ${t.demo_label ? "realtalk" : ""} ${st ? "starred" : ""}`}>
            <div className="body">
              <div className="meta">
                <span className="rm"><i className="swatch" style={{ background: t.color }} />{t.room.name || `${t.room.code}호`}</span>
                <span>{t.session}</span><span aria-hidden="true">·</span><Speaker t={t} />
              </div>
              <div className="ttl">{t.title}</div>
              {hasTags && (
                <div className="tags">
                  <AiMark t={t} />
                  {cf.length > 0 && <span className="pill conflict">겹침 · {cf[0].room}호</span>}
                  {st === "material_only" && <span className="pill mat">자료만 저장</span>}
                </div>
              )}
            </div>
            <StarButton id={t.id} title={t.title} saved={saved} setSchedule={setSchedule} />
          </a>
        );
      })}
    </div>
  ));
}

// 1단계 입구: 연구 프로필 기반 추천 + 추천 이유 한 줄 (AGENTS.md §1, §5). 실시간 작업자가 만든다
const REC_FIRST = 3; // 처음에는 3개만, 나머지는 "더 보기"
function Recommendations({ mine, talks, saved, setSchedule, notify, refreshMine, openProfile, slug, base }) {
  const rec = mine?.recommendations;
  const pendingJob = mine?.jobs?.recommend;
  const [step, setStep] = useState(null);
  const [more, setMore] = useState(false);
  const gone = useRef(false);
  const following = useRef(new Set()); // 같은 작업을 두 번 따라가지 않게 (개발 모드는 효과를 두 번 실행한다)
  useEffect(() => { // StrictMode(개발)는 마운트를 두 번 하므로 다시 들어올 때 되돌린다
    gone.current = false;
    return () => { gone.current = true; };
  }, []);

  const follow = async (jobId) => {
    if (following.current.has(jobId)) return;
    following.current.add(jobId);
    setStep("대기 중");
    try {
      const r = await waitJob(jobId, { onStep: setStep, cancelled: () => gone.current });
      if (r) {
        await refreshMine();
        notify("추천을 새로 만들었어요");
      }
    } catch (e) {
      if (!gone.current) {
        notify(`추천하지 못함 · ${e.message}`, "error");
        await refreshMine(); // 실패한 작업을 다시 "진행 중"으로 읽지 않게
      }
    }
    following.current.delete(jobId);
    if (!gone.current) setStep(null);
  };
  // 새로고침 전에 요청한 추천이 아직 처리 중이면 이어서 보여 준다
  useEffect(() => {
    if (pendingJob && !step) follow(pendingJob.id);
  }, [pendingJob?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const ask = async () => {
    setStep("대기 중");
    try {
      const r = await api("POST", `/api/conferences/${slug}/recommendations`);
      return follow(r.job.id);
    } catch (e) {
      notify(`추천하지 못함 · ${e.message}`, "error");
      setStep(null);
    }
  };
  const dismiss = async (id) => {
    try {
      await api("POST", `/api/recommendations/${id}/dismiss`);
      await refreshMine();
      notify("관심 없음으로 기록 · 추천에서 뺐어요");
    } catch (e) {
      notify(`기록 실패 · ${e.message}`, "error");
    }
  };

  const canAsk = mine?.profile && mine?.live_ai && !step;
  const items = (rec?.items || []).filter((it) => talks[it.talk_id]);
  const elsewhere = (rec?.items || []).length - items.length; // 시간표는 첫날만 불러온다
  return (
    <section className="card recs" aria-labelledby="rec-h">
      <div className="rechead">
        <h2 id="rec-h">내 연구와 가까운 발표</h2>
        <span className="tag ai">AI 추천</span>
        <span className="grow" />
        {canAsk && <button className="btn small" id="runR" onClick={ask}>{rec ? "다시 추천받기" : "추천받기"}</button>}
      </div>
      {canAsk && <div className="info small send">Google Gemini API로 보냄: 연구 프로필 · AI 허용 발표 상위 5개의 제목·초록·슬라이드 일부</div>}
      {!mine?.profile ? (
        <div className="info">연구 프로필을 입력하면 관련 발표를 추천함 <button className="link" onClick={openProfile}>연구 프로필 입력</button></div>
      ) : step ? (
        <div className="info" role="status" aria-live="polite"><b>{step}</b> · 발표 순위 계산 → 추천 이유 작성 (1–2분 걸릴 수 있음)</div>
      ) : !rec ? (
        <div className="muted small">
          {mine.live_ai ? "아직 추천 없음 · ‘추천받기’를 누르면 지금 연구 프로필로 추천함" : "아직 추천 없음 · 지금은 추천받을 수 없음"}
        </div>
      ) : (
        <>
          {rec.stale && <div className="info warn">추천을 만든 뒤 연구 프로필이 바뀜 · 다시 추천받으면 지금 프로필로 만듦</div>}
          {items.length === 0 && elsewhere === 0 && <div className="muted small">추천한 발표를 모두 ‘관심 없음’으로 뺐음</div>}
          {elsewhere > 0 && <div className="muted small">다른 날 발표 {elsewhere}개도 추천됨 (이 화면은 첫날 시간표만 보여 줌)</div>}
          {items.length > 0 && (
            <ol className="reclist">
              {items.slice(0, more ? items.length : REC_FIRST).map((it) => {
                const t = talks[it.talk_id];
                return (
                  <li key={it.talk_id} className="rec">
                    <div className="body">
                      <a className="title" href={`${base}/talk/${t.id}`}>{t.title}</a>
                      <div className="meta">{hhmm(t.starts_at)} · {t.roomName || `${t.room}호`} · <Speaker t={t} /> <AiMark t={t} /></div>
                      <p className="reason">
                        {it.reason_source === "ai" ? <span className="k ai">추천 이유 (AI)</span> : <span className="k">초록 기준</span>} {it.reason}
                      </p>
                    </div>
                    <div className="side">
                      <StarButton id={t.id} title={t.title} saved={saved} setSchedule={setSchedule} />
                      <button className="btn ghost small" onClick={() => dismiss(t.id)} aria-label={`관심 없음: ${t.title}`}>관심 없음</button>
                    </div>
                  </li>
                );
              })}
            </ol>
          )}
          <div className="recfoot">
            {items.length > REC_FIRST && (
              <button className="btn ghost small" onClick={() => setMore(!more)} aria-expanded={more}>
                {more ? "접기" : `더 보기 (${items.length - REC_FIRST})`}
              </button>
            )}
            <span className="grow" />
            <span className="muted small">{localTime(rec.created_at)} 기준</span>
          </div>
        </>
      )}
    </section>
  );
}

export default function Timetable({ conf, saved, conflictsOf, setSchedule, base, mine, talks, notify, refreshMine, openProfile }) {
  const tt = conf.timetable;
  const phone = window.matchMedia("(max-width: 720px)").matches;
  const [view, setView] = useState(phone ? "list" : "grid");
  const [focus, setFocus] = useState("all");
  const [room, setRoom] = useState(null); // 평면도에서 고른 호실 코드 (null = 전체)
  const empty = tt.rooms.every((r) => r.sessions.length === 0) && tt.common_events.length === 0;
  // 호실 색은 전체 목록 순서로 정한다 (걸러도 색이 바뀌지 않게)
  const shown = tt.rooms.map((r, i) => ({ ...r, color: roomColor(i) }))
    .filter((r) => r.sessions.length && (!room || r.code === room));
  const props = { rooms: shown, commons: tt.common_events, base, saved, conflictsOf, setSchedule, focus };
  const roomName = room && (tt.rooms.find((r) => r.code === room)?.name || `${room}호`);
  // v4로 다시 그리기 전까지 예전 스타일(.legacy) 안에서 그린다
  return (
    <div className="legacy"><main>
      <div className="page-h">
        <div><h1>시간표</h1><p>{conf.conference.start_date} · 현지 시간</p></div>
      </div>
      <Recommendations key={conf.conference.slug} slug={conf.conference.slug} base={base} mine={mine} talks={talks} saved={saved} setSchedule={setSchedule}
        notify={notify} refreshMine={refreshMine} openProfile={openProfile} />
      {tt.rooms.length > 0 && (
        <FloorPlan conf={conf.conference} rooms={tt.rooms} commons={tt.common_events} picked={room} onPick={setRoom} />
      )}
      {empty ? <div className="info">아직 등록된 일정 없음</div> : (
        <section className="card">
          <div className="tt-tools">
            {[["all", "전체"], ["mine", `★ 내 일정 ${saved.size}`]].map(([k, label]) => (
              <button key={k} className={`chip ${focus === k ? "on" : ""}`} aria-pressed={focus === k} onClick={() => setFocus(k)}>{label}</button>
            ))}
            {room && (
              <button className="chip on" onClick={() => setRoom(null)} aria-label={`${roomName}만 보기 해제`}>
                {roomName}만 보기 ✕
              </button>
            )}
            <span className="grow" />
            <div className="seg" role="group" aria-label="보기 방식">
              {[["list", "목록"], ["grid", "그리드"]].map(([k, label]) => (
                <button key={k} className={view === k ? "on" : ""} aria-pressed={view === k} onClick={() => setView(k)}>{label}</button>
              ))}
            </div>
          </div>
          {view === "grid" && props.rooms.length > 0 ? <Grid {...props} /> : <Agenda {...props} />}
        </section>
      )}
    </main></div>
  );
}
