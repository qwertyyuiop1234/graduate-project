// 관리 · 멤버: 목록, 역할 변경, 내보내기, 한 명 추가, CSV 일괄 등록
import { useEffect, useState } from "react";
import { Heading } from "@astryxdesign/core/Heading";
import { Text } from "@astryxdesign/core/Text";
import { Button } from "@astryxdesign/core/Button";
import { Banner } from "@astryxdesign/core/Banner";
import { Skeleton } from "@astryxdesign/core/Skeleton";
import { Token } from "@astryxdesign/core/Token";
import { TextInput } from "@astryxdesign/core/TextInput";
import { TextArea } from "@astryxdesign/core/TextArea";
import { Selector } from "@astryxdesign/core/Selector";
import { CheckboxInput } from "@astryxdesign/core/CheckboxInput";
import { FileInput } from "@astryxdesign/core/FileInput";
import { AlertDialog } from "@astryxdesign/core/AlertDialog";
import { api } from "../api.js";
import { Sheet } from "../ui/Sheet.jsx";
import { ASSIGNABLE, ErrorBanner, ROLE_KO, errorText } from "./ui.jsx";

const CSV_SAMPLE = "kim@example.com,김연구\nlee@example.com,이발표,speaker";
const ROLE_OPTIONS = ASSIGNABLE.map((r) => ({ value: r, label: ROLE_KO[r] }));
const FILTER_OPTIONS = [{ value: "", label: "전체 역할" }, ...Object.entries(ROLE_KO).map(([value, label]) => ({ value, label }))];

// 임시 비밀번호와 발송 결과는 이 화면에서만 표시한다.
function PasswordNotice({ created, onClose }) {
  if (!created.length) return null;
  return (
    <div className="adm-notice" role="status">
      <Banner status="info" title="초대 처리 결과" description="임시 비밀번호는 지금만 볼 수 있어요." collapsible={false}
        endContent={<Button size="sm" variant="secondary" label="확인했어요" onClick={onClose} />}>
        <ul className="adm-pwlist">
          {created.map((c) => <li key={c.email}>
            <span className="v4-t-row">{c.name}</span> · {c.email}
            {c.temp_password && <> · <code className="adm-code">{c.temp_password}</code></>}
            <div className={`v4-t-meta ${c.mail?.status === "sent" ? "v4-ink2" : "adm-warn"}`}>{c.mail?.message}</div>
            {!c.temp_password && <div className="v4-t-meta v4-ink2">기존 비밀번호로 로그인 · 비밀번호 변경 없음</div>}
          </li>)}
        </ul>
      </Banner>
    </div>
  );
}

function AddForm({ slug, onAdded }) {
  const [f, setF] = useState({ email: "", name: "", role: "attendee", send_email: true });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k) => (v) => setF((x) => ({ ...x, [k]: v ?? "" }));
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
    <form className="adm-card adm-form" onSubmit={submit} aria-labelledby="adm-add-h">
      <div className="adm-head">
        <Heading level={2} id="adm-add-h">멤버 추가</Heading>
        <Text type="supporting">가입된 이메일이면 그 계정을 연결하고, 없으면 임시 비밀번호로 계정을 만듦</Text>
      </div>
      <div className="adm-grid3">
        <TextInput type="email" label="이메일" isRequired required autoComplete="off" value={f.email} onChange={set("email")} width="100%" />
        <TextInput label="이름" isRequired required autoComplete="off" value={f.name} onChange={set("name")} width="100%" />
        <Selector label="역할" options={ROLE_OPTIONS} value={f.role} onChange={set("role")} width="100%" />
      </div>
      <ErrorBanner error={error} />
      <CheckboxInput label="초대 메일 보내기" value={f.send_email} onChange={(v) => setF((x) => ({ ...x, send_email: v }))} />
      <div className="adm-actions"><Button type="submit" variant="primary" label="추가" isDisabled={busy} /></div>
    </form>
  );
}

function CsvForm({ slug, onAdded }) {
  const [text, setText] = useState("");
  const [file, setFile] = useState(null);
  const [error, setError] = useState("");
  const [sendEmail, setSendEmail] = useState(true);
  const [busy, setBusy] = useState(false);
  const readFile = async (picked) => {
    setFile(picked);
    if (picked) setText(await picked.text());
  };
  const submit = async (e) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    try {
      const rows = await api("POST", `/api/admin/${slug}/members/csv`, { text, send_email: sendEmail });
      setText("");
      setFile(null);
      setError("");
      onAdded(rows);
    } catch (err) {
      setError(err.status === 422 ? `아무도 등록하지 않았어요. 아래 행을 고쳐 다시 올려 주세요.\n${err.message}` : errorText(err));
    } finally { setBusy(false); }
  };
  return (
    <form className="adm-card adm-form" onSubmit={submit} aria-labelledby="adm-csv-h">
      <div className="adm-head">
        <Heading level={2} id="adm-csv-h">CSV로 한 번에 등록</Heading>
        <Text type="supporting">헤더 없이 한 줄에 <code className="adm-code">이메일,이름,role</code> 순서로 입력하세요. role을 생략하거나 비우거나 null로 입력하면 참가자(attendee)로 등록됩니다. 역할은 organizer(주최자)·speaker(발표자)·attendee(참가자)이며, 한 행이라도 틀리면 아무도 등록하지 않습니다.</Text>
      </div>
      <FileInput label="CSV 파일" mode="input" accept=".csv,text/csv" value={file} onChange={readFile} width="100%" />
      <TextArea label="또는 직접 붙여넣기" rows={4} value={text} onChange={setText} placeholder={CSV_SAMPLE} width="100%" />
      <ErrorBanner error={error} />
      <CheckboxInput label="초대 메일 보내기" value={sendEmail} onChange={setSendEmail} />
      <div className="adm-actions"><Button type="submit" variant="primary" label="등록" isDisabled={busy || !text.trim()} /></div>
    </form>
  );
}

function InviteSheet({ member, resetPassword, sending, onReset, onSend, onClose }) {
  if (!member) return <Sheet isOpen={false} onClose={onClose} title="초대 메일 보내기">{null}</Sheet>;
  return (
    <Sheet isOpen onClose={onClose} title="초대 메일 보내기" purpose="form" height="hug"
      footer={<>
        <Button variant="ghost" label="취소" isDisabled={sending} onClick={onClose} />
        <Button variant="primary" label={sending ? "보내는 중…" : "보내기"} isDisabled={sending} onClick={onSend} />
      </>}>
      <p className="v4-t-body adm-p">{member.name} · {member.email}로 초대 메일을 보냅니다.</p>
      {member.can_reissue_password ? (
        <CheckboxInput label="임시 비밀번호도 새로 발급" value={resetPassword} isDisabled={sending} onChange={onReset} />
      ) : <p className="v4-t-body adm-p">기존 계정 또는 다른 학회에서도 쓰는 계정은 비밀번호를 바꾸지 않습니다.</p>}
      {resetPassword && <p className="v4-t-body adm-p">기존 비밀번호는 더 이상 사용할 수 없습니다. 메일이 실패해도 새 비밀번호는 화면에 한 번 표시됩니다.</p>}
    </Sheet>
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
    <div className="v4-stack">
      <ErrorBanner error={error} />
      {mailStatus && <Banner status="info" title={mailStatus.message} description={mailStatus.public_url ? `접속 주소: ${mailStatus.public_url}` : undefined} />}
      <PasswordNotice created={created} onClose={() => setCreated([])} />
      <section className="adm-card" aria-labelledby="adm-mem-h">
        <div className="adm-sechead">
          <Heading level={2} id="adm-mem-h"><span aria-live="polite">멤버 {list ? <span className="v4-tnum">({filtered.length}/{list.length})</span> : ""}</span></Heading>
          <div className="adm-filters" role="search" aria-label="멤버 검색">
            <TextInput type="search" label="이름 또는 이메일 검색" isLabelHidden value={query} onChange={(v) => setQuery(v ?? "")}
              placeholder="이름 또는 이메일 검색" width="100%" />
            <Selector label="역할별 표시" isLabelHidden options={FILTER_OPTIONS} value={roleFilter} onChange={(v) => setRoleFilter(v ?? "")} width="100%" />
            <Button variant="ghost" label="초기화" aria-label="검색 초기화" isDisabled={!filtering} onClick={clearFilters} />
          </div>
        </div>
        {!list && !error && <div className="adm-skel" role="status" aria-label="불러오는 중"><Skeleton height={56} /><Skeleton height={56} /></div>}
        {list && filtered.length === 0 && <p className="adm-empty">{list.length ? "검색 조건에 맞는 멤버가 없어요." : "등록된 멤버가 없어요."}</p>}
        {filtered.length > 0 && (
          <ul className="adm-list">
            {filtered.map((m) => (
              <li key={m.id} className="adm-mrow">
                <div className="adm-who">
                  <span className="adm-name">
                    <span className="v4-t-row">{m.name}</span>
                    {(m.roles || [m.role]).map((r) => <Token key={r} size="sm" color={r === "organizer" ? "blue" : "gray"} label={ROLE_KO[r] || r} />)}
                  </span>
                  <span className="v4-t-meta v4-ink2 adm-email">{m.email}{m.talk_ids.length ? ` · 발표 ${m.talk_ids.length}개` : ""}</span>
                </div>
                <div className="adm-rowact">
                  <Selector label={`${m.name} 역할`} isLabelHidden width={140} value={m.role}
                    options={m.role === "host" ? [{ value: "host", label: ROLE_KO.host, disabled: true }, ...ROLE_OPTIONS] : ROLE_OPTIONS}
                    onChange={(role) => (m.role === "host" ? setHostChange({ m, role }) : changeRole(m, role))} />
                  <Button variant="ghost" size="sm" label="초대 메일 다시 보내기" onClick={() => { setInviting(m); setResetPassword(false); }} />
                  <Button variant="ghost" size="sm" label="내보내기" onClick={() => setRemoving(m)} />
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
      <AddForm slug={slug} onAdded={added} />
      <CsvForm slug={slug} onAdded={added} />
      <InviteSheet member={inviting} resetPassword={resetPassword} sending={sending} onReset={setResetPassword} onSend={invite}
        onClose={() => { if (!sending) setInviting(null); }} />
      <AlertDialog isOpen={!!removing} onOpenChange={(o) => !o && setRemoving(null)} title="학회에서 내보내기"
        description={removing ? `${removing.name} (${removing.email})을(를) 이 학회에서 내보낼까요? 역할과 발표자 연결만 지움 · 계정과 그 사람이 쓴 노트·일정은 남음` : ""}
        cancelLabel="취소" actionLabel="내보내기" onAction={remove} />
      <AlertDialog isOpen={!!hostChange} onOpenChange={(o) => !o && setHostChange(null)}
        title={hostChange ? `${hostChange.m.name}의 세션 호스트 역할을 바꿀까요?` : "세션 호스트 역할 바꾸기"}
        description={hostChange ? `${ROLE_KO[hostChange.role]}(으)로 바꿈 · 이 화면에서는 세션 호스트를 다시 줄 수 없음.` : ""}
        cancelLabel="취소" actionLabel="역할 바꾸기" onAction={() => changeRole(hostChange.m, hostChange.role)} />
    </div>
  );
}
