// 학회 입장 (로그인 · 참가 코드, 명세 §3.1). QR 링크로 들어오면 참가 코드가 미리 채워진다 (#/?code=… 또는 #/?join=…).
// - 휴대폰은 바탕 위에 바로, 데스크톱은 가운데 440px 카드.
// - 오류는 위에 한 줄(⚠ + 글자, role=alert)로 알리고, 다시 고칠 칸으로 포커스를 옮긴다.
// - 참가 코드가 틀리면 로그인은 된 상태로 내 학회 목록의 참가 코드 칸에 코드를 남기고 '참가 코드가 맞지 않음'을 보여 준다.
// 로그인 세션은 서버가 httpOnly 쿠키로 관리한다 (권한 검사는 서버, AGENTS.md §3).
import "./login.css";
import { useState } from "react";
import { TextInput } from "@astryxdesign/core/TextInput";
import { Button } from "@astryxdesign/core/Button";
import { List, ListItem } from "@astryxdesign/core/List";
import { api } from "./api.js";
import { Ico, parseHash, useIsPhone } from "./ui/index.js";

// 가상 계정 (backend/conflab_db/seed.py). 실제 사용자 계정이 아니다.
const ACCOUNTS = [
  ["attendee@example.com", "참가자 (가상)"],
  ["host@example.com", "세션 호스트 (가상)"],
  ["organizer@example.com", "주최자 (가상)"],
];

const focusField = (id) => window.requestAnimationFrame(() => {
  const el = document.getElementById(id);
  if (el) {
    el.focus();
    el.select?.();
  }
});

export default function Login({ onDone }) {
  const phone = useIsPhone();
  const q = parseHash().query;
  const initialCode = /^[A-Z0-9]{4,8}$/i.test(q.code || q.join || "") ? (q.code || q.join).toUpperCase() : "";
  const [email, setEmail] = useState(ACCOUNTS[0][0]);
  const [password, setPassword] = useState("");
  const [code, setCode] = useState(initialCode);
  const [error, setError] = useState(null); // {msg, field}
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    if (busy) return;
    if (!email.trim() || !password) {
      const field = !email.trim() ? "email" : "password";
      setError({ msg: field === "email" ? "이메일을 입력함" : "비밀번호를 입력함", field });
      focusField(field);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await api("POST", "/api/login", { email: email.trim(), password });
    } catch (err) {
      setBusy(false);
      if (err.status === 401) {
        setError({ msg: "이메일 또는 비밀번호가 맞지 않음", field: "password", both: true });
        focusField("password");
      } else {
        setError({ msg: `입장하지 못함 · ${err.message} · 다시 시도`, field: null });
      }
      return;
    }
    if (code) {
      try {
        const conf = await api("POST", "/api/conferences/join", { code });
        window.location.hash = `#/c/${conf.slug}/`;
      } catch {
        // 로그인은 됐다: 내 학회 목록의 참가 코드 칸에 코드를 남기고 '참가 코드가 맞지 않음'을 보여 준다
        window.location.hash = `#/?join=1&bad=1&code=${encodeURIComponent(code)}`;
      }
    }
    setBusy(false);
    onDone();
  };

  // 401이면 두 칸 모두, 빈 칸이면 그 칸만 빨간 테두리 (글자는 위 한 줄이 맡는다)
  const invalid = (field) => (error && (error.field === field || (error.both && field !== "join-code")) ? { type: "error" } : undefined);

  return (
    <main className="v4-main lg-page">
      <div className="lg-card">
        <p className="lg-eyebrow">Conference Lab</p>
        <h1 className="v4-t-title">학회 입장</h1>
        {error && <p className="lg-err" role="alert"><Ico name="warn" /><span>{error.msg}</span></p>}
        <form className="lg-form" onSubmit={submit} noValidate>
          <TextInput id="email" label="이메일" type="email" autoComplete="username" inputMode="email" value={email} width="100%"
            hasAutoCorrect={false} autoCapitalize="none" status={invalid("email")}
            onChange={(v) => { setEmail(v); setError(null); }} />
          <TextInput id="password" label="비밀번호" type="password" autoComplete="current-password" value={password} width="100%"
            status={invalid("password")} onChange={(v) => { setPassword(v); setError(null); }} />
          <TextInput id="join-code" label="참가 코드" description="QR로 들어오면 자동으로 채워짐" isOptional value={code} width="100%"
            autoComplete="off" autoCapitalize="characters" hasAutoCorrect={false} hasSpellCheck={false}
            onChange={(v) => setCode(v.toUpperCase().replace(/\s/g, "").slice(0, 8))} />
          <Button type="submit" variant="primary" size="lg" label={busy ? "입장 중" : "입장"} isLoading={busy} width="100%" />
        </form>
        <p className="lg-note">이 데모는 가상 데이터로 만듦</p>
        <section className="lg-demo" aria-labelledby="lg-demo-h">
          <h2 id="lg-demo-h" className="lg-demo-h">가상 계정 · 누르면 이메일이 입력됨</h2>
          {/* 휴대폰은 줄 높이를 터치 영역 44 이상으로 (§4.3) */}
          <List density={phone ? "balanced" : "compact"} hasDividers edge="flush">
            {ACCOUNTS.map(([e, label]) => (
              <ListItem key={e} label={label} description={e} onClick={() => { setEmail(e); setError(null); focusField("password"); }}
                endContent={email === e ? <span className="lg-picked">선택됨</span> : null} />
            ))}
          </List>
        </section>
      </div>
    </main>
  );
}
