import { useState } from "react";
import { hhmm, minutes } from "./api.js";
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
  no_material: ["자료 미공개", "발표자료가 공개되지 않아 근거 자료 없음."],
  ai_not_allowed: ["AI 처리 비허용", "발표자가 이 자료의 AI 처리를 허용하지 않음. 열람만 가능하며 외부 LLM으로 보내지 않음."],
  not_ready: ["자료 처리 중", "자료 처리가 아직 끝나지 않아 분석할 수 없음."],
  no_usable_slides: ["추출된 텍스트 없음", "텍스트를 추출한 슬라이드가 없어 근거 자료 없음."],
};

export const aiReason = (t) => (t.ai_reason !== undefined ? t.ai_reason
  : t.no_material ? "no_material" : t.ai_allowed ? null : "ai_not_allowed");

export function AiMark({ t }) {
  const r = aiReason(t);
  if (r) return <span className="tag muted">{AI_REASON[r]?.[0] || "분석 불가"}</span>;
  return <span className="tag ok">연구 연결 가능</span>;
}

export function StarButton({ id, saved, setSchedule }) {
  const st = saved.get(id);
  return (
    <button className={`star ${st ? "on" : ""}`} aria-pressed={!!st} title={st ? "내 일정에서 빼기" : "내 일정에 저장"}
      onClick={(e) => { e.preventDefault(); setSchedule(id, st ? null : "attend"); }}>
      {st ? "★" : "☆"}
    </button>
  );
}

// 호실 색: 작은 사각 점과 세션 왼쪽 띠에만 쓴다 (목업 규칙)
const ROOM_COLORS = ["#0e7490", "#a16207", "#4d7c0f", "#be185d", "#6d28d9", "#0f766e", "#b45309", "#1d4ed8"];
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
                          <a key={t.id} href={`${base}/talk/${t.id}`} title={t.title}
                            className={`talk vt-talk ${t.demo_label ? "realtalk" : ""} ${st ? "starred" : ""} ${focus === "mine" && !st ? "dim" : ""}`}
                            style={{ top: y0, height: ax.yOf(minutes(t.ends_at)) - top - y0 }}>
                            <span className="vt-tm">
                              {hhmm(t.starts_at)}
                              {cf > 0 && <i className="mk-cf">겹침</i>}
                              {st === "material_only" && <i className="mk-mat">자료만</i>}
                            </span>
                            <span className="vt-ttl">{t.title}</span>
                            <StarButton id={t.id} saved={saved} setSchedule={setSchedule} />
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
        <div key={c.id ?? c.name} className="ag-common"><b>{c.name}</b> · {hhmm(c.starts_at)}–{hhmm(c.ends_at)}{c.place ? ` · ${c.place}` : ""} · 공통</div>
      ))}
      {slots.get(m).talks.map((t) => {
        const st = saved.get(t.id);
        const cf = conflictsOf(t.id);
        return (
          <a key={t.id} href={`${base}/talk/${t.id}`} className={`talk ag-card ${t.demo_label ? "realtalk" : ""} ${st ? "starred" : ""}`}>
            <div className="body">
              <div className="meta"><span className="rm"><i className="swatch" style={{ background: t.color }} />{t.room.name || `${t.room.code}호`}</span><span>{t.session}</span></div>
              <div className="ttl">{t.title}</div>
              <div className="tags">
                <Speaker t={t} /> <AiMark t={t} />
                {cf.length > 0 && <span className="pill conflict">겹침 · {cf[0].room}호</span>}
                {st === "material_only" && <span className="pill mat">자료만 저장</span>}
              </div>
            </div>
            <StarButton id={t.id} saved={saved} setSchedule={setSchedule} />
          </a>
        );
      })}
    </div>
  ));
}

export default function Timetable({ conf, saved, conflictsOf, setSchedule, base }) {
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
  return (
    <main>
      <div className="page-h">
        <div><h1>시간표</h1><p>{conf.conference.start_date} · 현지 시간</p></div>
      </div>
      {tt.rooms.length > 0 && (
        <FloorPlan conf={conf.conference} rooms={tt.rooms} commons={tt.common_events} picked={room} onPick={setRoom} />
      )}
      {empty ? <div className="info">아직 등록된 일정이 없음.</div> : (
        <section className="card">
          <div className="tt-tools">
            {[["all", "전체"], ["mine", `★ 내 일정 ${saved.size}`]].map(([k, label]) => (
              <button key={k} className={`chip ${focus === k ? "on" : ""}`} onClick={() => setFocus(k)}>{label}</button>
            ))}
            {room && (
              <button className="chip on" onClick={() => setRoom(null)} aria-label="호실 선택 해제">
                {tt.rooms.find((r) => r.code === room)?.name || `${room}호`}만 보기 ✕
              </button>
            )}
            <span className="grow" />
            <div className="seg">
              {[["list", "목록"], ["grid", "그리드"]].map(([k, label]) => (
                <button key={k} className={view === k ? "on" : ""} onClick={() => setView(k)}>{label}</button>
              ))}
            </div>
          </div>
          {view === "grid" && props.rooms.length > 0 ? <Grid {...props} /> : <Agenda {...props} />}
        </section>
      )}
    </main>
  );
}
