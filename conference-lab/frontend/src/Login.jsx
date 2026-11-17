// 학회 입장 (로그인 · 참가 코드). QR 링크로 들어오면 참가 코드가 미리 채워진다 (#/?code=… 또는 #/?join=…)
import { useState } from "react";
import { Card } from "@astryxdesign/core/Card";
import { VStack } from "@astryxdesign/core/VStack";
import { Heading } from "@astryxdesign/core/Heading";
import { Text } from "@astryxdesign/core/Text";
import { TextInput } from "@astryxdesign/core/TextInput";
import { Button } from "@astryxdesign/core/Button";
import { List, ListItem } from "@astryxdesign/core/List";
import { Divider } from "@astryxdesign/core/Divider";
import { api } from "./api.js";
import { parseHash } from "./ui/route.js";

// 가상 계정 (backend/conflab_db/seed.py). 실제 사용자 계정이 아니다.
const ACCOUNTS = [
  ["attendee@example.com", "참가자 (가상)"],
  ["host@example.com", "세션 호스트 (가상)"],
  ["organizer@example.com", "주최자 (가상)"],
];

export default function Login({ onDone }) {
  const q = parseHash().query;
  const initialCode = /^[A-Z0-9]{4,8}$/i.test(q.code || q.join || "") ? (q.code || q.join).toUpperCase() : "";
  const [email, setEmail] = useState(ACCOUNTS[0][0]);
  const [password, setPassword] = useState("");
  const [code, setCode] = useState(initialCode);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api("POST", "/api/login", { email, password });
    } catch (err) {
      setError(err.status === 401 ? "이메일 또는 비밀번호가 맞지 않음" : err.message);
      setBusy(false);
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

  return (
    <main className="v4-login">
      <Card padding={6}>
        <VStack gap={5}>
          <VStack gap={1}>
            <Text type="supporting">Conference Lab</Text>
            <Heading level={1}>학회 입장</Heading>
          </VStack>
          <form onSubmit={submit} noValidate>
            <VStack gap={4}>
              <TextInput id="email" label="이메일" type="email" autoComplete="username" value={email} onChange={(v) => { setEmail(v); setError(""); }} width="100%" />
              <TextInput id="password" label="비밀번호" type="password" autoComplete="current-password" value={password} width="100%"
                onChange={(v) => { setPassword(v); setError(""); }}
                status={error ? { type: "error", message: error } : undefined} statusVariant="detached" />
              <TextInput id="join-code" label="참가 코드" description="QR로 들어오면 자동으로 채워짐" isOptional value={code} width="100%"
                autoCapitalize="characters" hasAutoCorrect={false}
                onChange={(v) => setCode(v.toUpperCase().replace(/\s/g, "").slice(0, 8))} />
              <Button type="submit" variant="primary" size="lg" label={busy ? "입장 중" : "입장"} isLoading={busy} width="100%" />
            </VStack>
          </form>
          <Text type="supporting">이 데모는 가상 데이터로 만듦</Text>
          <Divider label="가상 계정 (누르면 이메일이 입력됨)" />
          <List density="compact" hasDividers edge="flush">
            {ACCOUNTS.map(([e, label]) => (
              <ListItem key={e} label={label} description={e} onClick={() => setEmail(e)}
                endContent={email === e ? <Text type="supporting">선택됨</Text> : null} />
            ))}
          </List>
        </VStack>
      </Card>
    </main>
  );
}
