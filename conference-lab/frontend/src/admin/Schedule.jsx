// 관리 · 일정: 공통 일정, 호실 → 세션 → 발표. 추가·수정은 같은 입력 창, 삭제는 함께 지워질 건수를 보여 준 뒤 확인
import { useEffect, useState } from "react";
import { Heading } from "@astryxdesign/core/Heading";
import { Text } from "@astryxdesign/core/Text";
import { Button } from "@astryxdesign/core/Button";
import { Banner } from "@astryxdesign/core/Banner";
import { Skeleton } from "@astryxdesign/core/Skeleton";
import { Spinner } from "@astryxdesign/core/Spinner";
import { TextInput } from "@astryxdesign/core/TextInput";
import { TextArea } from "@astryxdesign/core/TextArea";
import { TimeInput } from "@astryxdesign/core/TimeInput";
import { Selector } from "@astryxdesign/core/Selector";
import { api, hhmm } from "../api.js";
import { Sheet } from "../ui/Sheet.jsx";
import { ErrorBanner, at, daysOf, errorText } from "./ui.jsx";

const KIND = {
  room: { path: "rooms", label: "호실" },
  session: { path: "sessions", label: "세션" },
  talk: { path: "talks", label: "발표" },
  event: { path: "events", label: "공통 일정" },
};
const PREVIEW_KO = [["sessions", "세션"], ["talks", "발표"], ["materials", "발표자료"], ["schedule_items", "참가자 일정"],
  ["notes", "참가자 노트"], ["analyses", "연구 연결 결과"]];
const EDIT_FORM_ID = "adm-edit-form";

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
  const set = (k) => (v) => setF((x) => ({ ...x, [k]: v ?? "" }));
  const k = KIND[kind];

  const submit = async (e) => {
    e.preventDefault();
    if (kind !== "room" && f.start && f.end && f.end <= f.start) {
      setError(`종료 시간(${f.end})은 시작 시간(${f.start})보다 늦어야 합니다. 종료 시간을 확인해 주세요.`);
      return;
    }
    if (kind === "talk" && f.start && f.end &&
        (f.start < hhmm(parent.starts_at) || f.end > hhmm(parent.ends_at))) {
      setError(`발표 시간은 세션 시간(${hhmm(parent.starts_at)}–${hhmm(parent.ends_at)}) 안에 있어야 합니다. 시작 시간과 종료 시간을 확인해 주세요.`);
      return;
    }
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
    <div className={withDay ? "adm-grid3" : "adm-grid2"}>
      {withDay && <Selector label="날짜" options={days.map((d) => ({ value: d, label: d }))} value={f.day} onChange={set("day")} width="100%" />}
      <TimeInput hourFormat="24h" label="시작" isRequired value={f.start || undefined} onChange={set("start")} width="100%" />
      <TimeInput hourFormat="24h" label="끝" isRequired value={f.end || undefined} onChange={set("end")} width="100%" />
    </div>
  );
  const speakerOptions = [{ value: "", label: "(연결 안 함)" }, ...speakers.map((m) => ({ value: String(m.id), label: `${m.name} · ${m.email}` }))];

  return (
    <Sheet isOpen onClose={onClose} title={`${k.label} ${row ? "수정" : "추가"}`} purpose="form" height="tall" width={560}
      subtitle={parent ? (kind === "session" ? `호실: ${parent.name || parent.code}` : `세션: ${parent.name} (${hhmm(parent.starts_at)}–${hhmm(parent.ends_at)})`) : undefined}
      footer={<>
        <Button variant="ghost" label="취소" onClick={onClose} />
        <Button type="submit" form={EDIT_FORM_ID} variant="primary" label={row ? "저장" : "추가"} />
      </>}>
      <form id={EDIT_FORM_ID} className="adm-form" onSubmit={submit}>
        {kind === "room" && (
          <>
            <div className="adm-grid2">
              <TextInput label="호실 코드" isRequired required value={f.code} onChange={set("code")} placeholder="101" width="100%" />
              <TextInput label="표시 이름" value={f.name} onChange={set("name")} placeholder="101호" width="100%" />
            </div>
            <div className="adm-grid2">
              <TextInput label="층" value={f.floor} onChange={set("floor")} placeholder="1층" width="100%" />
              <TextInput label="트랙" value={f.track} onChange={set("track")} width="100%" />
            </div>
          </>
        )}
        {kind === "session" && (<><TextInput label="세션 이름" isRequired required value={f.name} onChange={set("name")} width="100%" />{timeFields(true)}</>)}
        {kind === "event" && (
          <>
            <TextInput label="이름" isRequired required value={f.name} onChange={set("name")} placeholder="점심 식사" width="100%" />
            {timeFields(true)}
            <TextInput label="장소" value={f.place} onChange={set("place")} width="100%" />
          </>
        )}
        {kind === "talk" && (
          <>
            <TextInput label="제목" isRequired required value={f.title} onChange={set("title")} width="100%" />
            <TextInput label="부제" value={f.subtitle} onChange={set("subtitle")} width="100%" />
            {timeFields(false)}
            <div className="adm-grid2">
              <TextInput label="발표자 표시 이름" value={f.speaker_name} onChange={set("speaker_name")} width="100%" />
              <Selector label="발표자 계정" options={speakerOptions} value={String(f.speaker_user_id)} onChange={set("speaker_user_id")} width="100%" />
            </div>
            {speakers.length === 0 && <Text type="supporting">발표자 계정을 연결하려면 멤버 탭에서 발표자 역할을 먼저 줘야 함</Text>}
            <TextArea label="초록" rows={3} value={f.abstract} onChange={set("abstract")} width="100%" />
          </>
        )}
        <ErrorBanner error={error} />
      </form>
    </Sheet>
  );
}

// 지우면 함께 지워질 건수를 Banner로 보여 줘야 해서 AlertDialog(설명은 글자만) 대신 시트 + 삭제 버튼
function DeleteSheet({ slug, target, onClose, onDeleted }) {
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
    <Sheet isOpen onClose={onClose} title={`${k.label} 삭제`} height="hug" width={480}
      footer={<>
        <Button variant="ghost" label="취소" onClick={onClose} />
        <Button variant="destructive" label="삭제" onClick={confirm} isDisabled={!preview} />
      </>}>
      <p className="v4-t-body adm-p"><b>{target.row.title || target.row.name || target.row.code}</b>을(를) 삭제할까요? 되돌릴 수 없어요.</p>
      {!preview && !error && (
        <p className="adm-busy v4-t-meta v4-ink2" role="status">
          <span aria-hidden="true"><Spinner size="sm" shade="inherit" aria-label="" /></span>함께 지워질 항목을 세는 중…
        </p>
      )}
      {lost.length > 0 && (
        <div role="alert">
          <Banner status="warning" title={`함께 삭제됩니다: ${lost.map(([key, label]) => `${label} ${preview[key]}건`).join(", ")}`} />
        </div>
      )}
      <ErrorBanner error={error} />
    </Sheet>
  );
}

function RowActions({ onEdit, onDelete, label }) {
  return (
    <span className="adm-rowact">
      <Button variant="ghost" size="sm" label="수정" aria-label={`${label} 수정`} onClick={onEdit} />
      <Button variant="ghost" size="sm" label="삭제" aria-label={`${label} 삭제`} onClick={onDelete} />
    </span>
  );
}

function timeRange(row, withDate) {
  return `${withDate ? `${row.starts_at.slice(5, 10)} ` : ""}${hhmm(row.starts_at)}–${hhmm(row.ends_at)}`;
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

  if (error) return <ErrorBanner error={error} />;
  if (!data) return <div className="adm-skel" role="status" aria-label="불러오는 중"><Skeleton height={96} /><Skeleton height={160} /></div>;
  const days = daysOf(data.conference);

  return (
    <div className="v4-stack">
      <div className="adm-sechead">
        <Text type="supporting"><span className="v4-tnum">{data.conference.start_date} – {data.conference.end_date}</span> · 참가자 시간표는 첫날만 보여 줌</Text>
        <span className="adm-rowact">
          <Button variant="secondary" label="+ 공통 일정" onClick={() => setEdit({ kind: "event" })} />
          <Button variant="primary" label="+ 호실" onClick={() => setEdit({ kind: "room" })} />
        </span>
      </div>

      <section className="adm-card" aria-labelledby="adm-ev-h">
        <div className="adm-head">
          <Heading level={2} id="adm-ev-h">공통 일정</Heading>
          <Text type="supporting">개회·점심·초청강연처럼 모든 호실에 함께 보이는 일정</Text>
        </div>
        {data.common_events.length === 0 && <p className="adm-empty">없음</p>}
        {data.common_events.length > 0 && (
          <ul className="adm-list">
            {data.common_events.map((e) => (
              <li key={e.id} className="adm-srow">
                <span className="adm-time v4-t-meta">{timeRange(e, true)}</span>
                <span className="adm-title v4-t-body">{e.name}{e.place ? <span className="v4-t-meta v4-ink2"> · {e.place}</span> : null}</span>
                <RowActions label={e.name} onEdit={() => setEdit({ kind: "event", row: e })} onDelete={() => setDel({ kind: "event", row: e })} />
              </li>
            ))}
          </ul>
        )}
      </section>

      {data.rooms.length === 0 && <p className="adm-empty">호실 없음 · "+ 호실"로 발표장을 먼저 만듦</p>}
      {data.rooms.map((r) => (
        <section key={r.id} className="adm-card" aria-labelledby={`adm-room-${r.id}`}>
          <div className="adm-srow adm-roomhead">
            <span className="adm-title">
              <Heading level={2} id={`adm-room-${r.id}`}>{r.name || `${r.code}호`}</Heading>
              {(r.floor || r.track) && <span className="v4-t-meta v4-ink2">{[r.floor, r.track].filter(Boolean).join(" · ")}</span>}
            </span>
            <RowActions label={r.name || r.code} onEdit={() => setEdit({ kind: "room", row: r })} onDelete={() => setDel({ kind: "room", row: r })} />
          </div>
          {r.sessions.map((s) => (
            <div key={s.id} className="adm-sess">
              <div className="adm-srow">
                <span className="adm-time v4-t-meta">{timeRange(s, true)}</span>
                <span className="adm-title v4-t-row">{s.name}</span>
                <RowActions label={s.name} onEdit={() => setEdit({ kind: "session", row: s, parent: r })} onDelete={() => setDel({ kind: "session", row: s })} />
              </div>
              {s.talks.length > 0 && (
                <ul className="adm-list adm-talks">
                  {s.talks.map((t) => (
                    <li key={t.id} className="adm-srow">
                      <span className="adm-time v4-t-meta">{hhmm(t.starts_at)}</span>
                      {/* 제목을 누르면 수정 창이 열린다 (따로 "수정" 버튼을 두지 않는다) */}
                      <button type="button" className="adm-title adm-talkbtn" onClick={() => setEdit({ kind: "talk", row: t, parent: s })}>
                        <span className="v4-t-body">{t.title}</span>
                        <span className="v4-t-meta v4-ink2"> · {t.speaker_user_name ? `발표자 ${t.speaker_user_name}` : t.speaker_name || "발표자 미정"}</span>
                      </button>
                      <span className="adm-rowact">
                        <Button variant="ghost" size="sm" label="삭제" aria-label={`${t.title} 삭제`} onClick={() => setDel({ kind: "talk", row: t })} />
                      </span>
                    </li>
                  ))}
                </ul>
              )}
              <div className="adm-add"><Button variant="ghost" size="sm" label="+ 발표" onClick={() => setEdit({ kind: "talk", parent: s })} /></div>
            </div>
          ))}
          <div className="adm-add"><Button variant="secondary" size="sm" label="+ 세션" onClick={() => setEdit({ kind: "session", parent: r })} /></div>
        </section>
      ))}

      {edit && <Editor slug={slug} edit={edit} days={days} speakers={speakers} onClose={() => setEdit(null)} onSaved={done} />}
      {del && <DeleteSheet slug={slug} target={del} onClose={() => setDel(null)} onDeleted={done} />}
    </div>
  );
}
