import { useState } from "react";
import { api } from "./api.js";

// 가상 계정 (backend/conflab_db/seed.py). 실제 사용자 계정이 아니다.
const ACCOUNTS = [
  ["attendee@example.com", "참가자 (가상)"],
  ["host@example.com", "세션 호스트 (가상)"],
  ["organizer@example.com", "주최자 (가상)"],
];

export default function Login({ onDone }) {
  const [email, setEmail] = useState(ACCOUNTS[0][0]);
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");

  const submit = async (e) => {
    e.preventDefault();
    try {
      await api("POST", "/api/login", { email, password });
      onDone();
    } catch (err) {
      setError(err.status === 401 ? "이메일 또는 비밀번호가 맞지 않음" : err.message);
    }
  };

  return (
    <main className="login">
      <h1>로그인</h1>
      <p className="muted">가상 학회 데모 계정으로 들어갑니다. 비밀번호는 seed 문서(backend/README.md)에 있습니다.</p>
      <form onSubmit={submit}>
        <label>이메일<input id="email" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} /></label>
        <label>비밀번호<input id="password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} /></label>
        {error && <div className="info warn">{error}</div>}
        <button className="btn primary block" type="submit">로그인</button>
      </form>
      <div className="accounts">
        <span className="small muted">가상 계정 (누르면 이메일이 입력됨)</span>
        {ACCOUNTS.map(([e, label]) => (
          <button key={e} type="button" className="btn" onClick={() => setEmail(e)}>{label}<span>{e}</span></button>
        ))}
      </div>
    </main>
  );
}
