// 관리 · 멤버: 목록, 역할 변경, 내보내기, 한 명 추가, CSV 일괄 등록
import { useEffect, useState } from "react";
import { api } from "../api.js";
import { ASSIGNABLE, ErrorBox, Modal, ROLE_KO, errorText } from "./ui.jsx";

const CSV_SAMPLE = "kim@example.com,김연구\nlee@example.com,이발표,speaker";

// 임시 비밀번호와 발송 결과는 이 화면에서만 표시한다.
function PasswordNotice({ created, onClose }) {
  if (!created.length) return null;
  return (
    <div className="info" role="status">
      <b>초대 처리 결과</b> · 임시 비밀번호는 지금만 볼 수 있어요.
      <ul className="pwlist">
        {created.map((c) => <li key={c.email}>
          {c.name} · {c.email}
          {c.temp_password && <> · <code>{c.temp_password}</code></>}
          <div className={c.mail?.status === "sent" ? "small" : "small warn"}>{c.mail?.message}</div>
          {!c.temp_password && <div className="small muted">기존 비밀번호로 로그인 · 비밀번호 변경 없음</div>}
        </li>)}
      </ul>
      <button className="btn small" onClick={onClose}>확인했어요</button>
    </div>
  );
}

function AddForm({ slug, onAdded }) {
  const [f, setF] = useState({ email: "", name: "", role: "attendee", send_email: true });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const submit = async (e) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    try {
      const r = await api("POST", `/api/admin/${slug}/members`, f);
      setF({ email: "", name: "", role: f.role, send_email: f.send_email });
      setError("");
      onAdded(r);
    } catch (err) {
      setError(err.status === 409 ? "이미 이 학회의 멤버예요." : errorText(err));
    } finally { setBusy(false); }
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
      <label className="mail-check"><input type="checkbox" checked={f.send_email} onChange={(e) => setF({ ...f, send_email: e.target.checked })} />초대 메일 보내기</label>
      <div className="actions"><button type="submit" className="btn primary" disabled={busy}>추가</button></div>
    </form>
  );
}

function CsvForm({ slug, onAdded }) {
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const [sendEmail, setSendEmail] = useState(true);
  const [busy, setBusy] = useState(false);
  const readFile = async (e) => {
    const file = e.target.files?.[0];
    if (file) setText(await file.text());
  };
  const submit = async (e) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    try {
      const rows = await api("POST", `/api/admin/${slug}/members/csv`, { text, send_email: sendEmail });
      setText("");
      setError("");
      onAdded(rows);
    } catch (err) {
      setError(err.status === 422 ? `아무도 등록하지 않았어요. 아래 행을 고쳐 다시 올려 주세요.\n${err.message}` : errorText(err));
    } finally { setBusy(false); }
  };
  return (
    <form className="card addform" onSubmit={submit}>
      <h2>CSV로 한 번에 등록</h2>
      <p className="muted small">헤더 없이 한 줄에 <code>이메일,이름,role</code> 순서로 입력하세요. role을 생략하거나 비우거나 null로 입력하면 참가자(attendee)로 등록됩니다. 역할은 organizer(주최자)·speaker(발표자)·attendee(참가자)이며, 한 행이라도 틀리면 아무도 등록하지 않습니다.</p>
      <label>CSV 파일<input type="file" accept=".csv,text/csv" onChange={readFile} /></label>
      <label>또는 직접 붙여넣기<textarea rows={4} value={text} onChange={(e) => setText(e.target.value)} placeholder={CSV_SAMPLE} /></label>
      <ErrorBox error={error} />
      <label className="mail-check"><input type="checkbox" checked={sendEmail} onChange={(e) => setSendEmail(e.target.checked)} />초대 메일 보내기</label>
      <div className="actions"><button type="submit" className="btn primary" disabled={busy || !text.trim()}>등록</button></div>
    </form>
  );
}

export default function Members({ slug, notify, onChanged }) {
  const [list, setList] = useState(null);
  const [error, setError] = useState("");
  const [created, setCreated] = useState([]);
  const [removing, setRemoving] = useState(null);
  const [inviting, setInviting] = useState(null);
  const [resetPassword, setResetPassword] = useState(false);
  const [sending, setSending] = useState(false);
  const [mailStatus, setMailStatus] = useState(null);
  const [query, setQuery] = useState("");
  const [roleFilter, setRoleFilter] = useState("");
  const clearFilters = () => { setQuery(""); setRoleFilter(""); };
  const normalize = (value) => (value || "").normalize("NFC").trim().toLowerCase();
  const filtered = (list || []).filter((member) =>
    (normalize(member.name).includes(normalize(query)) || normalize(member.email).includes(normalize(query))) &&
    (!roleFilter || (member.roles || [member.role]).includes(roleFilter)));
  const filtering = !!(query || roleFilter);
  const [hostChange, setHostChange] = useState(null); // { m, role }: 세션 호스트의 역할을 바꾸기 전에 확인

  const load = async () => {
    try {
      const [rows, mail] = await Promise.all([api("GET", `/api/admin/${slug}/members`), api("GET", `/api/admin/${slug}/mail-status`)]);
      setList(rows);
      setMailStatus(mail);
      setError("");
    } catch (e) {
      setError(errorText(e));
    }
  };
  useEffect(() => {
    clearFilters();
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
    setCreated(list);
    notify(`${list.length}명을 추가했어요`);
    await load();
  };

  const invite = async () => {
    if (sending) return;
    setSending(true);
    try {
      const r = await api("POST", `/api/admin/${slug}/members/${inviting.id}/invite`, { reset_password: resetPassword });
      setCreated([{ ...r, ...r.user }]);
      setInviting(null);
      await load();
    } catch (e) { notify(errorText(e)); }
    finally { setSending(false); }
  };

  return (
    <section>
      <ErrorBox error={error} />
      {mailStatus && <div className="info small">{mailStatus.message}{mailStatus.public_url && <> · 접속 주소: {mailStatus.public_url}</>}</div>}
      <PasswordNotice created={created} onClose={() => setCreated([])} />
      <div className="member-heading">
        <h2 aria-live="polite">멤버 {list ? `(${filtered.length}/${list.length})` : ""}</h2>
        <div className="member-filters" role="search" aria-label="멤버 검색">
          <input type="search" aria-label="이름 또는 이메일 검색" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="이름 또는 이메일 검색" />
          <select aria-label="역할별 표시" value={roleFilter} onChange={(e) => setRoleFilter(e.target.value)}>
            <option value="">전체 역할</option>
            {Object.entries(ROLE_KO).map(([role, label]) => <option key={role} value={role}>{label}</option>)}
          </select>
          <button className="btn ghost small" disabled={!filtering} onClick={clearFilters} aria-label="검색 초기화">초기화</button>
        </div>
      </div>
      {list && filtered.length === 0 && <div className="info">{list.length ? "검색 조건에 맞는 멤버가 없어요." : "등록된 멤버가 없어요."}</div>}
      <ul className="mlist">
        {filtered.map((m) => (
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
            <div className="rowact">
              <button className="btn ghost small" onClick={() => { setInviting(m); setResetPassword(false); }}>초대 메일 다시 보내기</button>
              <button className="btn ghost danger" onClick={() => setRemoving(m)}>내보내기</button>
            </div>
          </li>
        ))}
      </ul>
      <AddForm slug={slug} onAdded={added} />
      <CsvForm slug={slug} onAdded={added} />
      {inviting && (
        <Modal title="초대 메일 보내기" onClose={() => { if (!sending) setInviting(null); }}>
          <p>{inviting.name} · {inviting.email}로 초대 메일을 보냅니다.</p>
          {inviting.can_reissue_password ? (
            <label className="mail-check"><input type="checkbox" checked={resetPassword} disabled={sending} onChange={(e) => setResetPassword(e.target.checked)} />임시 비밀번호도 새로 발급</label>
          ) : <p>기존 계정 또는 다른 학회에서도 쓰는 계정은 비밀번호를 바꾸지 않습니다.</p>}
          {resetPassword && <p>기존 비밀번호는 더 이상 사용할 수 없습니다. 메일이 실패해도 새 비밀번호는 화면에 한 번 표시됩니다.</p>}
          <div className="actions">
            <button className="btn ghost" disabled={sending} onClick={() => setInviting(null)}>취소</button>
            <button className="btn primary" disabled={sending} onClick={invite}>{sending ? "보내는 중…" : "보내기"}</button>
          </div>
        </Modal>
      )}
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
