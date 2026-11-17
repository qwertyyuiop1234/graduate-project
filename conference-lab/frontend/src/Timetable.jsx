import { hhmm } from "./api.js";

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

export default function Timetable({ conf, saved, conflictsOf, setSchedule, base }) {
  const tt = conf.timetable;
  return (
    <main>
      <h1>시간표 <span className="muted small">{conf.conference.start_date}</span></h1>
      {tt.common_events?.length > 0 && (
        <section className="common">
          {tt.common_events.map((e) => (
            <span key={e.name} className="tag">{hhmm(e.starts_at)}–{hhmm(e.ends_at)} {e.name}</span>
          ))}
        </section>
      )}
      {tt.rooms.length === 0 && <div className="info">아직 등록된 일정이 없음.</div>}
      <div className="rooms">
        {tt.rooms.map((r) => (
          <section key={r.code} className="room">
            <h2>{r.name || `${r.code}호`} <span className="muted small">{r.track}</span></h2>
            {r.sessions.map((s) => (
              <div key={s.name + s.starts_at} className="session">
                <div className="muted small">{hhmm(s.starts_at)} · {s.name}</div>
                {s.talks.map((t) => {
                  const cf = conflictsOf(t.id).length;
                  return (
                    <a key={t.id} className={`talk ${t.demo_label ? "realtalk" : ""}`} href={`${base}/talk/${t.id}`}>
                      <div className="row">
                        <span className="time">{hhmm(t.starts_at)}</span>
                        <span className="title">{t.title}</span>
                        <StarButton id={t.id} saved={saved} setSchedule={setSchedule} />
                      </div>
                      <div className="meta">
                        <Speaker t={t} /> <AiMark t={t} />
                        {saved.get(t.id) === "material_only" && <span className="tag">자료만</span>}
                        {cf > 0 && <span className="tag warn">겹침 {cf}</span>}
                      </div>
                    </a>
                  );
                })}
              </div>
            ))}
          </section>
        ))}
      </div>
    </main>
  );
}
