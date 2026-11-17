// 요약 탭 (§3.4.7, D35): 자료 기반 요약 · 문장마다 근거 칩, 근거가 없으면 '! 근거 부족'. ◆는 쓰지 않는다.
// 요약은 발표마다 하나이고 모든 참가자가 같이 본다. 프로필·노트는 보내지 않는다 (stage3.summarize).
import { Button } from "@astryxdesign/core/Button";
import { Spinner } from "@astryxdesign/core/Spinner";
import { Ico, SendLine } from "../ui/index.js";
import { Notice } from "./Bits.jsx";
import { Unavail } from "./LinkPanel.jsx";
import { stamp } from "./format.js";

const HEAD = "자료 기반 요약 · AI 생성 · 근거: 업로드 자료 + 초록만 · 실제 발언·질의응답 포함 안 함";

/**
 * @param {{p: object}} props p: {blocked, isPhone, goSlides, summary, sumStep, sumError, live, makeSummary, openSlide, goLink}
 */
export function SummaryPanel({ p }) {
  if (p.blocked) return <Unavail blocked={p.blocked} isPhone={p.isPhone} goSlides={p.goSlides} />;
  const s = p.summary;
  if (s) {
    return (
      <div className="talk-card talk-summ">
        {/* 요약이 도착하면 포커스가 여기로 온다 (누른 버튼이 사라지므로) */}
        <h2 id="talk-sum-h" className="talk-summ-h" tabIndex={-1}>{HEAD}</h2>
        {(s.model_id || s.created_at) && (
          <p className="talk-meta">{[s.model_id, s.created_at ? stamp(s.created_at, { dateOnly: true }) : null].filter(Boolean).join(" · ")}</p>
        )}
        <ol className="talk-summ-list">
          {s.sentences.map((x, i) => {
            const ok = x.evidence_status === "verified" && (x.pages || []).length > 0;
            return (
              <li key={i} className="talk-summ-i">
                <span className="talk-summ-n v4-tnum" aria-hidden="true">{i + 1}</span>
                <div className="talk-summ-b">
                  <p className="talk-body">{x.text}</p>
                  <div className="talk-chips">
                    {ok ? x.pages.map((n) => (
                      <button key={n} type="button" className="talk-evchip" aria-label={`요약 ${i + 1}번 문장 근거: 슬라이드 ${n} 보기`}
                        onClick={() => p.openSlide(n)}>
                        <Ico name="slide" />슬라이드 {n}
                      </button>
                    )) : <span className="talk-st talk-st--weak"><Ico name="weak" />근거 부족</span>}
                  </div>
                </div>
              </li>
            );
          })}
        </ol>
        <button type="button" className="talk-textlink" onClick={p.goLink}>이 발표를 내 연구와 연결해 보기<Ico name="chevR" /></button>
      </div>
    );
  }
  if (p.sumStep) {
    return (
      <div id="talk-sum-busy" className="talk-card talk-summ" role="status" tabIndex={-1}>
        <p className="talk-row talk-busy"><span aria-hidden="true"><Spinner size="sm" shade="inherit" aria-label="" /></span>요약 만드는 중 · 1분 안팎</p>
      </div>
    );
  }
  return (
    <div className="talk-run">
      <p className="talk-summ-h">{HEAD}</p>
      {p.sumError && <Notice icon="warn" tone="error" role="alert">요약하지 못함 · {p.sumError}</Notice>}
      {p.live ? (
        <div>
          <Button id="runS" variant="primary" width="100%" className="talk-bigbtn" label={p.sumError ? "다시 시도" : "자료 기반 요약 만들기"}
            onClick={p.makeSummary} aria-describedby="talk-send-sum" />
          <SendLine id="talk-send-sum" kind="summary" />
        </div>
      ) : (
        <>
          <p className="talk-body">자료 기반 요약 없음</p>
          <SendLine kind="off" />
        </>
      )}
    </div>
  );
}
