// 내 연구와 가까운 발표 (추천, 명세 §3.2 · D8 · D9 · D34 · D41). 홈(휴대폰 3개 · 데스크톱 5개)과 시간표 추천 패널이 같이 쓴다.
//
// - 추천은 실시간 작업자가 만든다: POST /api/conferences/<slug>/recommendations → 작업(job) → waitJob으로 단계 표시 → /mine 다시 읽기.
//   새로고침 전에 요청한 작업이 아직 처리 중이면(mine.jobs.recommend) 이어서 보여 준다.
// - 버튼 바로 아래 SendLine(kind="rec")이 Google Gemini API로 가는 내용을 그대로 적는다
//   (prototype/conflab/live.py do_recommend: 연구 프로필 + 상위 5개 중 AI 처리 허용 발표의 제목·초록·관련 슬라이드 최대 3쪽).
// - 작업자가 꺼져 있으면(mine.live_ai=false) 저장된 추천만 보여 주고 버튼과 SendLine은 숨긴다.
// - '관심 없음'(D9): 바로 숨기고 토스트 [되돌리기]를 준다. 서버에는 되돌리기 API가 없으므로
//   되돌리기 시간이 지난 뒤(또는 화면을 닫을 때) 기록한다 (POST /api/recommendations/<id>/dismiss, 평가 데이터로 남음).
// 스타일은 home.css의 home-rec* 클래스 (이 컴포넌트를 쓰는 화면 어디서나 같은 모양).
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { Button } from "@astryxdesign/core/Button";
import { api, waitJob } from "./api.js";
import { hhmm, isEnded } from "./now.js";
import { Ico, Mark, RealBadge, SendLine, StarButton, availability, isReal, roomLabel, talkAria } from "./ui/index.js";
import "./home.css";

// ---------------------------------------------------------------- '관심 없음' 되돌리기 대기 (모든 추천 목록이 같이 본다)

const UNDO_MS = 9000; // 되돌리기 버튼이 있는 토스트(8초)보다 조금 길게
const pending = new Map(); // talk_id → {timer, send}
let hiddenSnap = new Set();
const listeners = new Set();

function changed() {
  hiddenSnap = new Set(pending.keys());
  listeners.forEach((l) => l());
}
function subscribe(l) {
  listeners.add(l);
  return () => listeners.delete(l);
}
/** 되돌리기를 기다리는 동안 숨긴 추천 발표 id 집합 */
export function useHiddenRecs() {
  return useSyncExternalStore(subscribe, () => hiddenSnap, () => hiddenSnap);
}

// 탭을 닫거나 다른 사이트로 가면 기다리던 기록을 바로 보낸다 (keepalive: 페이지가 닫혀도 요청은 끝까지 감)
if (typeof window !== "undefined") {
  window.addEventListener("pagehide", () => {
    for (const [id, p] of pending) {
      window.clearTimeout(p.timer);
      try {
        fetch(`/api/recommendations/${id}/dismiss`, { method: "POST", credentials: "same-origin", keepalive: true });
      } catch { /* 보내지 못하면 기록하지 않는다 */ }
    }
    pending.clear();
  });
}

/**
 * '관심 없음': 목록에서 바로 빼고 [되돌리기] 토스트. 되돌리지 않으면 UNDO_MS 뒤 서버에 기록하고 /mine을 다시 읽는다.
 * @param {object} ctx 화면 ctx (notify, refreshMine)
 * @param {object} talk ctx.talks의 발표
 */
export function dismissRecommendation(ctx, talk) {
  const id = talk.id;
  if (pending.has(id)) return;
  const send = async () => {
    try {
      await api("POST", `/api/recommendations/${id}/dismiss`);
      await ctx.refreshMine();
    } catch (e) {
      ctx.notify(`기록하지 못함 · ${e.message}`, "error");
    }
    pending.delete(id); // /mine을 다시 읽은 뒤에 풀어야 깜빡이지 않는다
    changed();
  };
  const timer = window.setTimeout(send, UNDO_MS);
  pending.set(id, { timer, send });
  changed();
  ctx.notify("추천에서 뺌 · 관심 없음으로 기록함", undefined, {
    id: `rec-dismiss-${id}`,
    undo: () => {
      const p = pending.get(id);
      if (!p) return;
      window.clearTimeout(p.timer);
      pending.delete(id);
      changed();
    },
  });
}

// ---------------------------------------------------------------- 추천 상태와 요청

/**
 * 추천 데이터와 요청 상태.
 * @returns {{rec: object|null, items: object[], remaining: object[], elsewhere: number, step: string|null,
 *   live: boolean, hasProfile: boolean, ask: () => Promise<void>, canAsk: boolean}}
 *   items: 첫날 시간표에 있는 추천 (순위 순, {talk_id, rank, reason, reason_source, ai, talk, ended})
 */
export function useRecommendations(ctx) {
  const { mine, talks, slug, refreshMine, notify, clock } = ctx;
  const rec = mine?.recommendations || null;
  const pendingJob = mine?.jobs?.recommend || null;
  const hidden = useHiddenRecs();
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
      const r = await waitJob(jobId, { onStep: (s) => { if (!gone.current) setStep(s); }, cancelled: () => gone.current });
      if (r && !gone.current) {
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
  };
  // 새로고침 전에 요청한 추천이 아직 처리 중이면 이어서 보여 준다
  useEffect(() => {
    if (pendingJob && !step) follow(pendingJob.id);
  }, [pendingJob?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const ask = async () => {
    setStep("대기 중");
    try {
      const r = await api("POST", `/api/conferences/${slug}/recommendations`);
      await follow(r.job.id);
    } catch (e) {
      notify(`추천하지 못함 · ${e.message}`, "error");
      setStep(null);
      if (e.status === 503 || e.status === 422) await refreshMine(); // 작업자가 꺼졌거나 프로필이 없어짐: 화면 상태를 맞춘다
    }
  };

  const all = (rec?.items || []).filter((it) => !hidden.has(it.talk_id));
  const items = all.filter((it) => talks[it.talk_id])
    .map((it) => ({ ...it, ai: it.reason_source === "ai", talk: talks[it.talk_id], ended: isEnded(talks[it.talk_id], clock) }))
    .sort((a, b) => a.rank - b.rank);
  const live = !!mine?.live_ai;
  const hasProfile = !!mine?.profile;
  return {
    rec, items, remaining: items.filter((it) => !it.ended), elsewhere: all.length - items.length, step, live, hasProfile,
    ask, canAsk: hasProfile && live && !step,
  };
}

// ---------------------------------------------------------------- 조각

/** 줄 표시 '◆ 추천 n'(AI 이유, 보라) / '추천 n · 초록 기준'(ink-2) (D34) */
export function RecMark({ r }) {
  if (!r) return null;
  return r.ai ? <Mark icon="ai" tone="ai">추천 {r.rank}</Mark> : <Mark tone="muted">추천 {r.rank} · 초록 기준</Mark>;
}

/** 'HH:MM 프로필 기준' (오늘이 아니면 'M.D HH:MM'). DB 시각은 UTC */
function madeAt(ts) {
  const d = new Date(`${String(ts || "").replace(" ", "T")}Z`);
  if (Number.isNaN(d.getTime())) return "";
  const p2 = (x) => String(x).padStart(2, "0");
  const t = `${p2(d.getHours())}:${p2(d.getMinutes())}`;
  return d.toDateString() === new Date().toDateString() ? t : `${d.getMonth() + 1}.${d.getDate()} ${t}`;
}

/**
 * 요청 버튼 · SendLine · 상태 줄 (프로필 없음 / 작업자 꺼짐 / 아직 없음 / 프로필이 바뀜 / 만드는 중).
 * @param {object} props
 * @param {object} props.r useRecommendations() 값
 * @param {object} props.ctx 화면 ctx
 * @param {string} props.idp id 접두사 (같은 화면에 두 번 그릴 때 겹치지 않게)
 * @param {boolean} [props.row] 데스크톱: 버튼과 SendLine을 한 줄로
 */
export function RecTools({ r, ctx, idp, row = false }) {
  const sendId = `${idp}-send`;
  let body;
  if (!r.hasProfile) {
    body = (
      <>
        <p className="home-rec-note">프로필을 입력하면 추천받을 수 있음</p>
        <Button label="프로필 입력" size="sm" onClick={ctx.openProfile} />
      </>
    );
  } else if (!r.live && !r.step) {
    body = (
      <p className="home-rec-note">
        <Ico name="na" />
        <span>{r.rec ? "실시간 추천 꺼짐 · 저장된 추천을 보여 줌" : "아직 추천 없음 · 실시간 추천 꺼짐"}</span>
      </p>
    );
  } else {
    body = (
      <>
        {!r.step && r.rec?.stale && <p className="home-rec-note home-rec-note--ink"><Ico name="info" /><span>추천을 만든 뒤 프로필이 바뀜</span></p>}
        {!r.step && !r.rec && <p className="home-rec-note">아직 추천 없음</p>}
        <div className={row ? "home-rec-act home-rec-act--row" : "home-rec-act"}>
          <Button label={r.step ? "추천 만드는 중" : r.rec ? "다시 추천받기" : "추천받기"} size="sm" isLoading={!!r.step}
            onClick={() => { if (r.canAsk) void r.ask(); }} aria-describedby={sendId} className="home-rec-btn" />
          <SendLine kind="rec" id={sendId} className="home-rec-send" />
        </div>
      </>
    );
  }
  return (
    <div className="home-rec-tools">
      {body}
      {/* 진행 단계 (role=status: 바뀔 때마다 읽어 줌) */}
      <p className="home-rec-status" role="status" aria-live="polite">
        {!r.step ? "" : r.step === "대기 중" ? "추천 대기 중 · 1–2분 걸릴 수 있음"
          : `추천 만드는 중 · ${r.step} 중 · 1–2분 걸릴 수 있음`}
      </p>
    </div>
  );
}

/**
 * 추천 한 줄 (RecRow): 제목(줄 전체 링크) · 시각·호실·실제 공개·가용성 · ★ · 이유 줄 + '관심 없음'.
 * @param {object} props
 * @param {object} props.it useRecommendations().items 항목
 * @param {object} props.ctx 화면 ctx
 * @param {boolean} [props.ranked] 데스크톱: 순위 번호를 앞에, 제목 1줄
 */
export function RecRow({ it, ctx, ranked = false }) {
  const t = it.talk;
  const av = availability(t);
  const meta = [
    <span key="tm" className="v4-tnum">{hhmm(t.starts_at)}{it.ended ? " 끝남" : ""}</span>,
    <span key="rm">{roomLabel(t)}</span>,
    isReal(t) && <RealBadge key="real" />,
    av && <Mark key="av" icon="na" tone="muted">{av.short}</Mark>,
  ].filter(Boolean);
  return (
    <li className={`home-rec ${ranked ? "home-rec--ranked" : ""}`}>
      {ranked && <span className="home-rec-rank v4-t-room" aria-hidden="true">{it.rank}</span>}
      <div className="home-rec-main">
        <a className="home-rec-ttl" href={`${ctx.base}/talk/${t.id}`} aria-label={talkAria(t, ctx, { ended: it.ended })}>{t.title}</a>
        <span className="home-rec-meta v4-t-meta" aria-hidden="true">
          {meta.map((m, i) => <span key={i} className="home-rec-mi">{i > 0 && <span className="home-sep">·</span>}{m}</span>)}
        </span>
      </div>
      <StarButton talk={t} className="home-rec-star" />
      <div className="home-rec-why">
        <p>
          {it.ai
            ? <span className="home-rec-ai"><Ico name="ai" />AI 이유</span>
            : <span className="home-rec-abs">추천 이유 · 초록 기준:</span>}{" "}
          {it.reason}
        </p>
        <Button variant="ghost" size="sm" label="관심 없음" aria-label={`관심 없음: ${t.title}`} className="home-rec-no"
          onClick={() => dismissRecommendation(ctx, t)} />
      </div>
    </li>
  );
}

/**
 * 추천 구역.
 * @param {object} props
 * @param {object} props.ctx 화면 ctx (App이 주는 props 전부)
 * @param {"phone"|"desk"} [props.variant="phone"] phone: 아직 끝나지 않은 추천 3개 + 'n개 모두 보기 ›'(D8). desk: 순위대로 전부, 이유 포함
 * @param {string} [props.idp="rec"] id 접두사
 * @param {number} [props.limit] phone에서 보여 줄 개수 (기본 3)
 * @param {string} [props.className]
 */
export default function Recs({ ctx, variant = "phone", idp = "rec", limit = 3, className = "" }) {
  const r = useRecommendations(ctx);
  const hid = `${idp}-h`;
  const during = ctx.phase?.phase === "during";
  const desk = variant === "desk";
  // 휴대폰: 학회 중에는 아직 끝나지 않은 추천만 (D8). 학회 전·끝난 뒤에는 순위대로
  const pool = desk ? r.items : during ? r.remaining : r.items;
  const shown = desk ? pool : pool.slice(0, limit);
  const countText = !r.hasProfile || !r.rec ? null : desk ? null : during ? `남은 발표 ${r.remaining.length}` : `추천 ${r.items.length}`;
  const moreHref = `${ctx.base}/timetable?filter=rec&past=open`;

  return (
    <section className={`home-recs ${desk ? "home-recs--desk" : ""} ${className}`} aria-labelledby={hid}>
      <div className="home-recs-head">
        <h2 id={hid} className="v4-t-section">내 연구와 가까운 발표{desk && r.hasProfile && r.rec ? ` ${r.items.length}` : ""}</h2>
        {countText && <span className="v4-t-meta v4-ink2">{countText}</span>}
        {desk && r.hasProfile && r.rec?.created_at && <span className="v4-t-meta v4-ink2">{madeAt(r.rec.created_at)} 프로필 기준</span>}
      </div>
      <RecTools r={r} ctx={ctx} idp={idp} row={desk} />
      {r.hasProfile && r.rec && (
        <>
          {r.items.length === 0 && r.elsewhere === 0 && <p className="home-rec-note">추천한 발표를 모두 관심 없음으로 뺌</p>}
          {!desk && during && r.items.length > 0 && r.remaining.length === 0 && <p className="home-rec-note">남은 추천 발표 없음 · 끝난 추천은 시간표에서 볼 수 있음</p>}
          {shown.length > 0 && (
            <ol className="home-rec-list" aria-label="추천 발표">
              {shown.map((it) => <RecRow key={it.talk_id} it={it} ctx={ctx} ranked={desk} />)}
            </ol>
          )}
          {r.elsewhere > 0 && <p className="home-rec-note">다른 날 발표 {r.elsewhere}개도 추천됨 · 이 화면은 첫날 시간표만 보여 줌</p>}
          {!desk && r.items.length > 0 && (
            <a className="home-more" href={moreHref}>{r.items.length}개 모두 보기<Ico name="chevR" /></a>
          )}
        </>
      )}
    </section>
  );
}
