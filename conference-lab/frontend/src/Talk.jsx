import { useEffect, useMemo, useRef, useState } from "react";
import { api, dropPending, GIVE_UP, hhmm, keepPending, readPending, waitJob } from "./api.js";
import { AI_REASON, AiMark, aiReason, Speaker, StarButton } from "./Timetable.jsx";

// DB 시각(UTC, "YYYY-MM-DD HH:MM:SS" 또는 "…T…")을 이 기기 시간으로
const localTime = (ts) => {
  const d = new Date(`${String(ts).replace(" ", "T")}Z`);
  return Number.isNaN(d.getTime()) ? ts : d.toLocaleString("ko-KR", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false });
};

const KIND = { idea: "적용 아이디어", condition: "적용 전 확인할 조건·한계", follow_up: "작은 후속 실험" };
const FEEDBACK = [["useful", "유용함"], ["wrong_evidence", "근거 틀림"], ["irrelevant", "관련 없음"]];
const STEPS = ["① 근거 조회", "② 근거 기반 생성", "③ 인용 검증"];
// 결과가 어디서 왔는지 (backend real_analysis.source_of)
const SOURCE = { live: "실시간 생성", prepared: "미리 만든 결과", example: "예시 결과 (가상)" };

function Progress({ step, steps }) {
  return (
    <div className="info progress" role="status" aria-live="polite">
      <b>{step || "대기 중"}</b>
      {steps && <div className="steps">{steps.map((x) => <span key={x} className={x === step ? "on" : ""}>{x}</span>)}</div>}
      <div className="muted small">1–2분 걸릴 수 있음 · 다른 화면으로 가도 계속 처리됨</div>
    </div>
  );
}

// 슬라이드 이미지가 없는 (가상) 자료는 추출 텍스트 "제목 · 항목 / 항목"을 목업처럼 제목·불릿·차트로 그린다
const CHART_RE = /^[^:,]+: [\d.]+(, [^:,]+: [\d.]+)+$/;
function TextSlide({ text, n, failed }) {
  const fail = failed && <div className="fail">텍스트 추출 실패 · 요약·분석 근거로 쓰지 않음</div>;
  if (failed || !text) return <div className="slide">{fail}<h4>(텍스트 없음)</h4><span className="no">{n}</span></div>;
  const parts = text.split(" · ");
  if (n === 1) {
    return <div className="slide title-slide"><h4>{parts[0]}</h4><p>{parts.slice(1).join(" · ")}</p><span className="no">{n}</span></div>;
  }
  const ci = parts.findIndex((x) => CHART_RE.test(x));
  if (ci > 0) {
    const bars = parts[ci].split(", ").map((x) => { const [l, v] = x.split(": "); return [l, Number(v)]; });
    const max = Math.max(...bars.map((b) => b[1]));
    return (
      <div className="slide">
        <h4>{parts.slice(0, ci).join(" · ")}</h4>
        <div className="chart">{bars.map(([l, v]) => <div key={l} style={{ height: `${(v / max) * 80}%` }}><em>{v}</em><span>{l}</span></div>)}</div>
        <div className="chart-cap">{parts.slice(ci + 1).join(" · ")}</div>
        <span className="no">{n}</span>
      </div>
    );
  }
  const bullets = parts.slice(1).join(" · ").split(" / ").filter(Boolean);
  return <div className="slide"><h4>{parts[0]}</h4><ul>{bullets.map((b) => <li key={b}>{b}</li>)}</ul><span className="no">{n}</span></div>;
}

function Slide({ s, n }) {
  const [broken, setBroken] = useState(false); // 이미지를 못 읽으면 추출 텍스트로 대신 보여 준다
  if (!s) return <div className="slide empty">발표자료 없음</div>;
  if (!s.image_url) return <TextSlide text={s.text} n={n} failed={s.failed} />;
  return (
    <div className={`slide ${broken ? "" : "img-slide"}`}>
      {s.failed && <div className="fail">텍스트 추출 실패 · 요약·분석 근거로 쓰지 않음</div>}
      {!broken ? <img src={s.image_url} alt={`슬라이드 ${n}`} onError={() => setBroken(true)} />
        : <pre className="slidetext">{s.text || "(텍스트 없음)"}</pre>}
      <span className="no">{n}</span>
    </div>
  );
}

// 저장한 항목의 근거 상태 (분석 화면과 같은 말)
function StatusTag({ it }) {
  if (it.kind !== "fact") return <span className="tag">연구자 검토 필요</span>;
  return it.evidence_status === "verified" ? <span className="tag ok">인용 확인됨</span> : <span className="tag warn">근거 부족</span>;
}

export default function Talk({ me, talkId, talks, saved, setSchedule, notify, profile, base }) {
  const t = talks[talkId];
  const [d, setD] = useState(null);
  const [cur, setCur] = useState(1);
  const [tab, setTab] = useState("link");
  const [running, setRunning] = useState(false);
  const [step, setStep] = useState(null); // 실시간 분석 진행 단계
  const [sumStep, setSumStep] = useState(null); // 요약 작업 진행 단계 (null = 안 하는 중)
  const [withNotes, setWithNotes] = useState(false); // 분석할 때마다 다시 고른다 (§4.3)
  const [picked, setPicked] = useState({});
  const [drafts, setDrafts] = useState({}); // 쪽 번호 → 입력 중인 노트. 서버 응답으로 덮어쓰지 않는다
  const [memoDraft, setMemoDraft] = useState("");
  const [showAbs, setShowAbs] = useState(false);
  const noteTimers = useRef({}); // 저장 대상(슬라이드 id 또는 memo)마다 따로 기다린다
  const gone = useRef(false); // 화면을 떠나면 작업 상태 확인을 멈춘다
  const following = useRef(new Set()); // 이미 상태를 확인 중인 작업 (같은 작업을 두 번 따라가지 않게)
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
  useEffect(() => {
    reload().then((data) => {
      // 아직 보내지 못한 이 발표의 노트가 브라우저에 남아 있으면 그것을 보여 준다
      const page = Object.fromEntries((data.slides || []).map((s) => [s.id, s.page_no]));
      const pend = Object.values(readPending()).filter((p) => p.userId === me?.id && p.talkId === talkId);
      setMemoDraft(pend.find((p) => p.slideId === null)?.body ?? (data.memo || ""));
      setDrafts(Object.fromEntries(pend.filter((p) => page[p.slideId]).map((p) => [page[p.slideId], p.body])));
      // 새로고침 전에 요청한 작업이 아직 끝나지 않았으면 계속 진행 상황을 보여 준다
      if (data.jobs?.analysis) follow(data.jobs.analysis.id);
      if (data.jobs?.summary) followSummary(data.jobs.summary.id);
    }).catch((e) => notify(`불러오지 못함 · ${e.message}`));
  }, [talkId]); // eslint-disable-line react-hooks/exhaustive-deps

  const slides = d?.slides || [];
  const total = slides.length;
  const result = d?.analysis;
  const evidencePages = useMemo(() => new Set((result?.items || []).filter((i) => i.kind === "fact").flatMap((i) => i.pages)), [result]);

  if (!t) return <main><div className="info">발표를 찾을 수 없음</div></main>;
  if (!d) return <main><div className="center muted">불러오는 중…</div></main>;

  const reason = aiReason(t);
  const canAI = d.access === "ok" && !reason;
  const blocked = d.access === "denied" ? "자료 열람 권한이 없어 분석할 수 없음." : AI_REASON[reason]?.[1] || "이 발표 자료는 분석에 쓸 수 없음.";
  const noteDraft = drafts[cur] ?? d.notes?.[String(cur)] ?? "";

  // 저장 대상마다 0.5초 기다렸다 보낸다. 보내기 전에 브라우저에 보관해 두고, 저장되면 지운다 (로그인이 끊겨도 남는다)
  const saveNote = (body, slideId, page) => {
    const key = slideId ?? "memo";
    window.clearTimeout(noteTimers.current[key]);
    noteTimers.current[key] = window.setTimeout(async () => {
      keepPending(me?.id, talkId, slideId, body);
      try {
        await api("PUT", `/api/talks/${talkId}/notes`, { slide_id: slideId ?? null, body, expect_user_id: me?.id ?? null });
        dropPending(me?.id, talkId, slideId, body);
        // 다시 불러오지 않고 이 값만 반영한다 (그 사이 입력한 글을 덮지 않게)
        setD((prev) => (slideId == null ? { ...prev, memo: body } : { ...prev, notes: { ...prev.notes, [String(page)]: body } }));
      } catch (e) {
        if (e.status === 401) return; // 로그인 화면으로 간다. 보관한 노트는 다시 로그인하면 저장한다
        if (e.status === 409) { // 다른 탭에서 계정이 바뀌었다. 보관본은 원래 사용자가 다시 로그인하면 저장한다
          notify(e.message);
          window.dispatchEvent(new Event("conflab:session"));
          return;
        }
        if (GIVE_UP.includes(e.status)) {
          dropPending(me?.id, talkId, slideId, body);
          notify(`노트 저장 실패 · ${e.message}`);
        } else { // 연결 끊김·서버 오류: 이 브라우저에 남겨 두고 새로고침하거나 다시 로그인하면 보낸다
          notify(`노트를 아직 못 보냄 · 이 브라우저에 보관함 (새로고침하면 다시 보냄)`);
        }
      }
    }, 500);
  };

  // 실시간 분석 작업이 끝날 때까지 기다렸다가 결과를 다시 읽는다
  async function follow(jobId) {
    if (following.current.has(jobId)) return;
    following.current.add(jobId);
    setRunning(true);
    setStep("대기 중");
    try {
      const r = await waitJob(jobId, { onStep: setStep, cancelled: () => gone.current });
      if (r) {
        await reload();
        setPicked({});
      }
    } catch (e) {
      if (!gone.current) notify(e.status === "job" ? `분석하지 못함 · ${e.message}` : `분석 실패 · ${e.message}`);
    }
    following.current.delete(jobId);
    setStep(null);
    setRunning(false);
  }

  async function followSummary(jobId) {
    if (following.current.has(jobId)) return;
    following.current.add(jobId);
    setSumStep("대기 중");
    try {
      const r = await waitJob(jobId, { onStep: setSumStep, cancelled: () => gone.current });
      if (r) await reload();
    } catch (e) {
      if (!gone.current) notify(`요약하지 못함 · ${e.message}`);
    }
    following.current.delete(jobId);
    setSumStep(null);
  }

  const run = async () => {
    setRunning(true);
    try {
      const r = await api("POST", `/api/talks/${talkId}/analysis`, { include_notes: withNotes });
      setWithNotes(false);
      if (r.job) return follow(r.job.id); // 작업자가 처리한다
      await reload(); // 작업자가 꺼져 있으면 미리 만든 결과·예시를 바로 받는다
      setPicked({});
    } catch (e) {
      notify(e.status === 409 || e.status === 422 || e.status === 429 ? e.message : `분석 실패 · ${e.message}`);
    }
    setWithNotes(false);
    setRunning(false);
  };

  const makeSummary = async () => {
    setSumStep("대기 중");
    try {
      const r = await api("POST", `/api/talks/${talkId}/summary`);
      if (r.job) return followSummary(r.job.id);
      await reload();
    } catch (e) {
      notify(`요약하지 못함 · ${e.message}`);
    }
    setSumStep(null);
  };

  const feedback = async (itemId, label) => {
    try {
      await api("POST", `/api/analysis-items/${itemId}/feedback`, { label });
      await reload();
      notify(label === "useful" ? "유용함으로 기록" : "기록함 · 평가 데이터에 반영");
    } catch (e) {
      notify(`기록 실패 · ${e.message}`);
    }
  };

  const savePicked = async () => {
    const ids = Object.keys(picked).filter((k) => picked[k]);
    if (!ids.length) return notify("저장할 항목을 먼저 선택");
    try {
      for (const id of ids) await api("POST", `/api/analysis-items/${id}/save`);
      await reload();
      setPicked({});
      notify(`${ids.length}개 저장 · 노트 탭에서 유형·근거와 함께 볼 수 있어요`);
    } catch (e) {
      notify(`저장 실패 · ${e.message}`);
    }
  };

  const go = (n) => setCur(Math.min(Math.max(1, n), total));
  const facts = (result?.items || []).filter((i) => i.kind === "fact");
  const sugs = (result?.items || []).filter((i) => i.kind !== "fact" && i.evidence_status !== "insufficient");
  const gaps = (result?.items || []).filter((i) => i.kind !== "fact" && i.evidence_status === "insufficient");
  const pageChips = (pages, cls) => pages.map((p) => (
    <button key={p} className={`chip ${cls}`} onClick={() => go(p)}>슬라이드 {p}</button>
  ));
  const fb = (it) => (
    <div className="fb">
      {FEEDBACK.map(([v, label]) => (
        <button key={v} className={it.feedback === v ? "on" : ""} onClick={() => feedback(it.id, v)}>{label}</button>
      ))}
    </div>
  );

  return (
    <main>
      <div className="crumbs"><a href={`${base}/`}>시간표</a> › {t.roomName || `${t.room}호`} › {t.session}</div>
      <div className="talkhead">
        <div>
          <h1>{t.title}</h1>
          <div className="meta">
            <Speaker t={t} /> · {hhmm(t.starts_at)}–{hhmm(t.ends_at)} · {t.roomName || `${t.room}호`} <AiMark t={t} />
            <button className="btn ghost small" onClick={() => setShowAbs(!showAbs)}>초록 {showAbs ? "닫기" : "보기"}</button>
          </div>
          {showAbs && <p className="abstract">{t.abstract}</p>}
        </div>
        <StarButton id={t.id} saved={saved} setSchedule={setSchedule} />
      </div>

      <div className="talkgrid">
        <section className="viewer">
          {d.access === "ok" ? <Slide key={slides[cur - 1]?.id ?? 0} s={slides[cur - 1]} n={cur} /> : <div className="slide empty">{d.access === "no_material" ? "발표자료 미공개" : "자료 열람 권한 없음"}</div>}
          {total > 0 && (
            <>
              <div className="navrow">
                <button className="btn ghost" onClick={() => go(cur - 1)} disabled={cur === 1}>‹ 이전</button>
                <span>{cur} / {total}</span>
                <button className="btn ghost" onClick={() => go(cur + 1)} disabled={cur === total}>다음 ›</button>
              </div>
              <div className="thumbs">
                {slides.map((s, i) => (
                  <button key={s.id} className={`thumb ${i + 1 === cur ? "on" : ""} ${d.notes?.[String(i + 1)] ? "note" : ""} ${evidencePages.has(i + 1) ? "evid" : ""} ${s.failed ? "failed" : ""}`}
                    onClick={() => go(i + 1)} aria-label={`슬라이드 ${i + 1}`}>{s.failed ? "!" : i + 1}</button>
                ))}
              </div>
              {(evidencePages.size > 0 || Object.keys(d.notes || {}).length > 0) && (
                <div className="thumb-key">
                  {Object.keys(d.notes || {}).length > 0 && <span><i style={{ background: "var(--muted)" }} />내 노트</span>}
                  {evidencePages.size > 0 && <span><i style={{ background: "var(--fact)" }} />사실의 근거 슬라이드</span>}
                </div>
              )}
            </>
          )}
        </section>

        <section className="panel">
          <div className="tabs" role="tablist">
            {[["link", "내 연구 연결"], ["note", "노트"], ["sum", "요약"]].map(([k, label]) => (
              <button key={k} role="tab" aria-selected={tab === k} className={`${tab === k ? "on" : ""} ${k === "link" ? "core" : ""}`} onClick={() => setTab(k)}>{label}</button>
            ))}
          </div>
          <div className="pbody">

          {tab === "link" && (
            !canAI ? (
              <div className="info">{blocked}</div>
            ) : running ? (
              <Progress step={step || STEPS.join(" → ")} steps={step ? STEPS : null} />
            ) : !result ? (
              <div>
                <div className="ctx">
                  <div><b>연구 프로필</b> {profile ? `${profile.topic} · ${profile.problem}` : "(없음 — 상단 ‘연구 프로필’에서 입력)"}</div>
                  <label><input type="checkbox" checked={withNotes} onChange={(e) => setWithNotes(e.target.checked)} /> 내 슬라이드 노트도 포함 ({Object.keys(d.notes || {}).length}개) · 분석할 때마다 선택</label>
                </div>
                <button className="btn primary block" id="runA" onClick={run}>내 연구와 연결해 보기</button>
                {d.live_ai ? (
                  <div className="info small send">누르면 내 연구 프로필(주제·문제·키워드)과 이 발표의 슬라이드 텍스트{withNotes ? ", 내 노트" : ""}를 Google Gemini API로 보내 실시간으로 분석함. AI 처리를 허용한 자료만 보냄.</div>
                ) : (
                  <div className="info small">실시간 AI 작업자가 꺼져 있음 · 미리 만든 결과(실제 공개 발표)나 예시(가상 발표)를 보여 줌.</div>
                )}
                <div className="info small">사실은 근거 슬라이드와 함께, AI 제안은 따로 표시. AI는 연구의 타당성·독창성을 판정하지 않음.</div>
              </div>
            ) : (
              <div>
                {result.notice && <div className="info warn" role="note"><b>안내</b> · {result.notice}</div>}
                <div className="ctx done">
                  <span className={`tag ${result.source === "live" ? "ok" : ""}`}>{SOURCE[result.source] || result.source}</span>{" "}
                  분석 맥락 · 연구 프로필 + 슬라이드 노트 {result.included_notes ? "포함" : "제외"} · {localTime(result.created_at)} 생성 · {result.model_id}
                  <button className="link" onClick={() => setD({ ...d, analysis: null })}>다시 설정</button>
                </div>
                <h3 className="sec fact">● 발표자료에서 확인한 사실 <span className="muted small">문장마다 출처 슬라이드 · 인용 검증</span></h3>
                {facts.length === 0 && <div className="item gap">근거 부족 · 연구 프로필과 관련된 슬라이드를 찾지 못함.</div>}
                {facts.map((it) => (
                  <div key={it.id} className="item fact">
                    <input type="checkbox" aria-label="저장할 항목으로 선택" checked={!!picked[it.id]} onChange={(e) => setPicked({ ...picked, [it.id]: e.target.checked })} />
                    <div>
                      <span className={`k ${it.evidence_status === "verified" ? "ok" : "warn"}`}>사실 · {it.evidence_status === "verified" ? "인용 확인됨" : "근거 부족"}{it.saved ? " · 노트에 저장됨" : ""}</span>
                      {it.check_note && <div className="muted small">{it.check_note}</div>}
                      <p>{it.text}</p>
                      {pageChips(it.pages, "cite")}
                      {fb(it)}
                    </div>
                  </div>
                ))}
                <h3 className="sec ai">◆ AI 제안 · 연구자 검토 필요 <span className="muted small">발표자료에 없는 추론 포함</span></h3>
                {sugs.map((it) => (
                  <div key={it.id} className="item sug">
                    <input type="checkbox" aria-label="저장할 항목으로 선택" checked={!!picked[it.id]} onChange={(e) => setPicked({ ...picked, [it.id]: e.target.checked })} />
                    <div>
                      <span className="k ai">AI 제안 · {KIND[it.kind]}{it.saved ? " · 노트에 저장됨" : ""}</span>
                      <p>{it.text}</p>
                      {it.pages.length > 0 && <span className="muted small">관련 </span>}
                      {pageChips(it.pages, "rel")}
                      {fb(it)}
                    </div>
                  </div>
                ))}
                {gaps.map((g) => <div key={g.id} className="item gap"><b>근거 부족</b> · {g.text}</div>)}
                <div className="savebar">
                  <span className="muted small">AI는 연구의 타당성·독창성을 판정하지 않음 · 자동 저장 안 함</span>
                  <button className="btn primary" onClick={savePicked}>선택한 항목 저장</button>
                </div>
              </div>
            )
          )}

          {tab === "note" && (
            <div>
              {total > 0 && (
                <label>슬라이드 {cur} 노트 (자동 저장, 나만 보기)
                  <textarea id="slide-note" rows={4} value={noteDraft}
                    onChange={(e) => { setDrafts({ ...drafts, [cur]: e.target.value }); saveNote(e.target.value, slides[cur - 1]?.id, cur); }} />
                </label>
              )}
              <label>발표 전체 메모
                <textarea className="memo" rows={3} value={memoDraft} onChange={(e) => { setMemoDraft(e.target.value); saveNote(e.target.value, null); }} />
              </label>
              <h3>저장한 AI 항목</h3>
              {(d.saved_items || []).length === 0 && <div className="muted small">없음</div>}
              {(d.saved_items || []).map((it) => (
                <div key={it.id} className={`item ${it.kind === "fact" ? "fact" : "sug"}`}>
                  <div><span className="k">{it.kind === "fact" ? "사실" : `AI 제안 · ${KIND[it.kind]}`}</span> <StatusTag it={it} />
                    <p>{it.text}</p>{pageChips(it.pages, it.kind === "fact" ? "cite" : "rel")}</div>
                </div>
              ))}
            </div>
          )}

          {tab === "sum" && (
            !canAI ? <div className="info">{blocked} 자료 기반 요약도 만들지 않음.</div>
                : d.summary ? (
                  <div>
                    <div className="info small">{d.summary.note} · 문장마다 근거 슬라이드의 인용을 코드로 확인함 (의미 검사는 하지 않음) · {d.summary.model_id}</div>
                    {d.summary.sentences.map((x, i) => (
                      <div key={i} className="sumitem">{x.text} {x.evidence_status === "verified" ? pageChips(x.pages, "cite") : <span className="muted small">· 근거 부족</span>}</div>
                    ))}
                  </div>
                ) : sumStep ? (
                  <Progress step={sumStep} />
                ) : d.live_ai ? (
                  <div>
                    <div className="info">자료 기반 요약이 아직 없음.</div>
                    <button className="btn primary block" id="runS" onClick={makeSummary}>자료 기반 요약 만들기</button>
                    <div className="info small send">누르면 이 발표의 제목·초록·슬라이드 텍스트를 Google Gemini API로 보냄 (연구 프로필·노트는 보내지 않음). 요약은 발표마다 하나로, 다른 참가자도 같은 요약을 봄.</div>
                  </div>
                ) : (
                  <div className="info">자료 기반 요약이 아직 없음 · 실시간 AI 작업자가 꺼져 있어 지금은 만들 수 없음.</div>
                )
          )}
          </div>
        </section>
      </div>
    </main>
  );
}
