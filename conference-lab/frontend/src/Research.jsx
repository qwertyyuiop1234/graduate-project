// 내 연구 (#/c/<slug>/research, 명세 §3.6): 연구 프로필 · 저장한 항목(발표별) · 노트가 있는 발표 · 계정.
// - 저장한 항목은 사용자가 고른 것만 (AI 결과는 자동 저장하지 않음, AGENTS.md §4.7). 사실과 AI 제안은 모양을 나눠 보여 준다 (D18·D19).
// - AI는 연구의 타당성·독창성을 판정하지 않음을 이 화면에서 한 번 알린다.
// - 데이터: GET /api/conferences/<slug>/research (이 사용자 것만: 저장 항목 · 노트 개수 · 발표별 최근 분석 개수 · 진행 중 분석).
// - 휴대폰은 머리줄에 계정 메뉴가 없으므로 계정(학회 바꾸기 · 참가 코드로 입장 · 관리 · 로그아웃)을 이 화면에 둔다.
import "./research.css";
import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@astryxdesign/core/Button";
import { Banner } from "@astryxdesign/core/Banner";
import { Skeleton } from "@astryxdesign/core/Skeleton";
import { SegmentedControl, SegmentedControlItem } from "@astryxdesign/core/SegmentedControl";
import { api } from "./api.js";
import { Ico, Mark, RealBadge, isReal } from "./ui/index.js";

/** AI 제안 종류 (D19 소제목과 같은 말) */
export const KIND_LABEL = { idea: "적용 아이디어", condition: "적용 전 확인할 조건", follow_up: "작은 후속 실험" };

// 근거 부족 이유 줄 (D40 고정 문구). 서버의 check_note(live.py check_note)를 고정 문구로 바꾼다. 모르는 문구는 그대로 보여 준다
const WEAK_REASON = [
  [/^쓸 수 없는 슬라이드/, "쓸 수 없는 슬라이드를 인용함"],
  [/구절을 슬라이드에서 찾지 못함/, "인용 구절을 슬라이드에서 찾지 못함"],
  [/수치가 인용/, "문장의 수치가 인용 슬라이드에 없음"],
  [/한국어 자료/, "인용은 슬라이드에 있음 · 한국어 자료라 의미 검사 못 함"],
  [/자동 검사/, "인용은 슬라이드에 있음 · 문장을 뒷받침하는지 자동 검사 통과 못 함"],
  [/일부가 슬라이드에 없음|partial/, "인용은 슬라이드에 있음 · 문장 일부가 슬라이드에 없음 (다른 계열 AI 판정)"],
  [/슬라이드에 없는 내용|not_supported/, "인용은 슬라이드에 있음 · 슬라이드에 없는 내용으로 판정됨 (다른 계열 AI 판정)"],
  [/^의미 검사/, "의미 검사 못 함"],
];
export function weakReason(note) {
  const s = String(note || "").trim();
  if (!s) return "의미 검사 못 함";
  const hit = WEAK_REASON.find(([re]) => re.test(s));
  return hit ? hit[1] : s;
}

/**
 * 내 연구 데이터 (내 일정도 같이 씀). 화면을 열 때마다 새로 읽는다.
 * @returns {{data: object|null, error: string, loading: boolean, reload: () => Promise<void>, update: (fn) => void}}
 */
export function useMyResearch(slug) {
  const [state, setState] = useState({ data: null, error: "", loading: true });
  const alive = useRef(true);
  const reload = useCallback(async () => {
    setState((s) => ({ ...s, loading: true, error: "" }));
    try {
      const data = await api("GET", `/api/conferences/${slug}/research`);
      if (alive.current) setState({ data, error: "", loading: false });
    } catch (e) {
      // 401은 앱 틀이 로그인 화면으로 보낸다
      if (alive.current) setState((s) => ({ ...s, loading: false, error: e.status === 401 ? "" : e.message || "불러오지 못함" }));
    }
  }, [slug]);
  useEffect(() => {
    alive.current = true;
    reload();
    return () => { alive.current = false; };
  }, [reload]);
  const update = useCallback((fn) => setState((s) => (s.data ? { ...s, data: fn(s.data) } : s)), []);
  return { ...state, reload, update };
}

const FILTERS = [["all", "전체"], ["fact", "사실"], ["ai", "AI 제안"]];

export default function Research(ctx) {
  const { me, profile, openProfile, logout, isOrganizer, base, slug, talks, isPhone, notify } = ctx;
  const { data, error, loading, reload, update } = useMyResearch(slug);
  const [filter, setFilter] = useState("all");
  const savedHead = useRef(null);

  const titleOf = (id) => talks[id]?.title || data?.talks?.[id]?.title || `발표 ${id}`;
  const talkOf = (id) => talks[id] || data?.talks?.[id] || { id };

  // 빼기: 바로 목록에서 빼고 서버에 알린다. [되돌리기]로 다시 저장
  const unsave = async (it) => {
    update((d) => ({ ...d, saved_items: d.saved_items.filter((x) => x.id !== it.id) }));
    savedHead.current?.focus(); // 누른 버튼이 사라지므로 머리로 포커스를 옮긴다
    try {
      await api("DELETE", `/api/analysis-items/${it.id}/save`);
      notify("내 연구에서 뺌", undefined, {
        undo: async () => {
          try {
            await api("POST", `/api/analysis-items/${it.id}/save`);
          } catch {
            notify("되돌리지 못함 · 다시 시도", "error");
          }
          await reload();
        },
      });
    } catch {
      notify("바꾸지 못함 · 다시 시도", "error");
      await reload();
    }
  };

  const items = data?.saved_items || [];
  const shown = items.filter((x) => filter === "all" || (filter === "fact" ? x.kind === "fact" : x.kind !== "fact"));
  const groups = [];
  for (const it of shown) {
    const g = groups.find((x) => x.talkId === it.talk_id);
    if (g) g.items.push(it);
    else groups.push({ talkId: it.talk_id, items: [it] });
  }
  const notes = data?.notes || [];

  const profileCard = profile ? (
    <section className="res-card res-prof" aria-labelledby="res-prof-h">
      <div className="res-sec-row">
        <h2 id="res-prof-h" className="v4-t-section">연구 프로필</h2>
        <Button size="sm" label="연구 프로필 수정" onClick={openProfile}>수정</Button>
      </div>
      <dl className="res-dl">
        <dt>연구 주제</dt>
        <dd>{profile.topic || <span className="v4-ink2">입력 안 함</span>}</dd>
        <dt>지금 푸는 문제</dt>
        <dd>{profile.problem || <span className="v4-ink2">입력 안 함</span>}</dd>
        <dt>관심 키워드</dt>
        <dd className="res-kws">
          {(profile.keywords || []).length ? profile.keywords.map((k) => <span key={k} className="v4-chip">{k}</span>)
            : <span className="v4-ink2">입력 안 함</span>}
        </dd>
      </dl>
      <p className="v4-t-meta v4-ink2 res-privacy">나만 보기 · 추천·연결을 누를 때 그 요청에만 Google Gemini API로 보냄</p>
    </section>
  ) : (
    <section className="res-card res-noprof" aria-labelledby="res-prof-h">
      <h2 id="res-prof-h" className="v4-t-section">연구 프로필</h2>
      <p className="res-notice"><Ico name="info" /><span>연구 프로필 없음 · 추천과 내 연구 연결에 씀</span></p>
      <Button size="sm" variant="primary" label="프로필 입력" onClick={openProfile} />
    </section>
  );

  const account = (
    <section className="res-card res-acct" aria-labelledby="res-acct-h">
      <h2 id="res-acct-h" className="v4-t-section">계정</h2>
      <p className="res-who">{me.name} · <span className="v4-t-meta v4-ink2">{me.email}</span></p>
      <div className="res-acts">
        <Button variant="ghost" label="학회 바꾸기" href="#/" />
        <Button variant="ghost" label="참가 코드로 입장" href="#/?join=1" />
        {isOrganizer && <Button variant="ghost" label="관리" href={`${base}/admin/members`} />}
        <Button variant="ghost" label="로그아웃" onClick={logout} />
      </div>
    </section>
  );

  const savedSection = (
    <section className="res-saved" aria-labelledby="res-saved-h">
      <div className="res-sec-row">
        <h2 id="res-saved-h" ref={savedHead} tabIndex={-1} className="v4-t-section">저장한 항목 {data ? items.length : ""}</h2>
        <SegmentedControl label="저장한 항목 거르기" value={filter} onChange={setFilter} size={isPhone ? "md" : "sm"}>
          {FILTERS.map(([v, l]) => <SegmentedControlItem key={v} value={v} label={l} />)}
        </SegmentedControl>
      </div>
      <p className="v4-t-meta v4-ink2">AI 제안은 연구의 타당성·독창성을 판정하지 않음</p>
      {error && !data ? (
        <Banner status="error" title="불러오지 못함 · 다시 시도" description={error}
          endContent={<Button size="sm" label="다시 시도" onClick={reload} />} />
      ) : !data ? (
        <div className="res-skel" role="status" aria-label="불러오는 중"><Skeleton height={96} /><Skeleton height={72} /></div>
      ) : items.length === 0 ? (
        <p className="res-empty">저장한 항목 없음 · 내 연구 연결 결과에서 담아 저장함</p>
      ) : shown.length === 0 ? (
        <p className="res-empty">{filter === "fact" ? "저장한 사실 없음" : "저장한 AI 제안 없음"}</p>
      ) : groups.map((g) => {
        const t = talkOf(g.talkId);
        const title = titleOf(g.talkId);
        return (
          <article key={g.talkId} className="res-card res-group" aria-labelledby={`res-g-${g.talkId}`}>
            <h3 id={`res-g-${g.talkId}`} className="v4-t-row res-g-h">
              <a href={`${base}/talk/${g.talkId}/link`}>{title}</a>
            </h3>
            {isReal(t) && <RealBadge />}
            <div className="res-items">
              {g.items.map((it) => <SavedItem key={it.id} it={it} talkId={g.talkId} title={title} base={base} onUnsave={() => unsave(it)} />)}
            </div>
          </article>
        );
      })}
    </section>
  );

  const notesSection = (
    <section className="res-notes" aria-labelledby="res-notes-h">
      <h2 id="res-notes-h" className="res-sub-h">노트가 있는 발표</h2>
      {!data ? null : notes.length === 0 ? <p className="res-empty">노트 없음</p> : (
        <ul className="res-nlist">
          {notes.map((n) => {
            const title = titleOf(n.talk_id);
            const count = `슬라이드 노트 ${n.slide_notes} · 발표 메모 ${n.memo}`;
            return (
              <li key={n.talk_id}>
                <a className="res-nrow" href={`${base}/talk/${n.talk_id}/slides`} aria-label={`${title}, ${count}`}>
                  <span className="res-nrow-t">
                    <span className="v4-t-row v4-trunc">{title}</span>
                    <span className="v4-t-meta v4-ink2">{count}</span>
                  </span>
                  <Ico name="chevR" className="v4-ink3" />
                </a>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );

  return (
    <main className="v4-main res-page">
      <h1 className={isPhone ? "v4-t-title" : "v4-t-title-d"}>내 연구</h1>
      <div className="res-grid">
        <div className="res-col">
          {profileCard}
          {!isPhone && account}
        </div>
        <div className="res-col">
          {savedSection}
          {notesSection}
          {isPhone && account}
        </div>
      </div>
    </main>
  );
}

/** 저장한 항목 한 줄: 사실(실선 막대 + 근거 칩) · 근거 부족(앰버 막대 + 이유 줄) · AI 제안(보라 점선 + 배지) */
function SavedItem({ it, talkId, title, base, onUnsave }) {
  const short = it.text.length > 24 ? `${it.text.slice(0, 24)}…` : it.text;
  const unsave = (
    <div className="res-foot">
      <Button size="sm" variant="ghost" label={`내 연구에서 빼기: ${short}`} onClick={onUnsave}>빼기</Button>
    </div>
  );
  const slideHref = (p) => `${base}/talk/${talkId}/slides?slide=${p}`;

  if (it.kind !== "fact") {
    const pages = it.pages || [];
    return (
      <div className="res-ai">
        <p className="res-ai-badge"><Ico name="ai" /><span>AI 제안 · 연구자 검토 필요</span></p>
        <p className="v4-t-meta v4-ink2">
          {KIND_LABEL[it.kind] || "AI 제안"}
          {it.evidence_status === "insufficient" && <> · <Mark icon="weak" tone="weak">근거 부족</Mark></>}
        </p>
        <p className="res-ai-t">{it.text}</p>
        <div className="res-ai-foot">
          {pages.length > 0 && (
            <a className="res-ref" href={slideHref(pages[0])} aria-label={`AI 제안 참고 슬라이드 ${pages.join(", ")} 보기 (검증 안 함) — ${title}`}>
              참고 슬라이드 {pages.join(" · ")}<Ico name="chevR" />
            </a>
          )}
          {unsave}
        </div>
      </div>
    );
  }

  const ok = it.evidence_status === "verified";
  return (
    <div className={`res-fact ${ok ? "" : "is-weak"}`}>
      {ok ? <Mark icon="check" tone="ok">인용 확인됨</Mark> : <Mark icon="weak" tone="weak">근거 부족</Mark>}
      {!ok && <p className="res-reason">{weakReason(it.check_note)}</p>}
      <p className="res-claim">{it.text}</p>
      <div className="res-ffoot">
        {(it.pages || []).map((p) => (
          <a key={p} className="res-evchip" href={slideHref(p)} aria-label={`슬라이드 ${p} 근거 보기 — ${title}`}>
            <Ico name="slide" />슬라이드 {p}
          </a>
        ))}
        {unsave}
      </div>
    </div>
  );
}
