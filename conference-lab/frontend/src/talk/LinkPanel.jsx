// '내 연구 연결' 탭: 실행 전(RunPanel) → 진행 중(단계 표시) → 결과(출처 줄 · 개수 줄 · 사실 · AI 제안 · 다시 실행) (§3.4.1–3.4.3, §3.4.8)
// 사실(초록 실선 막대)과 AI 제안(보라 점선 구역)은 모양과 색이 모두 다르다 (D18·D19). 결과는 자동으로 저장하지 않는다 (D20).
import { useState } from "react";
import { Button } from "@astryxdesign/core/Button";
import { CheckboxInput } from "@astryxdesign/core/CheckboxInput";
import { Spinner } from "@astryxdesign/core/Spinner";
import { Step, Stepper } from "@astryxdesign/core/Stepper";
import { VisuallyHidden } from "@astryxdesign/core/VisuallyHidden";
import { Chip, Ico, Mark, SendLine, isReal } from "../ui/index.js";
import { EvChip, FactStatus, Feedback, Notice, PickToggle } from "./Bits.jsx";
import { SOURCE, STEPS, checkDetail, evidenceOf, scrollToEl, stamp, stepIndex, weakReason } from "./format.js";

/** 근거 자료가 없어 연결·요약을 쓸 수 없음 (D15·§3.4.8). 버튼과 SendLine 없음 */
export function Unavail({ blocked, isPhone, goSlides }) {
  return (
    <div className="talk-card talk-unavail">
      <p className="talk-unavail-h"><Ico name="na" />근거 자료 없음</p>
      <p className="talk-body">{blocked.detail}</p>
      <p className="talk-meta">{blocked.canSee ? "슬라이드 보기·노트 쓰기는 가능" : "발표 전체 메모는 쓸 수 있음"}</p>
      {isPhone && (
        <button type="button" className="talk-textlink" onClick={goSlides}>
          슬라이드·노트 보기<Ico name="chevR" />
        </button>
      )}
    </div>
  );
}

/** 진행 단계 ① 근거 조회 ② 근거 기반 생성 ③ 인용 검증 (작업자의 job.step). 단계에는 ✓를 쓰지 않는다.
 *  Astryx Step이 끝난 단계에 '완료'를 스스로 읽어 주므로, 끝난 단계의 글자 '완료'는 화면에만 보이고 낭독기에는 숨긴다 (두 번 읽지 않게) */
function Steps({ step }) {
  const i = stepIndex(step);
  const state = (k) => (i < 0 ? "대기" : k < i ? "완료" : k === i ? "진행 중" : "대기");
  return (
    <>
      <Stepper activeStep={Math.max(i, 0)} orientation="vertical" density="compact" label="분석 진행 단계">
        {STEPS.map((s, k) => (
          <Step key={s} step={k} label={s} indicator="number"
            endContent={(
              <span className={`talk-step-st ${state(k) === "진행 중" ? "is-cur" : ""}`} aria-hidden={state(k) === "완료" ? "true" : undefined}>
                {state(k) === "진행 중" && <span aria-hidden="true"><Spinner size="sm" shade="inherit" aria-label="" /></span>}
                {state(k)}
              </span>
            )} />
        ))}
      </Stepper>
      <VisuallyHidden as="p" role="status" aria-live="polite">
        {i < 0 ? "분석 대기 중" : `${i + 1}단계 ${STEPS[i]} 진행 중`}
      </VisuallyHidden>
    </>
  );
}

/** 짧은 단계 표시 (다시 실행 중) */
function MiniSteps({ step }) {
  const i = stepIndex(step);
  return (
    <ol className="talk-ministeps" aria-label="다시 실행 진행 단계">
      {STEPS.map((s, k) => (
        <li key={s} className={k === i ? "is-cur" : k < i ? "is-done" : ""}>
          <span className="talk-ministeps-n" aria-hidden="true">{k + 1}</span>{s}
          <VisuallyHidden>{k < i ? " 완료" : k === i ? " 진행 중" : " 대기"}</VisuallyHidden>
        </li>
      ))}
    </ol>
  );
}

/** 프로필 카드: 연구 주제 / 지금 푸는 문제 + [수정] */
function ProfileCard({ profile, openProfile }) {
  return (
    <div className="talk-card talk-pcard">
      <div className="talk-pcard-h">
        <h3 className="talk-row">내 연구 프로필</h3>
        <Button size="sm" variant="ghost" label="연구 프로필 수정" onClick={openProfile}>수정</Button>
      </div>
      <dl className="talk-pcard-dl">
        <dt>연구 주제</dt><dd>{profile.topic || "—"}</dd>
        <dt>지금 푸는 문제</dt><dd>{profile.problem || "—"}</dd>
      </dl>
    </div>
  );
}

function NoProfile({ openProfile }) {
  return (
    <Notice action={<Button size="sm" variant="secondary" label="프로필 입력" onClick={openProfile} />}>
      연구 프로필 없음 · 연결하려면 먼저 입력함
    </Notice>
  );
}

/** '내 노트도 함께 보냄 (슬라이드 노트 1 · 발표 메모 1)'. 기본 꺼짐, 실행할 때마다 다시 고른다 (AGENTS §11) */
function NotesCheck({ notes, withNotes, setWithNotes }) {
  if (!notes.total) return <p className="talk-meta">노트 없음</p>;
  return (
    <CheckboxInput label={`내 노트도 함께 보냄 (슬라이드 노트 ${notes.slide} · 발표 메모 ${notes.memo})`}
      value={withNotes} onChange={(v) => setWithNotes(v)} />
  );
}

/** 실행 전 (RunPanel) */
function RunPanel({ p }) {
  const off = !p.live;
  return (
    <div className="talk-run">
      <p className="talk-body">이 발표를 내 연구에 적용할 수 있는지 근거 슬라이드와 함께 검토함</p>
      {p.profile ? <ProfileCard profile={p.profile} openProfile={p.openProfile} /> : <NoProfile openProfile={p.openProfile} />}
      {off ? (
        <>
          <SendLine kind="off" />
          <Button id="runA" variant="secondary" width="100%" className="talk-bigbtn"
            label={isReal(p.t) ? "미리 만든 결과 보기" : "예시 결과 보기 (가상)"} onClick={p.run} />
        </>
      ) : (
        <>
          <NotesCheck notes={p.notes} withNotes={p.withNotes} setWithNotes={p.setWithNotes} />
          <div>
            <Button id="runA" variant="primary" width="100%" className="talk-bigbtn" label="내 연구와 연결해 보기"
              isDisabled={!p.profile} onClick={p.run} aria-describedby="talk-send-run" />
            <SendLine id="talk-send-run" kind="link" total={p.counts.total} failed={p.counts.unsent}
              notes={p.withNotes && p.notes.total ? p.notes : null} />
          </div>
        </>
      )}
      <p className="talk-meta">결과: 사실(근거 슬라이드)과 AI 제안을 나눠 보여 줌{off ? "" : " · 1–2분"} · 내 연구에 자동 저장 안 함</p>
    </div>
  );
}

/** 진행 중 (결과가 아직 없을 때) */
function Running({ step }) {
  return (
    <div className="talk-card talk-running">
      <h2 id="talk-run-h" className="talk-h2" tabIndex={-1}>분석 중 · 1–2분 걸림</h2>
      <Steps step={step} />
      <p className="talk-meta">다른 화면으로 가도 계속함 · 돌아오면 결과를 보여 줌</p>
    </div>
  );
}

/** 첫 실행 실패 */
function Failed({ p }) {
  return (
    <div className="talk-run">
      <Notice icon="warn" tone="error" role="alert">분석 실패 · 다시 시도</Notice>
      {p.runError && <p className="talk-meta">이유: {p.runError}</p>}
      <div>
        <Button id="runA" variant="primary" width="100%" className="talk-bigbtn" label="다시 시도" onClick={p.run}
          aria-describedby="talk-send-retry" />
        {p.live ? <SendLine id="talk-send-retry" kind="link" total={p.counts.total} failed={p.counts.unsent} />
          : <SendLine id="talk-send-retry" kind="off" />}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- 결과

/** '이 결과: [10:54 실시간 생성] · model · 프로필 + 노트' (D23 출처 줄 하나) */
function Prov({ p, a }) {
  let chip;
  let rest;
  if (a.source === "live") {
    chip = `${stamp(a.created_at)} ${SOURCE.live}`;
    rest = [a.model_id, a.included_notes ? "프로필 + 노트" : "프로필 · 노트 안 씀"];
  } else if (a.source === "prepared") {
    chip = SOURCE.prepared;
    // 미리 만든 결과는 누를 때 복사해 저장하므로 created_at은 만든 날이 아니다. 날짜는 쓰지 않는다
    rest = [isReal(p.t) ? "실제 파이프라인 결과" : null, a.model_id, "노트 안 씀"];
  } else {
    chip = SOURCE.example;
    rest = ["노트 안 씀"];
  }
  return (
    <p id="talk-prov" className="talk-prov" tabIndex={-1}>
      <span className="talk-prov-l">이 결과:</span> <Chip className="v4-chip--line">{chip}</Chip>
      {rest.filter(Boolean).map((x) => <span key={x}> · {x}</span>)}
    </p>
  );
}

/** '사실 3 › (✓ 인용 확인됨 2 · ! 근거 부족 1) · AI 제안 5 › · 내 연구에 자동 저장 안 함' */
function Glance({ p, split, savedCount }) {
  const { facts, ai, ok, weak } = split;
  const jump = (id) => scrollToEl(document.getElementById(id));
  return (
    <p className="talk-glance">
      <button type="button" className="talk-jump" onClick={() => jump("talk-facts-h")} aria-label={`사실 ${facts.length}개로 이동`}>
        사실 {facts.length}<Ico name="chevR" />
      </button>
      {facts.length > 0 && (
        <span className="talk-glance-sub">
          {" ("}
          {ok > 0 && <span className="talk-c-ok"><Ico name="check" />인용 확인됨 {ok}</span>}
          {ok > 0 && weak > 0 && " · "}
          {weak > 0 && <span className="talk-c-weak"><Ico name="weak" />근거 부족 {weak}</span>}
          {")"}
        </span>
      )}
      {" · "}
      <button type="button" className="talk-jump" onClick={() => jump("talk-ai-h")} aria-label={`AI 제안 ${ai.length}개로 이동`}>
        AI 제안 {ai.length}<Ico name="chevR" />
      </button>
      <span className="v4-nw"> · 내 연구에 자동 저장 안 함</span>
      {savedCount > 0 && (
        <span className="v4-nw">
          {" · "}
          <a id="talk-savedlink" className="talk-jump" href={`${p.base}/research`} aria-label={`내 연구에 저장함 ${savedCount}개, 내 연구에서 보기`}>
            저장함 {savedCount}<Ico name="chevR" />
          </a>
        </span>
      )}
    </p>
  );
}

/** 사실 한 줄 (D18): 상태 → (근거 부족 이유) → 주장 → 인용 → 근거 칩 · 검사 내용 · 피드백 */
function FactRow({ p, f, fi }) {
  const ok = f.evidence_status === "verified";
  const ev = evidenceOf(f);
  const quotes = ev.filter((e) => e.quote);
  const [qOpen, setQOpen] = useState(false);
  const [moreOpen, setMoreOpen] = useState(false);
  const [ckOpen, setCkOpen] = useState(false);
  const detail = ok ? null : checkDetail(f);
  const viewing = p.viewingEv && p.viewingEv.item.id === f.id;
  const shown = moreOpen ? quotes : quotes.slice(0, 1);
  const long = shown.some((q) => q.quote.length > 64);
  const name = `사실 ${fi + 1}`;
  return (
    <article className={`talk-fact ${ok ? "" : "is-weak"} ${viewing ? "is-viewing" : ""}`} aria-labelledby={`talk-fc-${f.id}`}>
      <div className="talk-fact-top">
        <FactStatus ok={ok} />
        {viewing && <Chip>보는 중</Chip>}
        <span className="talk-grow" />
        <PickToggle it={f} picked={p.picks.has(f.id)} onToggle={p.onPick} />
      </div>
      {!ok && <p className="talk-fact-reason">{weakReason(f)}</p>}
      <p id={`talk-fc-${f.id}`} className={ok ? "talk-fact-claim" : "talk-fact-claim is-weak"}>
        <VisuallyHidden>{name}: </VisuallyHidden>{f.text}
      </p>
      {shown.map((q, i) => (
        <blockquote key={i} className={`talk-quote ${long && !qOpen ? "is-clamped" : ""}`}>“{q.quote}”</blockquote>
      ))}
      {(long || quotes.length > 1) && (
        <div className="talk-fact-more">
          {long && (
            <button type="button" className="talk-tbtn" aria-expanded={qOpen} onClick={() => setQOpen(!qOpen)}>
              전체 인용<Ico name={qOpen ? "chevU" : "chevD"} />
            </button>
          )}
          {quotes.length > 1 && (
            <button type="button" className="talk-tbtn" aria-expanded={moreOpen} onClick={() => setMoreOpen(!moreOpen)}>
              인용 {quotes.length - 1}개 더<Ico name={moreOpen ? "chevU" : "chevD"} />
            </button>
          )}
        </div>
      )}
      <div className="talk-fact-foot">
        <span className="talk-chips">
          {ev.map((e, qi) => (
            <EvChip key={`${e.page}-${qi}`} page={e.page} name={name}
              current={viewing && p.viewingEv.qi === qi} onOpen={() => p.openEv(`${f.id}.${qi}`)} />
          ))}
        </span>
        {detail && (
          <button type="button" className="talk-tbtn" aria-expanded={ckOpen} aria-controls={`talk-ck-${f.id}`}
            aria-label={`검사 내용: ${name}`} onClick={() => setCkOpen(!ckOpen)}>
            검사 내용<Ico name={ckOpen ? "chevU" : "chevD"} />
          </button>
        )}
        <span className="talk-grow" />
        <Feedback it={f} kind="fact" name={name} onFeedback={p.onFeedback} />
      </div>
      {detail && ckOpen && (
        <dl id={`talk-ck-${f.id}`} className="talk-checks">
          <dt>검증기 기록</dt><dd>{detail}</dd>
        </dl>
      )}
    </article>
  );
}

function Facts({ p, split }) {
  return (
    <section className="talk-card talk-facts" aria-labelledby="talk-facts-h">
      <h2 id="talk-facts-h" className="talk-h2" tabIndex={-1}>발표자료에서 찾은 사실 · 인용 검증 결과</h2>
      {split.facts.length ? split.facts.map((f, fi) => <FactRow key={f.id} p={p} f={f} fi={fi} />)
        : <p className="talk-empty">이 결과에는 발표자료에서 찾은 사실 없음 · AI 제안만 있음</p>}
    </section>
  );
}

/** AI 제안 한 줄 (D19): ◆ 본문 + 담기, 아래에 '참고 슬라이드 3 · 4 ›'(있을 때만) + 피드백 */
function SugRow({ p, it, name }) {
  const pages = it.pages || [];
  const viewing = p.viewingRef === it.id;
  return (
    <li className={`talk-sug ${viewing ? "is-viewing" : ""}`}>
      <div className="talk-sug-t">
        <Ico name="ai" className="talk-sug-ic" />
        <p className="talk-sug-x">
          <VisuallyHidden>{name}: </VisuallyHidden>
          {it.evidence_status === "insufficient" && <Mark icon="weak" tone="weak">근거 부족</Mark>}{" "}
          {it.text}
        </p>
        <PickToggle it={it} picked={p.picks.has(it.id)} onToggle={p.onPick} />
      </div>
      <div className="talk-sug-foot">
        {pages.length > 0 && (
          <button type="button" className="talk-reflink" aria-current={viewing ? "true" : undefined}
            aria-label={`AI 제안 참고 슬라이드 ${pages.join(", ")} 보기 (검증 안 함): ${name}`}
            onClick={() => p.openRef(it.id, pages[0])}>
            참고 슬라이드 {pages.join(" · ")}<Ico name="chevR" />
          </button>
        )}
        <span className="talk-grow" />
        <Feedback it={it} kind="ai" name={name} onFeedback={p.onFeedback} />
      </div>
    </li>
  );
}

function AIRegion({ p, split }) {
  return (
    <section className="talk-ai" aria-labelledby="talk-ai-h">
      <h2 id="talk-ai-h" className="talk-ai-h" tabIndex={-1}><Ico name="ai" />AI 제안 · 연구자 검토 필요</h2>
      <p className="talk-ai-note">발표자료에 없는 추론 포함 · AI는 연구의 타당성·독창성을 판정하지 않음</p>
      {split.groups.length === 0 && <p className="talk-empty">이 결과에는 AI 제안 없음</p>}
      {split.groups.map((g) => (
        <div key={g.key} className="talk-ai-g">
          <h3 className="talk-ai-sub">{g.name} {g.items.length}</h3>
          <ul className="talk-sugs">
            {g.items.map((it, i) => <SugRow key={it.id} p={p} it={it} name={`${g.name} ${i + 1}`} />)}
          </ul>
        </div>
      ))}
    </section>
  );
}

/** 다른 설정으로 다시 실행 [다시 실행 ▾] → RunPanel이 그 자리에 펼쳐짐 (D23). 노트는 꺼짐으로 초기화 */
function Rerun({ p }) {
  const open = p.rerunOpen;
  return (
    <section id="talk-rerun" className="talk-card talk-rerun" aria-labelledby="talk-rerun-h">
      <div className="talk-rerun-h">
        <h2 id="talk-rerun-h" className="talk-row" tabIndex={-1}>{open ? "다시 실행" : "다른 설정으로 다시 실행"}</h2>
        <Button size="sm" variant={open ? "ghost" : "secondary"} label={open ? "다시 실행 설정 접기" : "다시 실행 설정 열기"}
          aria-expanded={open} aria-controls="talk-rerun-body" onClick={() => p.setRerunOpen(!open)}>
          <span className="talk-pager-in">{open ? "접기" : "다시 실행"}<Ico name={open ? "chevU" : "chevD"} /></span>
        </Button>
      </div>
      {open && (
        <div id="talk-rerun-body" className="talk-rerun-b">
          {p.pickCount > 0 && (
            <Notice icon="info" action={<Button size="sm" variant="secondary" label="저장" isLoading={p.saving} onClick={p.savePicks} />}>
              담은 {p.pickCount}개는 새 결과가 나오면 사라짐 · 먼저 저장
            </Notice>
          )}
          {p.profile ? (
            <p className="talk-rr-prof">
              <span className="talk-meta v4-nw">내 연구 프로필:</span>
              <span className="v4-trunc">{p.profile.topic} / {p.profile.problem}</span>
              <span className="talk-noshrink"><Button size="sm" variant="ghost" label="연구 프로필 수정" onClick={p.openProfile}>수정</Button></span>
            </p>
          ) : (p.live && <NoProfile openProfile={p.openProfile} />)}
          {p.live ? (
            <>
              <NotesCheck notes={p.notes} withNotes={p.withNotes} setWithNotes={p.setWithNotes} />
              <div>
                <Button id="runA" variant="primary" width="100%" className="talk-bigbtn" label="다시 실행" isDisabled={!p.profile}
                  onClick={p.run} aria-describedby="talk-send-rr" />
                <SendLine id="talk-send-rr" kind="link" total={p.counts.total} failed={p.counts.unsent}
                  notes={p.withNotes && p.notes.total ? p.notes : null} />
              </div>
            </>
          ) : <SendLine kind="off" />}
          <p className="talk-meta">새 결과가 나올 때까지 지금 결과를 그대로 둠</p>
        </div>
      )}
    </section>
  );
}

function Result({ p }) {
  const a = p.result;
  const split = p.split;
  const changed = a.notice && a.source === "live";
  return (
    <div className="talk-result">
      <Prov p={p} a={a} />
      {p.running && (
        <div className="talk-rerunning">
          <p className="talk-meta"><span aria-hidden="true"><Spinner size="sm" shade="inherit" aria-label="" /></span>다시 실행 중 · 새 결과가 나올 때까지 이전 결과를 보여 줌</p>
          <MiniSteps step={p.step} />
          <VisuallyHidden as="p" role="status" aria-live="polite">
            {stepIndex(p.step) < 0 ? "다시 실행 대기 중" : `다시 실행 ${stepIndex(p.step) + 1}단계 ${STEPS[stepIndex(p.step)]} 진행 중`}
          </VisuallyHidden>
        </div>
      )}
      {a.notice && (
        <Notice icon="info" action={p.live && !p.running ? (
          <button type="button" className="talk-tbtn" onClick={p.openRerunSetup}>다시 실행 설정<Ico name="arrowD" /></button>
        ) : null}>
          {changed ? "결과를 만든 뒤 프로필이 바뀜 · 다시 실행하면 지금 프로필로 만듦" : a.notice}
        </Notice>
      )}
      {p.runError && !p.running && (
        <Notice icon="warn" tone="error" role="alert">다시 실행 실패 · 이전 결과는 그대로 둠{p.runError ? ` · ${p.runError}` : ""}</Notice>
      )}
      {a.items.length === 0 ? (
        <p className="talk-card talk-empty">
          {a.source === "example" ? "이 발표에는 준비된 예시 결과 없음 · 실시간 분석이 켜져 있을 때 다시 실행함" : "결과 항목 없음"}
        </p>
      ) : (
        <>
          <Glance p={p} split={split} savedCount={p.savedCount} />
          <Facts p={p} split={split} />
          <AIRegion p={p} split={split} />
        </>
      )}
      {!p.running && <Rerun p={p} />}
    </div>
  );
}

/**
 * '내 연구 연결' 탭 내용.
 * @param {{p: object}} props p = Talk.jsx가 만든 화면 상태·동작 묶음
 */
export function LinkPanel({ p }) {
  if (p.blocked) return <Unavail blocked={p.blocked} isPhone={p.isPhone} goSlides={p.goSlides} />;
  if (p.result) return <Result p={p} />;
  if (p.running) return <Running step={p.step} />;
  if (!p.live && isReal(p.t) && !p.d.has_prepared_analysis) {
    return <Notice icon="na">미리 만든 분석 결과가 없습니다. 실시간 AI가 켜지면 분석할 수 있습니다.</Notice>;
  }
  if (p.runError) return <Failed p={p} />;
  return <RunPanel p={p} />;
}
