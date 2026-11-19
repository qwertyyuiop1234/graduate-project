// 슬라이드 보기 조각: 16:9 슬라이드 · 원문 텍스트(인용 강조) · 이전/다음 · 썸네일 줄과 범례 (§3.4.6, D22)
import { useEffect, useRef, useState } from "react";
import { Button } from "@astryxdesign/core/Button";
import { Ico } from "../ui/index.js";
import { findQuote } from "./format.js";

// 이미지가 없는 (가상) 자료는 추출 텍스트 "제목 · 항목 / 항목"을 제목·불릿·막대그림으로 그린다 (seed의 MAIN_SLIDES 형식)
const CHART_RE = /^[^:,]+: [\d.]+(, [^:,]+: [\d.]+)+$/;

/** quote가 이 조각을 덮거나 조각이 quote를 담으면 강조 (텍스트 슬라이드용) */
const covers = (quote, part) => !!quote && !!part && (quote.includes(part.trim()) || part.includes(quote));

function Hl({ on, children }) {
  return on ? <mark className="talk-hl">{children}</mark> : children;
}

function TextSlide({ text, n, quote }) {
  if (!text) return <div className="talk-slide"><p className="talk-slide-ttl v4-ink2">(텍스트 없음)</p><span className="talk-slide-no">{n}</span></div>;
  // 실제 자료처럼 줄바꿈이 있는 텍스트: 첫 줄을 제목으로, 나머지를 본문으로
  if (/\n/.test(text) && !text.includes(" · ")) {
    const lines = text.split(/\n+/).map((x) => x.trim()).filter(Boolean);
    return (
      <div className="talk-slide talk-slide--raw">
        <p className="talk-slide-ttl">{lines[0]}</p>
        <p className="talk-slide-raw"><RawText text={lines.slice(1).join("\n")} quote={quote} /></p>
        <span className="talk-slide-no">{n}</span>
      </div>
    );
  }
  const parts = text.split(" · ");
  if (n === 1) {
    return (
      <div className="talk-slide talk-slide--cover">
        <p className="talk-slide-ttl">{parts[0]}</p>
        <p className="talk-slide-sub">{parts.slice(1).join(" · ")}</p>
        <span className="talk-slide-no">{n}</span>
      </div>
    );
  }
  const fiction = parts.includes("가상 데이터");
  const body = parts.slice(1).filter((p) => p !== "가상 데이터");
  return (
    <div className="talk-slide">
      <p className="talk-slide-ttl"><Hl on={covers(quote, parts[0])}>{parts[0]}</Hl></p>
      {body.map((p, i) => {
        if (CHART_RE.test(p)) {
          const bars = p.split(", ").map((x) => { const [l, v] = x.split(": "); return [l, Number(v)]; });
          const max = Math.max(...bars.map((b) => b[1])) || 1;
          return (
            <div key={i} className={`talk-chart ${covers(quote, p) ? "is-hl" : ""}`}>
              {bars.map(([l, v]) => (
                <div key={l} className="talk-chart-col">
                  <span className="talk-chart-bar" style={{ height: `${Math.max(6, (v / max) * 100)}%` }} />
                  <span className="talk-chart-v">{v}</span>
                  <span className="talk-chart-l">{l}</span>
                </div>
              ))}
            </div>
          );
        }
        return (
          <ul key={i} className="talk-slide-ul">
            {p.split(" / ").filter(Boolean).map((b) => <li key={b}><Hl on={covers(quote, b)}>{b}</Hl></li>)}
          </ul>
        );
      })}
      {fiction && <span className="talk-slide-fic">가상 데이터</span>}
      <span className="talk-slide-no">{n}</span>
    </div>
  );
}

/**
 * 슬라이드 한 장 (16:9). 이미지가 있으면 이미지, 없거나 못 읽으면 추출 텍스트로 그린다.
 * @param {object} props
 * @param {object} props.s talk_detail.slides 항목 {id, page_no, failed, text, image_url}
 * @param {number} props.n 쪽 번호
 * @param {string|null} [props.quote] 강조할 인용 (사실 근거 보기에서만)
 */
export function SlideFace({ s, n, quote = null }) {
  const [broken, setBroken] = useState(false);
  if (!s) return <div className="talk-slide talk-slide--empty"><p>발표자료 없음</p></div>;
  const descId = `talk-slide-desc-${s.id}`;
  const face = s.image_url && !broken ? (
    <div className="talk-slide talk-slide--img">
      <img src={s.image_url} alt={`슬라이드 ${n}`} aria-describedby={s.text ? descId : undefined} onError={() => setBroken(true)} />
      {s.text && <span id={descId} hidden>{s.text}</span>}
    </div>
  ) : <TextSlide text={s.text} n={n} quote={quote} />;
  return (
    <div className="talk-slidewrap">
      {face}
      {s.failed && <p className="talk-slide-fail"><Ico name="na" />텍스트 추출 실패 · 근거로 쓰지 않음</p>}
    </div>
  );
}

/** 원문 텍스트, 인용 부분만 노랑 강조 + 2px 밑줄 (색만으로 뜻을 전하지 않게 밑줄을 함께 씀) */
export function RawText({ text, quote }) {
  const at = findQuote(text || "", quote);
  if (!at) return <>{text}</>;
  return (
    <>
      {text.slice(0, at[0])}
      <mark className="talk-hl">{text.slice(at[0], at[1])}</mark>
      {text.slice(at[1])}
    </>
  );
}

/** '슬라이드 텍스트 · 원문' 상자 */
export function SourceText({ s, quote, plain = false }) {
  if (!s) return null;
  return (
    <div className="talk-srctext">
      <p className="talk-srctext-h">슬라이드 텍스트 · 원문{plain ? " (강조 없음)" : ""}</p>
      <p className="talk-srctext-b">{s.failed ? "텍스트 추출 실패 · 근거로 쓰지 않음" : <RawText text={s.text || "(텍스트 없음)"} quote={plain ? null : quote} />}</p>
    </div>
  );
}

/** '‹ 이전 · 6 / 8 · 다음 ›' */
export function Pager({ cur, total, go }) {
  return (
    <div className="talk-pager">
      <Button variant="ghost" size="sm" label="이전 슬라이드" isDisabled={cur <= 1} onClick={() => go(cur - 1)}>
        <span className="talk-pager-in"><Ico name="chevL" />이전</span>
      </Button>
      <span className="talk-pager-n v4-tnum" aria-live="polite">{cur} / {total}</span>
      <Button variant="ghost" size="sm" label="다음 슬라이드" isDisabled={cur >= total} onClick={() => go(cur + 1)}>
        <span className="talk-pager-in">다음<Ico name="chevR" /></span>
      </Button>
    </div>
  );
}

const MARK = {
  ok: ["check", "인용 확인된 사실의 근거", "talk-mk-ok"],
  weak: ["weak", "근거 부족", "talk-mk-weak"],
  note: ["note", "내 노트", "talk-mk-note"],
  fail: ["na", "추출 실패", "talk-mk-na"],
};

/**
 * 썸네일 줄 (가로 스크롤) + 범례. 표시: ✓ 확인된 사실의 근거 · ! 근거 부족 · ✎ 내 노트 · ⊘ 추출 실패
 * @param {object} props
 * @param {object[]} props.slides
 * @param {number} props.cur
 * @param {(n:number)=>void} props.go
 * @param {(n:number)=>string[]} props.marksOf 쪽 번호 → ["ok","weak","note","fail"] 중 해당하는 것
 */
export function Thumbs({ slides, cur, go, marksOf }) {
  const list = useRef(null);
  // 한 줄 가로 스크롤이라 지금 쪽이 밖에 있으면 줄 안에서만 보이게 옮긴다 (페이지는 스크롤하지 않음)
  useEffect(() => {
    const box = list.current;
    const el = box?.children[cur - 1];
    if (!el) return;
    const left = el.offsetLeft - box.offsetLeft;
    if (left < box.scrollLeft) box.scrollLeft = left;
    else if (left + el.offsetWidth > box.scrollLeft + box.clientWidth) box.scrollLeft = left + el.offsetWidth - box.clientWidth;
  }, [cur]);
  const all = new Set();
  const rows = slides.map((s, i) => {
    const n = i + 1;
    const m = marksOf(n);
    m.forEach((k) => all.add(k));
    const name = [`슬라이드 ${n}`, ...m.map((k) => (k === "fail" ? "텍스트 추출 실패" : MARK[k][1]))].join(", ");
    return (
      <li key={s.id}>
        <button type="button" className="talk-thumb" aria-current={n === cur ? "true" : undefined} aria-label={name} onClick={() => go(n)}>
          <span className="talk-thumb-n v4-tnum">{n}</span>
          {m.length > 0 && <span className="talk-thumb-mk">{m.map((k) => <Ico key={k} name={MARK[k][0]} size={13} className={MARK[k][2]} />)}</span>}
        </button>
      </li>
    );
  });
  const keys = ["ok", "weak", "note", "fail"].filter((k) => all.has(k));
  return (
    <>
      <ul ref={list} className="talk-thumbs" aria-label="슬라이드 목록">{rows}</ul>
      {keys.length > 0 && (
        <p className="talk-legend">
          {keys.map((k, i) => (
            <span key={k} className={`talk-legend-i ${MARK[k][2]}`}>
              {i > 0 && <span className="talk-sep" aria-hidden="true">·</span>}
              <Ico name={MARK[k][0]} />{MARK[k][1]}
            </span>
          ))}
        </p>
      )}
    </>
  );
}
