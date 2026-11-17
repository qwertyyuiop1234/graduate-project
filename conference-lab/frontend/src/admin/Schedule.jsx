// 관리 · 일정: 공통 일정, 호실 → 세션 → 발표. 추가·수정은 같은 입력 창, 삭제는 함께 지워질 건수를 보여 준 뒤 확인
import { useEffect, useState } from "react";
import { api, hhmm } from "../api.js";
import { ErrorBox, Modal, at, daysOf, errorText } from "./ui.jsx";

const KIND = {
  room: { path: "rooms", label: "호실" },
  session: { path: "sessions", label: "세션" },
  talk: { path: "talks", label: "발표" },
  event: { path: "events", label: "공통 일정" },
};
const PREVIEW_KO = [["sessions", "세션"], ["talks", "발표"], ["materials", "발표자료"], ["schedule_items", "참가자 일정"],
  ["notes", "참가자 노트"], ["analyses", "연구 연결 결과"]];

const addMinutes = (hm, n) => {
  const [h, m] = hm.split(":").map(Number);
  const t = Math.min(h * 60 + m + n, 23 * 60 + 59);
  return `${String(Math.floor(t / 60)).padStart(2, "0")}:${String(t % 60).padStart(2, "0")}`;
};

// 편집 대상 → 입력 창 초기값
function initial(kind, row, parent, days) {
  if (kind === "room") return { code: row?.code || "", name: row?.name || "", floor: row?.floor || "", track: row?.track || "" };
  if (kind === "event" || kind === "session") {
    const start = row ? hhmm(row.starts_at) : "10:00";
    return { name: row?.name || "", place: row?.place || "", day: row ? row.starts_at.slice(0, 10) : days[0],
      start, end: row ? hhmm(row.ends_at) : addMinutes(start, 60) };
  }
  const start = row ? hhmm(row.starts_at) : hhmm(parent.starts_at);
  return { title: row?.title || "", subtitle: row?.subtitle || "", abstract: row?.abstract || "",
    speaker_name: row?.speaker_name || "", start, end: row ? hhmm(row.ends_at) : addMinutes(start, 20),
    speaker_user_id: row?.speaker_user_id ?? "" };
}

// 입력 창 값 → API 요청 본문
function payload(kind, f, parent) {
  if (kind === "room") return { code: f.code, name: f.name || null, floor: f.floor || null, track: f.track || null };
  if (kind === "event") return { name: f.name, place: f.place || null, starts_at: at(f.day, f.start), ends_at: at(f.day, f.end) };
  if (kind === "session") {
    return { ...(parent ? { room_id: parent.id } : {}), name: f.name, starts_at: at(f.day, f.start), ends_at: at(f.day, f.end) };
  }
  const day = parent.starts_at.slice(0, 10);
  return { session_id: parent.id, title: f.title, subtitle: f.subtitle || null, abstract: f.abstract || null,
    speaker_name: f.speaker_name || null, starts_at: at(day, f.start), ends_at: at(day, f.end),
    speaker_user_id: f.speaker_user_id === "" ? null : Number(f.speaker_user_id) };
}

function Editor({ slug, edit, days, speakers, onClose, onSaved }) {
  const { kind, row, parent } = edit;
  const [f, setF] = useState(() => initial(kind, row, parent, days));
  const [error, setError] = useState("");
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const k = KIND[kind];

  const submit = async (e) => {
    e.preventDefault();
    try {
      const body = payload(kind, f, row ? (kind === "talk" ? parent : null) : parent);
      if (row) {
        if (kind === "talk") delete body.session_id;
        await api("PUT", `/api/admin/${slug}/${k.path}/${row.id}`, body);
      } else {
        await api("POST", `/api/admin/${slug}/${k.path}`, body);
      }
      onSaved(`${k.label}을(를) ${row ? "수정" : "추가"}했어요`);
    } catch (err) {
      setError(err.status === 409 ? "같은 코드의 호실이 이미 있어요." : errorText(err));
    }
  };

  const timeFields = (withDay) => (
    <div className={withDay ? "grid3" : "grid2"}>
      {withDay && (
        <label>날짜
          <select value={f.day} onChange={set("day")}>{days.map((d) => <option key={d} value={d}>{d}</option>)}</select>
        </label>
      )}
      <label>시작<input type="time" required value={f.start} onChange={set("start")} /></label>
      <label>끝<input type="time" required value={f.end} onChange={set("end")} /></label>
    </div>
  );

  return (
    <Modal title={`${k.label} ${row ? "수정" : "추가"}`} onClose={onClose}>
      <form onSubmit={submit}>
        {parent && <p className="muted small">{kind === "session" ? `호실: ${parent.name || parent.code}` : `세션: ${parent.name} (${hhmm(parent.starts_at)}–${hhmm(parent.ends_at)})`}</p>}
        {kind === "room" && (
          <>
            <div className="grid2">
              <label>호실 코드<input required value={f.code} onChange={set("code")} placeholder="101" /></label>
              <label>표시 이름<input value={f.name} onChange={set("name")} placeholder="101호" /></label>
            </div>
            <div className="grid2">
              <label>층<input value={f.floor} onChange={set("floor")} placeholder="1층" /></label>
              <label>트랙<input value={f.track} onChange={set("track")} /></label>
            </div>
          </>
        )}
        {kind === "session" && (<><label>세션 이름<input required value={f.name} onChange={set("name")} /></label>{timeFields(true)}</>)}
        {kind === "event" && (
          <>
            <label>이름<input required value={f.name} onChange={set("name")} placeholder="점심 식사" /></label>
            {timeFields(true)}
            <label>장소<input value={f.place} onChange={set("place")} /></label>
          </>
        )}
        {kind === "talk" && (
          <>
            <label>제목<input required value={f.title} onChange={set("title")} /></label>
            <label>부제<input value={f.subtitle} onChange={set("subtitle")} /></label>
            {timeFields(false)}
            <div className="grid2">
              <label>발표자 표시 이름<input value={f.speaker_name} onChange={set("speaker_name")} /></label>
              <label>발표자 계정
                <select value={f.speaker_user_id} onChange={set("speaker_user_id")}>
                  <option value="">(연결 안 함)</option>
                  {speakers.map((m) => <option key={m.id} value={m.id}>{m.name} · {m.email}</option>)}
                </select>
              </label>
            </div>
            {speakers.length === 0 && <p className="muted small">발표자 계정을 연결하려면 멤버 탭에서 발표자 역할을 먼저 줘야 함</p>}
            <label>초록<textarea rows={3} value={f.abstract} onChange={set("abstract")} /></label>
          </>
        )}
        <ErrorBox error={error} />
        <div className="actions">
          <button type="button" className="btn ghost" onClick={onClose}>취소</button>
          <button type="submit" className="btn primary">{row ? "저장" : "추가"}</button>
        </div>
      </form>
    </Modal>
  );
}

function DeleteDialog({ slug, target, onClose, onDeleted }) {
  const [preview, setPreview] = useState(null);
  const [error, setError] = useState("");
  const k = KIND[target.kind];
  useEffect(() => {
    api("GET", `/api/admin/${slug}/${k.path}/${target.row.id}/delete-preview`).then(setPreview).catch((e) => setError(errorText(e)));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // 지우는 대상 자신(세션 1개·발표 1개)은 "함께 삭제"에서 뺀다
  const self = { session: "sessions", talk: "talks" }[target.kind];
  const lost = preview ? PREVIEW_KO.filter(([key]) => key !== self && preview[key] > 0) : [];
  const confirm = async () => {
    try {
      await api("DELETE", `/api/admin/${slug}/${k.path}/${target.row.id}`);
      onDeleted(`${k.label}을(를) 삭제했어요`);
    } catch (e) {
      setError(errorText(e));
    }
  };
  return (
    <Modal title={`${k.label} 삭제`} onClose={onClose}>
      <p><b>{target.row.title || target.row.name || target.row.code}</b>을(를) 삭제할까요? 되돌릴 수 없어요.</p>
      {!preview && !error && <p className="muted small">함께 지워질 항목을 세는 중…</p>}
      {lost.length > 0 && (
        <div className="info warn" role="alert">
          함께 삭제됩니다: {lost.map(([key, label]) => `${label} ${preview[key]}건`).join(", ")}
        </div>
      )}
      <ErrorBox error={error} />
      <div className="actions">
        <button className="btn ghost" onClick={onClose}>취소</button>
        <button className="btn danger-fill" onClick={confirm} disabled={!preview}>삭제</button>
      </div>
    </Modal>
  );
}

function RowActions({ onEdit, onDelete, label }) {
  return (
    <span className="rowact">
      <button className="btn ghost small" onClick={onEdit} aria-label={`${label} 수정`}>수정</button>
      <button className="btn ghost small danger" onClick={onDelete} aria-label={`${label} 삭제`}>삭제</button>
    </span>
  );
}

export default function Schedule({ slug, notify, onChanged }) {
  const [data, setData] = useState(null);
  const [speakers, setSpeakers] = useState([]);
  const [error, setError] = useState("");
  const [edit, setEdit] = useState(null); // { kind, row?, parent? }
  const [del, setDel] = useState(null); // { kind, row }

  const load = async () => {
    try {
      const [s, m] = await Promise.all([api("GET", `/api/admin/${slug}/schedule`), api("GET", `/api/admin/${slug}/members`)]);
      setData(s);
      setSpeakers(m.filter((x) => x.roles.includes("speaker")));
      setError("");
    } catch (e) {
      setError(errorText(e));
    }
  };
  useEffect(() => {
    void load();
  }, [slug]); // eslint-disable-line react-hooks/exhaustive-deps

  const done = async (msg) => {
    setEdit(null);
    setDel(null);
    notify(msg);
    await load();
    await onChanged(); // 참가자 시간표도 새로
  };

  if (error) return <ErrorBox error={error} />;
  if (!data) return <div className="center muted">불러오는 중…</div>;
  const days = daysOf(data.conference);

  return (
    <section>
      <div className="pagehead">
        <p className="muted small">{data.conference.start_date} – {data.conference.end_date} · 참가자 시간표는 첫날만 보여 줌</p>
        <span className="rowact">
          <button className="btn" onClick={() => setEdit({ kind: "event" })}>+ 공통 일정</button>
          <button className="btn primary" onClick={() => setEdit({ kind: "room" })}>+ 호실</button>
        </span>
      </div>

      <div className="card">
        <h2>공통 일정</h2>
        <p className="muted small">개회·점심·초청강연처럼 모든 호실에 함께 보이는 일정</p>
        {data.common_events.length === 0 && <p className="muted small">없음</p>}
        <ul className="slist">
          {data.common_events.map((e) => (
            <li key={e.id} className="srow">
              <span className="time">{e.starts_at.slice(5, 10)} {hhmm(e.starts_at)}–{hhmm(e.ends_at)}</span>
              <span className="title">{e.name}{e.place ? <span className="muted small"> · {e.place}</span> : null}</span>
              <RowActions label={e.name} onEdit={() => setEdit({ kind: "event", row: e })} onDelete={() => setDel({ kind: "event", row: e })} />
            </li>
          ))}
        </ul>
      </div>

      {data.rooms.length === 0 && <div className="info">호실 없음 · "+ 호실"로 발표장을 먼저 만듦</div>}
      {data.rooms.map((r) => (
        <div key={r.id} className="card">
          <div className="srow head">
            <h2 className="title">{r.name || `${r.code}호`} <span className="muted small">{[r.floor, r.track].filter(Boolean).join(" · ")}</span></h2>
            <RowActions label={r.name || r.code} onEdit={() => setEdit({ kind: "room", row: r })} onDelete={() => setDel({ kind: "room", row: r })} />
          </div>
          {r.sessions.map((s) => (
            <div key={s.id} className="sess">
              <div className="srow">
                <span className="time">{s.starts_at.slice(5, 10)} {hhmm(s.starts_at)}–{hhmm(s.ends_at)}</span>
                <b className="title">{s.name}</b>
                <RowActions label={s.name} onEdit={() => setEdit({ kind: "session", row: s, parent: r })} onDelete={() => setDel({ kind: "session", row: s })} />
              </div>
              <ul className="slist">
                {s.talks.map((t) => (
                  <li key={t.id} className="srow talkrow">
                    <span className="time">{hhmm(t.starts_at)}</span>
                    {/* 제목을 누르면 수정 창이 열린다 (따로 "수정" 버튼을 두지 않는다) */}
                    <button className="title edit" onClick={() => setEdit({ kind: "talk", row: t, parent: s })}>
                      {t.title}
                      <span className="muted small"> · {t.speaker_user_name ? `발표자 ${t.speaker_user_name}` : t.speaker_name || "발표자 미정"}</span>
                    </button>
                    <button className="btn ghost small danger" onClick={() => setDel({ kind: "talk", row: t })} aria-label={`${t.title} 삭제`}>삭제</button>
                  </li>
                ))}
              </ul>
              <button className="btn ghost small" onClick={() => setEdit({ kind: "talk", parent: s })}>+ 발표</button>
            </div>
          ))}
          <button className="btn small" onClick={() => setEdit({ kind: "session", parent: r })}>+ 세션</button>
        </div>
      ))}

      {edit && <Editor slug={slug} edit={edit} days={days} speakers={speakers} onClose={() => setEdit(null)} onSaved={done} />}
      {del && <DeleteDialog slug={slug} target={del} onClose={() => setDel(null)} onDeleted={done} />}
    </section>
  );
}
