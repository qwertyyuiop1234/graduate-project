// 근거 보기 (D22·D38): 휴대폰은 하단 시트(75%), 데스크톱은 왼쪽 뷰어 위 띠.
// 사실 모드: 인용 강조 · 상태 줄 · [유용함][근거 틀림] · 이전/다음 근거. 참고 모드(AI 제안): 보라 점선 · '검증 안 함' · 강조·상태·근거 틀림 없음.
import { Button } from "@astryxdesign/core/Button";
import { IconButton } from "@astryxdesign/core/IconButton";
import { SegmentedControl, SegmentedControlItem } from "@astryxdesign/core/SegmentedControl";
import { ToggleButton } from "@astryxdesign/core/ToggleButton";
import { VisuallyHidden } from "@astryxdesign/core/VisuallyHidden";
import { Ico, Sheet } from "../ui/index.js";
import { FactStatus } from "./Bits.jsx";
import { checkDetail, weakReason } from "./format.js";
import { SlideFace, SourceText } from "./SlideView.jsx";

/** 시트·띠의 피드백 버튼 (줄 피드백과 같은 상태를 쓴다) */
function SheetFeedback({ it, kind, onFeedback, label }) {
  const v = it.feedback || null;
  const second = kind === "fact" ? ["wrong_evidence", "근거 틀림"] : ["irrelevant", "관련 없음"];
  return (
    <div className="talk-shfb" role="group" aria-label={label}>
      <ToggleButton className="talk-shfb-b" size="sm" label="유용함" isPressed={v === "useful"}
        onPressedChange={() => onFeedback(it, "useful")} />
      <ToggleButton className="talk-shfb-b" size="sm" label={second[1]} isPressed={v === second[0]}
        onPressedChange={() => onFeedback(it, second[0])} />
    </div>
  );
}

/** 사실 근거의 상태 줄. 아이콘과 글자를 한 줄 글로 이어 써서 좁은 폭에서도 '· 이유'가 줄 앞에 홀로 떨어지지 않게 한다 */
function StatusLine({ f }) {
  if (f.evidence_status === "verified") {
    return <p className="talk-stline talk-c-ok"><span><Ico name="check" /><b>인용 확인됨</b> · 인용 구절이 슬라이드에 있음</span></p>;
  }
  const detail = checkDetail(f);
  return (
    <>
      <p className="talk-stline talk-c-weak"><span><Ico name="weak" /><b>근거 부족</b> · {weakReason(f)}</span></p>
      {detail && <dl className="talk-checks"><dt>검사 내용 · 검증기 기록</dt><dd>{detail}</dd></dl>}
    </>
  );
}

/** 참고 모드에서 그 제안이 고른 슬라이드 사이만 오간다 ('‹ 3 · 4 ›') */
function RefNav({ pages, cur, onGo }) {
  if (pages.length < 2) return null;
  return (
    <SegmentedControl label="이 제안이 고른 슬라이드" value={String(cur)} onChange={(v) => onGo(Number(v))} size="sm">
      {pages.map((n) => <SegmentedControlItem key={n} value={String(n)} label={`슬라이드 ${n}`} />)}
    </SegmentedControl>
  );
}

/**
 * 휴대폰 근거 시트. mode:
 *  {kind:"ev", ev, i, n}  사실 근거 (ev = evidenceList 항목)
 *  {kind:"ref", item, name, page}  AI 제안 참고 슬라이드
 *  {kind:"sl", page}  요약 근거 슬라이드
 */
export function EvidenceSheet({ mode, slides, onClose, onNav, onRefGo, onOpenSlides, onFeedback }) {
  const total = slides.length;
  if (!mode) return <Sheet isOpen={false} onClose={onClose} title="근거">{null}</Sheet>;
  const s = slides[mode.page - 1] || slides[(mode.ev?.page || 1) - 1];

  if (mode.kind === "ev") {
    const { ev, i, n } = mode;
    const f = ev.item;
    const ok = f.evidence_status === "verified";
    const slide = slides[ev.page - 1];
    const claim = (
      <span className={`talk-shclaim ${ok ? "" : "is-weak"}`}>
        <FactStatus ok={ok} />
        <span className="talk-shclaim-t">{f.text}</span>
      </span>
    );
    return (
      <Sheet isOpen onClose={onClose} title={`사실 ${ev.fi + 1}의 근거 · 슬라이드 ${ev.page} / ${total}`} subtitle={claim}
        height="75dvh" className="talk-sheet">
        <SlideFace key={slide?.id} s={slide} n={ev.page} quote={ev.quote} />
        <SourceText s={slide} quote={ev.quote} />
        <StatusLine f={f} />
        <SheetFeedback it={f} kind="fact" onFeedback={onFeedback} label={`사실 ${ev.fi + 1} 평가`} />
        <div className="talk-shnav">
          <Button variant="ghost" size="sm" label="이전 근거" isDisabled={i === 0} onClick={() => onNav(i - 1)}>
            <span className="talk-pager-in"><Ico name="chevL" />이전 근거</span>
          </Button>
          <span className="talk-meta v4-tnum" aria-live="polite"><VisuallyHidden>근거 </VisuallyHidden>{i + 1} / {n}</span>
          <Button variant="ghost" size="sm" label="다음 근거" isDisabled={i >= n - 1} onClick={() => onNav(i + 1)}>
            <span className="talk-pager-in">다음 근거<Ico name="chevR" /></span>
          </Button>
        </div>
        <Button variant="secondary" width="100%" label="슬라이드·노트 탭에서 열기" onClick={() => onOpenSlides(ev.page)} />
      </Sheet>
    );
  }

  if (mode.kind === "ref") {
    const { item, page } = mode;
    const pages = item.pages || [];
    const claim = (
      <span className="talk-shclaim talk-shclaim--ai">
        <Ico name="ai" /><VisuallyHidden>AI 제안: </VisuallyHidden>
        <span className="talk-shclaim-t">{item.text}</span>
      </span>
    );
    return (
      <Sheet isOpen onClose={onClose} title={`AI 제안 참고 슬라이드 · 슬라이드 ${page} / ${total}`} subtitle={claim}
        height="75dvh" className="talk-sheet talk-sheet--ref">
        <div className="talk-refbar">
          <p className="talk-meta">검증 안 함 · AI가 관련 있다고 고른 슬라이드{pages.length > 1 ? ` ${pages.length}장` : ""}</p>
          <RefNav pages={pages} cur={page} onGo={onRefGo} />
        </div>
        <SlideFace key={s?.id} s={slides[page - 1]} n={page} />
        <SourceText s={slides[page - 1]} plain />
        <SheetFeedback it={item} kind="ai" onFeedback={onFeedback} label={`${mode.name} 평가`} />
      </Sheet>
    );
  }

  // 요약 근거 슬라이드
  const { page } = mode;
  return (
    <Sheet isOpen onClose={onClose} title={`요약 근거 · 슬라이드 ${page} / ${total}`} height="75dvh" className="talk-sheet">
      <SlideFace key={s?.id} s={slides[page - 1]} n={page} />
      <SourceText s={slides[page - 1]} plain />
      <Button variant="secondary" width="100%" label="슬라이드·노트 탭에서 열기" onClick={() => onOpenSlides(page)} />
    </Sheet>
  );
}

/**
 * 데스크톱 뷰어 위 띠: '사실 1의 근거 보는 중 · ✓ 인용 확인됨 [유용함][근거 틀림] ×'
 * 또는 '◆ AI 제안 참고 슬라이드 보는 중 · 검증 안 함 [슬라이드 3|4] [유용함][관련 없음] ×'
 */
export function EvidenceBand({ mode, onClose, onRefGo, onFeedback }) {
  if (!mode) return null;
  if (mode.kind === "ev") {
    const f = mode.ev.item;
    const ok = f.evidence_status === "verified";
    return (
      <div className={`talk-band ${ok ? "" : "is-weak"}`}>
        <p className="talk-band-t" role="status">
          <b>사실 {mode.ev.fi + 1}의 근거 보는 중</b>
          <span className="talk-sep" aria-hidden="true">·</span>
          <FactStatus ok={ok} />
          {mode.n > 1 && <span className="talk-meta v4-tnum"> · {mode.i + 1} / {mode.n}</span>}
        </p>
        <span className="talk-grow" />
        <SheetFeedback it={f} kind="fact" onFeedback={onFeedback} label={`사실 ${mode.ev.fi + 1} 평가`} />
        <IconButton variant="ghost" size="sm" label="근거 보기 닫기" icon={<Ico name="x" size={18} />} onClick={onClose} />
      </div>
    );
  }
  const it = mode.item;
  return (
    <div className="talk-band is-ref">
      <p className="talk-band-t talk-c-ai" role="status"><Ico name="ai" /><b>AI 제안 참고 슬라이드 보는 중 · 검증 안 함</b></p>
      <RefNav pages={it.pages || []} cur={mode.page} onGo={onRefGo} />
      <span className="talk-grow" />
      <SheetFeedback it={it} kind="ai" onFeedback={onFeedback} label={`${mode.name} 평가`} />
      <IconButton variant="ghost" size="sm" label="참고 슬라이드 보기 닫기" icon={<Ico name="x" size={18} />} onClick={onClose} />
    </div>
  );
}
