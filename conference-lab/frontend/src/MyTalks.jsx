// 내 발표 (#/c/<slug>/my-talks): 발표자가 자기 발표에 PDF 자료를 올리고 공개 범위·AI 처리 허용을 정한다.
// - PDF만, 50MB까지. 기본값: 참가자만 + AI 처리 허용 (2026-11-19 사용자 결정). 공개 범위와 AI 처리는 따로 정한다 (AGENTS.md §4.1).
// - 올리면 서버가 바로 답하고 쪽 나누기는 뒤에서 한다 → 처리 중인 자료가 있으면 2초마다 다시 읽는다.
// - 자료 삭제는 없음: 슬라이드에 달린 참가자 노트·근거가 함께 지워지므로. 대신 비공개 · AI 비허용으로 바꿀 수 있다.
// - 권한 검사는 서버가 한다 (AGENTS.md §3). 이 화면은 서버가 준 내 발표만 보여 준다.
import "./mytalks.css";
import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@astryxdesign/core/Button";
import { Banner } from "@astryxdesign/core/Banner";
import { Skeleton } from "@astryxdesign/core/Skeleton";
import { Token } from "@astryxdesign/core/Token";
import { Selector } from "@astryxdesign/core/Selector";
import { FileInput } from "@astryxdesign/core/FileInput";
import { CheckboxInput } from "@astryxdesign/core/CheckboxInput";
import { api } from "./api.js";
import { fmtDay, hhmm } from "./now.js";

const MAX_BYTES = 50 * 1024 * 1024;
const POLL_MS = 2000;
const VISIBILITY = [
  { value: "attendees_only", label: "참가자만" },
  { value: "public", label: "전체 공개" },
  { value: "private", label: "비공개 (운영진·발표자)" },
];
const VIS_LABEL = Object.fromEntries(VISIBILITY.map((v) => [v.value, v.label]));
const STATUS = {
  uploaded: ["처리 대기", "gray"],
  extracting: ["쪽 나누는 중", "blue"],
  ready: ["완료", "green"],
  failed: ["처리 실패", "red"],
};
const AI_LINE = "허용하면 내 연구 연결·요약을 요청한 참가자에게 이 자료의 슬라이드 텍스트가 Google Gemini API로 전송됨";

function MaterialRow({ m, onPolicy }) {
  const [st, color] = STATUS[m.status] || [m.status, "gray"];
  return (
    <li className="mt-mat">
      <div className="mt-mat-head">
        <span className="v4-t-row">PDF · {fmtDay(m.created_at.slice(0, 10))} {m.created_at.slice(11, 16)}</span>
        <Token size="sm" color={color} label={st} />
        {m.status === "ready" && (
          <span className="v4-t-meta v4-ink2">{m.pages}쪽{m.failed_pages ? ` · 텍스트 없는 쪽 ${m.failed_pages}개 (근거로 쓰지 않음)` : ""}</span>
        )}
      </div>
      <div className="mt-mat-set">
        <Selector label="공개 범위" options={VISIBILITY} value={m.visibility} width={200} size="sm"
          onChange={(v) => onPolicy(m, { visibility: v })} />
        <CheckboxInput label="AI 처리 허용" value={m.ai_processing === "allowed"}
          onChange={(on) => onPolicy(m, { ai_processing: on ? "allowed" : "not_allowed" })} />
      </div>
    </li>
  );
}

function UploadForm({ talk, onUploaded, notify }) {
  const [file, setFile] = useState(null);
  const [visibility, setVisibility] = useState("attendees_only");
  const [ai, setAi] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const pick = (f) => {
    const one = Array.isArray(f) ? f[0] : f;
    setError("");
    setFile(null);
    if (one && !/\.pdf$/i.test(one.name)) return setError("PDF 파일만 올릴 수 있음");
    if (one && one.size > MAX_BYTES) return setError("파일이 너무 큼 · 50MB까지");
    setFile(one || null);
  };

  const submit = async (e) => {
    e.preventDefault();
    if (!file || busy) return;
    setBusy(true);
    const form = new FormData();
    form.append("file", file);
    form.append("visibility", visibility);
    form.append("ai_processing", ai ? "allowed" : "not_allowed");
    try {
      await api("POST", `/api/talks/${talk.id}/materials`, form);
      setFile(null);
      notify("자료를 올림 · 쪽 나누기가 끝나면 발표 화면에 보임");
      await onUploaded();
    } catch (err) {
      setError(err.message || "올리지 못함 · 다시 시도");
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className="mt-up" onSubmit={submit} aria-label={`${talk.title} 자료 올리기`}>
      <FileInput label="발표자료 (PDF, 50MB까지)" mode="input" accept="application/pdf,.pdf" value={file} onChange={pick} width="100%"
        status={error ? { type: "error", message: error } : undefined} />
      <div className="mt-mat-set">
        <Selector label="공개 범위" options={VISIBILITY} value={visibility} onChange={setVisibility} width={200} />
        <CheckboxInput label="AI 처리 허용" description={AI_LINE} value={ai} onChange={setAi} />
      </div>
      <div className="mt-up-act">
        <Button type="submit" variant="primary" label={busy ? "올리는 중…" : "올리기"} isDisabled={!file} isLoading={busy} />
      </div>
    </form>
  );
}

export default function MyTalks(ctx) {
  const { slug, base, notify, onChanged } = ctx;
  const [talks, setTalks] = useState(null);
  const [error, setError] = useState("");
  const timer = useRef(null);

  const load = useCallback(async () => {
    try {
      const rows = await api("GET", `/api/conferences/${slug}/my-talks`);
      setTalks(rows);
      setError("");
      return rows;
    } catch (e) {
      setError(e.message || "불러오지 못함");
      return null;
    }
  }, [slug]);

  // 처리 중인 자료가 있으면 끝날 때까지 다시 읽고, 끝나면 앱 데이터(시간표의 자료 표시)도 새로 읽는다
  const refresh = useCallback(async () => {
    clearTimeout(timer.current);
    const rows = await load();
    const busy = (rows || []).some((t) => t.materials.some((m) => m.status === "uploaded" || m.status === "extracting"));
    if (busy) timer.current = setTimeout(() => void refresh(), POLL_MS);
    else if (rows) await onChanged?.();
  }, [load, onChanged]);

  useEffect(() => {
    void refresh();
    return () => clearTimeout(timer.current);
  }, [refresh]);

  const setPolicy = async (m, patch) => {
    try {
      await api("PUT", `/api/materials/${m.id}`, patch);
      notify(patch.visibility ? `공개 범위: ${VIS_LABEL[patch.visibility]}` : patch.ai_processing === "allowed" ? "AI 처리 허용" : "AI 처리 허용 안 함");
      await load();
    } catch (e) {
      notify(e.message || "바꾸지 못함 · 다시 시도", "error");
    }
  };

  return (
    <main className="v4-main mt-page">
      <div className="v4-pagehead">
        <div>
          <h1 className="v4-t-title-d">내 발표</h1>
          <p className="v4-t-meta v4-ink2 mt-lead">내가 발표하는 발표에 PDF 자료를 올림 · 공개 범위와 AI 처리 허용은 자료마다 따로 정함</p>
        </div>
      </div>
      {error && !talks ? (
        <Banner status="error" title="불러오지 못함 · 다시 시도" description={error} endContent={<Button size="sm" label="다시 시도" onClick={() => void refresh()} />} />
      ) : !talks ? (
        <div className="mt-list" role="status" aria-label="불러오는 중"><Skeleton height={160} /><Skeleton height={160} /></div>
      ) : talks.length === 0 ? (
        <p className="mt-empty">연결된 발표 없음 · 주최자가 관리 → 일정에서 발표자 계정을 연결하면 여기에 보임</p>
      ) : (
        <div className="mt-list">
          {talks.map((t) => (
            <section key={t.id} className="mt-card" aria-labelledby={`mt-h-${t.id}`}>
              <div className="mt-card-head">
                <h2 id={`mt-h-${t.id}`} className="v4-t-section"><a href={`${base}/talk/${t.id}`}>{t.title}</a></h2>
                <p className="v4-t-meta v4-ink2 v4-tnum">
                  {fmtDay(t.starts_at.slice(0, 10))} {hhmm(t.starts_at)}–{hhmm(t.ends_at)} · {t.room_name || `${t.room}호`} · {t.session}
                </p>
              </div>
              {t.materials.length > 0 && (
                <ul className="mt-mats" aria-label="올린 자료">
                  {t.materials.map((m) => <MaterialRow key={m.id} m={m} onPolicy={setPolicy} />)}
                </ul>
              )}
              <UploadForm talk={t} notify={notify} onUploaded={refresh} />
            </section>
          ))}
        </div>
      )}
    </main>
  );
}
