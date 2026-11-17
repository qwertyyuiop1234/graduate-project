// 관리 · 멤버: 목록, 역할 변경, 내보내기, 한 명 추가, CSV 일괄 등록
import { useEffect, useState } from "react";
import { api } from "../api.js";
import { ASSIGNABLE, ErrorBox, Modal, ROLE_KO, errorText } from "./ui.jsx";

const CSV_SAMPLE = "email,name,role\nkim@example.com,김연구,attendee\nlee@example.com,이발표,speaker";

// 새로 만든 계정의 임시 비밀번호. 지금 한 번만 볼 수 있다
function PasswordNotice({ created, onClose }) {
  if (!created.length) return null;
  return (
    <div className="info ok" role="status">
      <b>새 계정 {created.length}개를 만들었어요.</b> 임시 비밀번호는 지금만 볼 수 있으니 당사자에게 전달하세요.
      <ul className="pwlist">
        {created.map((c) => <li key={c.email}>{c.name} · {c.email} · <code>{c.temp_password}</code></li>)}
      </ul>
      <button className="btn small" onClick={onClose}>확인했어요</button>
    </div>
  );
}

function AddForm({ slug, onAdded }) {
  const [f, setF] = useState({ email: "", name: "", role: "attendee" });
  const [error, setError] = useState("");
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const submit = async (e) => {
    e.preventDefault();
    try {
      const r = await api("POST", `/api/admin/${slug}/members`, f);
      setF({ email: "", name: "", role: f.role });
      setError("");
      onAdded(r);
    } catch (err) {
      setError(err.status === 409 ? "이미 이 학회의 멤버예요." : errorText(err));
    }
  };
  return (
    <form className="card addform" onSubmit={submit}>
      <h2>멤버 추가</h2>
      <p className="muted small">가입된 이메일이면 그 계정을 연결하고, 없으면 임시 비밀번호로 계정을 만듦</p>
      <div className="grid3">
        <label>이메일<input type="email" required value={f.email} onChange={set("email")} /></label>
        <label>이름<input required value={f.name} onChange={set("name")} /></label>
        <label>역할
          <select value={f.role} onChange={set("role")}>
            {ASSIGNABLE.map((r) => <option key={r} value={r}>{ROLE_KO[r]}</option>)}
          </select>
        </label>
      </div>
      <ErrorBox error={error} />
      <div className="actions"><button type="submit" className="btn primary">추가</button></div>
    </form>
  );
}

function CsvForm({ slug, onAdded }) {
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const readFile = async (e) => {
    const file = e.target.files?.[0];
    if (file) setText(await file.text());
  };
  const submit = async (e) => {
    e.preventDefault();
    try {
      const rows = await api("POST", `/api/admin/${slug}/members/csv`, { text });
      setText("");
      setError("");
      onAdded(rows);
    } catch (err) {
      setError(err.status === 422 ? `아무도 등록하지 않았어요. 아래 행을 고쳐 다시 올려 주세요.\n${err.message}` : errorText(err));
    }
  };
  return (
    <form className="card addform" onSubmit={submit}>
      <h2>CSV로 한 번에 등록</h2>
      <p className="muted small">첫 줄은 <code>email,name,role</code>. 역할은 organizer(주최자)·speaker(발표자)·attendee(참가자). 한 행이라도 틀리면 아무도 등록하지 않음</p>
      <label>CSV 파일<input type="file" accept=".csv,text/csv" onChange={readFile} /></label>
      <label>또는 직접 붙여넣기<textarea rows={4} value={text} onChange={(e) => setText(e.target.value)} placeholder={CSV_SAMPLE} /></label>
      <ErrorBox error={error} />
      <div className="actions"><button type="submit" className="btn primary" disabled={!text.trim()}>등록</button></div>
    </form>
  );
}

export default function Members({ slug, notify, onChanged }) {
  const [list, setList] = useState(null);
  const [error, setError] = useState("");
  const [created, setCreated] = useState([]);
  const [removing, setRemoving] = useState(null);
  const [hostChange, setHostChange] = useState(null); // { m, role }: 세션 호스트의 역할을 바꾸기 전에 확인

  const load = async () => {
    try {
      setList(await api("GET", `/api/admin/${slug}/members`));
      setError("");
    } catch (e) {
      setError(errorText(e));
    }
  };
  useEffect(() => {
    void load();
  }, [slug]); // eslint-disable-line react-hooks/exhaustive-deps

  const changeRole = async (m, role) => {
    setHostChange(null);
    try {
      await api("PUT", `/api/admin/${slug}/members/${m.id}`, { role });
      notify(`${m.name}: ${ROLE_KO[role]}(으)로 바꿨어요`);
      await load();
      await onChanged();
    } catch (e) {
      notify(e.status === 409 ? "주최자가 한 명뿐이라 바꿀 수 없어요" : errorText(e), "error");
      await load();
    }
  };

  const remove = async () => {
    const m = removing;
    setRemoving(null);
    try {
      await api("DELETE", `/api/admin/${slug}/members/${m.id}`);
      notify(`${m.name}을(를) 학회에서 내보냈어요`);
      await load();
      await onChanged();
    } catch (e) {
      notify(e.status === 409 ? "주최자가 한 명뿐이라 내보낼 수 없어요" : errorText(e), "error");
    }
  };

  const added = async (rows) => {
    const list = Array.isArray(rows) ? rows : [{ ...rows, email: rows.user.email, name: rows.user.name }];
    setCreated(list.filter((r) => r.temp_password));
    notify(`${list.length}명을 추가했어요`);
    await load();
  };

  return (
    <section>
      <ErrorBox error={error} />
      <PasswordNotice created={created} onClose={() => setCreated([])} />
      <h2>멤버 {list ? `(${list.length})` : ""}</h2>
      <ul className="mlist">
        {(list || []).map((m) => (
          <li key={m.id} className="mrow">
            <div className="who">
              <b>{m.name}</b>
              <span className="muted small">{m.email}{m.talk_ids.length ? ` · 발표 ${m.talk_ids.length}개` : ""}</span>
            </div>
            <label className="sr-label">
              <span className="sr">{m.name} 역할</span>
              <select value={m.role} onChange={(e) => (m.role === "host" ? setHostChange({ m, role: e.target.value }) : changeRole(m, e.target.value))}>
                {m.role === "host" && <option value="host" disabled>{ROLE_KO.host}</option>}
                {ASSIGNABLE.map((r) => <option key={r} value={r}>{ROLE_KO[r]}</option>)}
              </select>
            </label>
            <button className="btn ghost danger" onClick={() => setRemoving(m)}>내보내기</button>
          </li>
        ))}
      </ul>
      <AddForm slug={slug} onAdded={added} />
      <CsvForm slug={slug} onAdded={added} />
      {removing && (
        <Modal title="학회에서 내보내기" onClose={() => setRemoving(null)}>
          <p><b>{removing.name}</b> ({removing.email})을(를) 이 학회에서 내보낼까요?</p>
          <p className="muted small">역할과 발표자 연결만 지움 · 계정과 그 사람이 쓴 노트·일정은 남음</p>
          <div className="actions">
            <button className="btn ghost" onClick={() => setRemoving(null)}>취소</button>
            <button className="btn danger-fill" onClick={remove}>내보내기</button>
          </div>
        </Modal>
      )}
      {hostChange && (
        <Modal title={`${hostChange.m.name}의 세션 호스트 역할을 바꿀까요?`} onClose={() => setHostChange(null)}>
          <p>{ROLE_KO[hostChange.role]}(으)로 바꿈 · 이 화면에서는 세션 호스트를 다시 줄 수 없음.</p>
          <div className="actions">
            <button className="btn ghost" onClick={() => setHostChange(null)}>취소</button>
            <button className="btn danger-fill" onClick={() => changeRole(hostChange.m, hostChange.role)}>역할 바꾸기</button>
          </div>
        </Modal>
      )}
    </section>
  );
}
