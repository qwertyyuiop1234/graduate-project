// 연구 프로필 입력·수정 (§3.1, §3.6). mode "setup"은 처음 1회 ('나중에 입력' 가능), "edit"은 수정.
// 휴대폰은 하단 시트, 데스크톱은 대화 상자 (공용 Sheet). 입력 칸은 ProfileForm으로 나눠 프로필 입력 화면(ProfileSetup)과 같이 쓴다.
// 프로필은 나만 보고, 사용자가 추천·연결을 누를 때 그 요청에만 Google Gemini API로 보낸다 (AGENTS.md §11).
import "./profile.css";
import { useEffect, useRef, useState } from "react";
import { TextInput } from "@astryxdesign/core/TextInput";
import { TextArea } from "@astryxdesign/core/TextArea";
import { Button } from "@astryxdesign/core/Button";
import { Token } from "@astryxdesign/core/Token";
import { VisuallyHidden } from "@astryxdesign/core/VisuallyHidden";
import { api } from "./api.js";
import { Ico, Sheet } from "./ui/index.js";

export const PRIVACY_LINE = "나만 보기 · 추천·연결을 누를 때 그 요청에만 Google Gemini API로 보냄";

const splitKw = (s) => String(s || "").split(/[,，]/).map((k) => k.trim()).filter(Boolean);

/**
 * 관심 키워드 칩 입력: 칩(Astryx Token, 누르면 빠짐) + 입력 칸. Enter·쉼표로 추가, 빈 칸에서 Backspace는 마지막 칩을 뺀다.
 */
function KeywordField({ id, keywords, setKeywords, draft, setDraft }) {
  const input = useRef(null);
  const add = () => {
    const parts = splitKw(draft);
    if (parts.length) setKeywords((ks) => [...ks, ...parts.filter((p, i) => !ks.includes(p) && parts.indexOf(p) === i)]);
    setDraft("");
  };
  const remove = (k) => {
    setKeywords((ks) => ks.filter((x) => x !== k));
    input.current?.focus();
  };
  const onKeyDown = (e) => {
    if (e.nativeEvent.isComposing) return; // 한글 조합 중 Enter는 글자 확정
    if (e.key === "Enter" || e.key === ",") {
      e.preventDefault();
      add();
    } else if (e.key === "Backspace" && !draft && keywords.length) {
      e.preventDefault();
      setKeywords((ks) => ks.slice(0, -1));
    }
  };
  return (
    <div className="pf-kw">
      <label className="pf-kw-l" htmlFor={id}>관심 키워드</label>
      {/* 칸 아무 데나 누르면 입력 칸으로 (칩의 빼기 버튼은 그대로) */}
      <div className="pf-kwbox" onPointerDown={(e) => { if (e.target === e.currentTarget) { e.preventDefault(); input.current?.focus(); } }}>
        {keywords.map((k) => <Token key={k} label={k} onRemove={() => remove(k)} />)}
        <input id={id} ref={input} className="pf-kwin" value={draft} placeholder="키워드 입력 후 Enter" autoComplete="off"
          aria-describedby={`${id}-hint`} onChange={(e) => setDraft(e.target.value)} onKeyDown={onKeyDown} onBlur={add} />
      </div>
      <VisuallyHidden id={`${id}-hint`}>Enter나 쉼표로 추가함 · 지금 키워드 {keywords.length}개</VisuallyHidden>
    </div>
  );
}

/**
 * 프로필 입력 칸 묶음 (대화 상자·입력 화면 공용).
 * @param {object} props
 * @param {object|null} props.profile 지금 값 (mine.profile)
 * @param {"setup"|"edit"} [props.mode]
 * @param {(profile: object) => void|Promise<void>} props.onSaved 저장한 뒤 (서버가 돌려준 프로필)
 * @param {() => void} [props.onLater] setup에서 '나중에 입력'
 * @param {string} [props.idPrefix] 같은 화면에 두 벌이 있어도 id가 겹치지 않게
 * @param {number} [props.resetKey] 바뀌면 서버 값으로 다시 채운다 (대화 상자를 열 때마다)
 */
export function ProfileForm({ profile, mode = "edit", onSaved, onLater, idPrefix = "pf", resetKey = 0 }) {
  const [topic, setTopic] = useState("");
  const [problem, setProblem] = useState("");
  const [keywords, setKeywords] = useState([]);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState("");
  const [empty, setEmpty] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setTopic(profile?.topic || "");
    setProblem(profile?.problem || "");
    setKeywords(profile?.keywords || []);
    setDraft("");
    setError("");
    setEmpty(false);
  }, [resetKey]); // eslint-disable-line react-hooks/exhaustive-deps

  const save = async (e) => {
    e.preventDefault();
    if (busy) return;
    const extra = splitKw(draft);
    const all = [...keywords, ...extra.filter((p, i) => !keywords.includes(p) && extra.indexOf(p) === i)];
    if (!topic.trim() && !problem.trim() && !all.length) {
      setEmpty(true);
      document.getElementById(`${idPrefix}-topic`)?.focus();
      return;
    }
    setBusy(true);
    setError("");
    try {
      const saved = await api("PUT", "/api/profile", { topic, problem, keywords: all });
      setKeywords(all);
      setDraft("");
      setBusy(false);
      await onSaved?.(saved);
    } catch (err) {
      setBusy(false);
      if (err.status !== 401) setError("저장 못 함 · 다시 시도");
    }
  };

  const setup = mode === "setup";
  return (
    <form className="pf-form" onSubmit={save} noValidate>
      <TextInput id={`${idPrefix}-topic`} label="연구 주제" placeholder="예: kv cache reuse" value={topic} width="100%"
        onChange={(v) => { setTopic(v); setEmpty(false); }}
        status={empty ? { type: "error", message: "연구 주제나 관심 키워드를 하나 이상 입력함" } : undefined} statusVariant="detached" />
      <TextArea id={`${idPrefix}-problem`} label="지금 푸는 문제" placeholder="한두 문장" rows={2} value={problem} width="100%"
        onChange={(v) => { setProblem(v); setEmpty(false); }} />
      <KeywordField id={`${idPrefix}-keywords`} keywords={keywords} setKeywords={(f) => { setKeywords(f); setEmpty(false); }}
        draft={draft} setDraft={setDraft} />
      <p className="pf-privacy">{PRIVACY_LINE}</p>
      {error && <p className="pf-err" role="alert"><Ico name="warn" /><span>{error}</span></p>}
      <Button type="submit" variant="primary" size="lg" width="100%" label={busy ? "저장 중" : setup ? "저장하고 시작" : "저장"} isLoading={busy} />
      {setup && onLater && (
        <div className="pf-later"><Button variant="ghost" label="나중에 입력" onClick={onLater} /></div>
      )}
    </form>
  );
}

/** App이 여는 연구 프로필 창 (props는 App과 맞춘 그대로: isOpen · mode · profile · onClose · onSaved) */
export default function ProfileDialog({ isOpen, mode = "edit", profile, onClose, onSaved }) {
  const [opens, setOpens] = useState(0);
  useEffect(() => { if (isOpen) setOpens((n) => n + 1); }, [isOpen]);
  const setup = mode === "setup";
  return (
    <Sheet isOpen={!!isOpen} onClose={onClose} purpose="form" height="hug" width={560}
      title={setup ? "연구 프로필 입력" : "연구 프로필 수정"} subtitle={setup ? "추천과 내 연구 연결에 씀 · 30초" : "추천과 내 연구 연결에 씀"}
      className="pf-sheet">
      {isOpen && (
        <ProfileForm profile={profile} mode={mode} resetKey={opens} idPrefix="pf"
          onSaved={() => onSaved?.()} onLater={setup ? onClose : undefined} />
      )}
    </Sheet>
  );
}
