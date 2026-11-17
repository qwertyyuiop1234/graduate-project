import { useEffect, useRef, useState } from "react";
import { api, hhmm, SLUG, waitJob } from "./api.js";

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
  not_viewable: ["AI 분석 불가", "볼 수 있는 자료 중 AI 처리를 허용한 자료가 없어 근거 자료 없음."],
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

// 1단계 입구: 연구 프로필 기반 추천 + 추천 이유 한 줄 (AGENTS.md §1, §5). 실시간 작업자가 만든다
function Recommendations({ mine, talks, saved, setSchedule, notify, refreshMine, openProfile }) {
  const rec = mine?.recommendations;
  const pendingJob = mine?.jobs?.recommend;
  const [step, setStep] = useState(null);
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
        notify(`추천하지 못함 · ${e.message}`);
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
      const r = await api("POST", `/api/conferences/${SLUG}/recommendations`);
      return follow(r.job.id);
    } catch (e) {
      notify(`추천하지 못함 · ${e.message}`);
      setStep(null);
    }
  };
  const dismiss = async (id) => {
    try {
      await api("POST", `/api/recommendations/${id}/dismiss`);
      await refreshMine();
      notify("관심 없음으로 기록 · 추천에서 뺐어요");
    } catch (e) {
      notify(`기록 실패 · ${e.message}`);
    }
  };

  const items = (rec?.items || []).filter((it) => talks[it.talk_id]);
  const elsewhere = (rec?.items || []).length - items.length; // 시간표는 첫날만 불러온다
  return (
    <section className="recs" aria-labelledby="rec-h">
      <div className="rechead">
        <h2 id="rec-h">내 연구와 가까운 발표</h2>
        <span className="tag ai">AI 추천</span>
        <span className="grow" />
        {mine?.profile && mine?.live_ai && !step && (
          <button className="btn small" id="runR" onClick={ask}>{rec ? "다시 추천받기" : "추천받기"}</button>
        )}
      </div>
      {!mine?.profile ? (
        <div className="info">연구 프로필을 입력하면 관련 발표를 추천함. <button className="link" onClick={openProfile}>연구 프로필 입력</button></div>
      ) : step ? (
        <div className="info" role="status" aria-live="polite"><b>{step}</b> · 발표 순위 계산 → 추천 이유 작성 (1–2분 걸릴 수 있음)</div>
      ) : !rec ? (
        <div className="muted small">
          {mine.live_ai ? "아직 추천 없음 · ‘추천받기’를 누르면 지금 연구 프로필로 추천함." : "아직 추천 없음 · 실시간 AI 작업자가 꺼져 있어 지금은 추천할 수 없음."}
        </div>
      ) : (
        <>
          {rec.stale && <div className="info warn">추천을 만든 뒤 연구 프로필이 바뀜 · 다시 추천받으면 지금 프로필로 만듦</div>}
          {items.length === 0 && elsewhere === 0 && <div className="muted small">추천한 발표를 모두 ‘관심 없음’으로 뺐음.</div>}
          {elsewhere > 0 && <div className="muted small">다른 날 발표 {elsewhere}개도 추천됨 (이 화면은 첫날 시간표만 보여 줌)</div>}
          <ol className="reclist">
            {items.map((it) => {
              const t = talks[it.talk_id];
              return (
                <li key={it.talk_id} className="rec">
                  <div className="row">
                    <span className="time">{hhmm(t.starts_at)}</span>
                    <a className="title" href={`#/talk/${t.id}`}>{t.title}</a>
                    <StarButton id={t.id} saved={saved} setSchedule={setSchedule} />
                  </div>
                  <div className="meta">{t.roomName || `${t.room}호`} · <Speaker t={t} /> <AiMark t={t} /></div>
                  <p className="reason">
                    {it.reason_source === "ai" ? <span className="k ai">추천 이유 (AI)</span> : <span className="k">초록 기준</span>} {it.reason}
                  </p>
                  <button className="btn ghost small" onClick={() => dismiss(t.id)}>관심 없음</button>
                </li>
              );
            })}
          </ol>
          <div className="muted small">{(rec.created_at || "").replace("T", " ")} · {rec.model_id} · 자료·초록 기반 추천이며 연구 가치를 판단하지 않음</div>
        </>
      )}
      {mine?.profile && mine?.live_ai && !step && (
        <div className="muted small send">추천받기를 누르면 연구 프로필과, AI 처리를 허용한 발표 상위 5개의 제목·초록·관련 슬라이드 일부를 Google Gemini API로 보냄. 순위 계산은 이 서버에서 함.</div>
      )}
    </section>
  );
}

export default function Timetable({ conf, saved, conflictsOf, setSchedule, mine, talks, notify, refreshMine, openProfile }) {
  const tt = conf.timetable;
  return (
    <main>
      <Recommendations mine={mine} talks={talks} saved={saved} setSchedule={setSchedule}
        notify={notify} refreshMine={refreshMine} openProfile={openProfile} />
      <h1>시간표 <span className="muted small">{conf.conference.start_date}</span></h1>
      {tt.common_events?.length > 0 && (
        <section className="common">
          {tt.common_events.map((e) => (
            <span key={e.name} className="tag">{hhmm(e.starts_at)}–{hhmm(e.ends_at)} {e.name}</span>
          ))}
        </section>
      )}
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
                    <a key={t.id} className={`talk ${t.demo_label ? "realtalk" : ""}`} href={`#/talk/${t.id}`}>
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
