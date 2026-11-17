// #/ 내 학회 목록 · 새 학회 만들기 · 참가 코드로 입장
import { useEffect, useState } from "react";
import { api } from "../api.js";
import { ErrorBox, Modal, ROLE_KO, errorText } from "./ui.jsx";

function CreateDialog({ onClose, onCreated }) {
  const [f, setF] = useState({ name: "", slug: "", start_date: "", end_date: "", venue: "", address: "" });
  const [error, setError] = useState("");
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });

  const submit = async (e) => {
    e.preventDefault();
    try {
      const conf = await api("POST", "/api/conferences", f);
      onCreated(conf);
    } catch (err) {
      setError(errorText(err));
    }
  };

  return (
    <Modal title="새 학회 만들기" onClose={onClose}>
      <form onSubmit={submit}>
        <label>학회 이름<input required value={f.name} onChange={set("name")} /></label>
        <label>주소에 쓸 이름 (영문 소문자·숫자·하이픈)
          <input required value={f.slug} onChange={set("slug")} pattern="[a-z0-9][a-z0-9\-]{1,39}" placeholder="lab-seminar-2026" />
        </label>
        <div className="grid2">
          <label>시작일<input required type="date" value={f.start_date} onChange={set("start_date")} /></label>
          <label>종료일<input required type="date" value={f.end_date} min={f.start_date} onChange={set("end_date")} /></label>
        </div>
        <label>장소<input value={f.venue} onChange={set("venue")} /></label>
        <label>주소<input value={f.address} onChange={set("address")} /></label>
        <ErrorBox error={error} />
        <div className="actions">
          <button type="button" className="btn ghost" onClick={onClose}>취소</button>
          <button type="submit" className="btn primary">만들기</button>
        </div>
      </form>
    </Modal>
  );
}

// 카드 왼쪽 위 배지: 영문 약자(ACL 2026 → ACL) 또는 첫 두 글자
function badgeText(name) {
  const latin = name.match(/[A-Z]{2,4}/);
  return latin ? latin[0] : name.replace(/\s/g, "").slice(0, 2);
}

export default function ConferenceList({ notify }) {
  const [list, setList] = useState(null);
  const [error, setError] = useState("");
  const [creating, setCreating] = useState(false);
  const [code, setCode] = useState("");
  const [joinError, setJoinError] = useState("");

  const load = async () => {
    try {
      setList(await api("GET", "/api/conferences"));
    } catch (e) {
      setError(errorText(e));
    }
  };
  useEffect(() => {
    void load();
  }, []);

  const join = async (e) => {
    e.preventDefault();
    try {
      const conf = await api("POST", "/api/conferences/join", { code });
      setJoinError("");
      notify(`${conf.name}에 참가했어요`);
      window.location.hash = `#/c/${conf.slug}/`;
    } catch (err) {
      setJoinError(err.status === 404 ? "참가 코드를 찾을 수 없음 · 받은 코드를 다시 확인" : errorText(err));
    }
  };

  return (
    <main>
      <div className="pagehead landing-h">
        <div>
          <h1>내 학회</h1>
          <p>학회 링크·참가 코드로 들어오거나 직접 학회를 열 수 있음</p>
        </div>
        <button className="btn primary" onClick={() => setCreating(true)}>+ 새 학회 만들기</button>
      </div>
      <ErrorBox error={error} />
      {list && list.length === 0 && <div className="info">아직 속한 학회 없음 · 새 학회를 만들거나 참가 코드로 입장</div>}
      <div className="conf-grid">
        {(list || []).map((c) => (
          <a key={c.id} className="card conf conf-card" href={`#/c/${c.slug}/`}>
            <div className="badge" aria-hidden="true">{badgeText(c.name)}</div>
            <h3>{c.name}</h3>
            <div className="meta">{c.start_date} – {c.end_date}{c.venue ? <><br />{c.venue}</> : null}</div>
            <div className="foot">{c.roles.map((r) => <span key={r} className={`tag ${r === "organizer" ? "mat" : ""}`}>{ROLE_KO[r] || r}</span>)}</div>
          </a>
        ))}
      </div>
      <form className="card joinform" onSubmit={join}>
        <label>참가 코드로 입장
          <input value={code} onChange={(e) => { setCode(e.target.value.toUpperCase()); setJoinError(""); }} placeholder="예: K7M2Q9XR" maxLength={8} required
            aria-invalid={joinError ? "true" : undefined} aria-describedby={joinError ? "join-error" : undefined} />
        </label>
        <button type="submit" className="btn">입장</button>
        {joinError && <p id="join-error" className="field-error" role="alert">{joinError}</p>}
      </form>
      {creating && (
        <CreateDialog onClose={() => setCreating(false)} onCreated={(conf) => {
          setCreating(false);
          notify("학회를 만들었어요. 멤버와 일정을 추가해 보세요");
          window.location.hash = `#/c/${conf.slug}/admin/schedule`;
        }} />
      )}
    </main>
  );
}
