// #/ 내 학회 목록 · 새 학회 만들기 · 참가 코드로 입장 (Astryx)
// 주소 쿼리: ?join=1 → 참가 코드 칸에 포커스, ?code=XXXX → 코드 미리 채움, ?bad=1 → '참가 코드가 맞지 않음', ?create=1 → 새 학회 창
import { useEffect, useRef, useState } from "react";
import { Heading } from "@astryxdesign/core/Heading";
import { Text } from "@astryxdesign/core/Text";
import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { ClickableCard } from "@astryxdesign/core/ClickableCard";
import { VStack } from "@astryxdesign/core/VStack";
import { HStack } from "@astryxdesign/core/HStack";
import { TextInput } from "@astryxdesign/core/TextInput";
import { DateInput } from "@astryxdesign/core/DateInput";
import { Dialog, DialogHeader } from "@astryxdesign/core/Dialog";
import { EmptyState } from "@astryxdesign/core/EmptyState";
import { Banner } from "@astryxdesign/core/Banner";
import { Token } from "@astryxdesign/core/Token";
import { api } from "../api.js";
import { fmtDay } from "../now.js";
import { parseHash, setQuery } from "../ui/route.js";
import { ROLE_KO, errorText } from "./ui.jsx";

function CreateDialog({ isOpen, onClose, onCreated }) {
  const blank = { name: "", slug: "", start_date: "", end_date: "", venue: "", address: "" };
  const [f, setF] = useState(blank);
  const [error, setError] = useState("");
  const set = (k) => (v) => setF((x) => ({ ...x, [k]: v ?? "" }));

  const submit = async (e) => {
    e.preventDefault();
    if (!/^[a-z0-9][a-z0-9-]{1,39}$/.test(f.slug)) return setError("주소에 쓸 이름은 영문 소문자·숫자·하이픈 2–40자");
    if (!f.name || !f.start_date || !f.end_date) return setError("이름·시작일·종료일은 꼭 입력");
    try {
      const conf = await api("POST", "/api/conferences", f);
      setF(blank);
      onCreated(conf);
    } catch (err) {
      setError(errorText(err));
    }
  };

  return (
    <Dialog isOpen={isOpen} onOpenChange={(o) => !o && onClose()} purpose="form" width={520}>
      <DialogHeader title="새 학회 만들기" onOpenChange={(o) => !o && onClose()} />
      <form onSubmit={submit}>
        <VStack gap={4} padding={4}>
          <TextInput label="학회 이름" isRequired value={f.name} onChange={set("name")} width="100%" />
          <TextInput label="주소에 쓸 이름" description="영문 소문자·숫자·하이픈 · 만든 뒤에는 바꿀 수 없음" isRequired value={f.slug}
            onChange={set("slug")} placeholder="lab-seminar-2026" width="100%" />
          <HStack gap={3} wrap="wrap">
            <DateInput label="시작일" isRequired value={f.start_date || undefined} onChange={set("start_date")} />
            <DateInput label="종료일" isRequired value={f.end_date || undefined} min={f.start_date || undefined} onChange={set("end_date")} />
          </HStack>
          <TextInput label="장소" isOptional value={f.venue} onChange={set("venue")} width="100%" />
          <TextInput label="주소" isOptional value={f.address} onChange={set("address")} width="100%" />
          {error && <div role="alert"><Banner status="error" title={error} /></div>}
          <HStack gap={2} hAlign="end">
            <Button variant="ghost" label="취소" onClick={onClose} />
            <Button type="submit" variant="primary" label="만들기" />
          </HStack>
        </VStack>
      </form>
    </Dialog>
  );
}

// 카드 왼쪽 위 표시: 영문 약자(ACL 2026 → ACL) 또는 첫 두 글자
function badgeText(name) {
  const latin = name.match(/[A-Z]{2,4}/);
  return latin ? latin[0] : name.replace(/\s/g, "").slice(0, 2);
}

export default function ConferenceList({ notify }) {
  const q = parseHash().query;
  const [list, setList] = useState(null);
  const [error, setError] = useState("");
  const [creating, setCreating] = useState(q.create === "1");
  const [code, setCode] = useState(/^[A-Z0-9]{1,8}$/i.test(q.code || "") ? q.code.toUpperCase() : "");
  const [joinError, setJoinError] = useState(q.bad === "1" ? "참가 코드가 맞지 않음" : "");
  const joinRef = useRef(null);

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
  // 학회 메뉴의 '참가 코드로 입장'으로 왔으면 코드 칸으로
  useEffect(() => {
    if (q.join === "1") joinRef.current?.focus();
    if (q.create === "1") setCreating(true);
  }, [q.join, q.create]);

  const join = async (e) => {
    e.preventDefault();
    if (!code) return setJoinError("참가 코드를 입력");
    try {
      const conf = await api("POST", "/api/conferences/join", { code });
      setJoinError("");
      notify(`${conf.name}에 참가함`);
      window.location.hash = `#/c/${conf.slug}/`;
    } catch (err) {
      setJoinError(err.status === 404 ? "참가 코드가 맞지 않음" : errorText(err));
    }
  };

  return (
    <main className="v4-main">
      <div className="v4-stack">
        <div className="v4-pagehead">
          <VStack gap={1}>
            <Heading level={1}>내 학회</Heading>
            <Text type="supporting">학회 링크·참가 코드로 들어오거나 직접 학회를 열 수 있음</Text>
          </VStack>
          <Button variant="secondary" label="새 학회 만들기" onClick={() => setCreating(true)} />
        </div>
        {error && <div role="alert"><Banner status="error" title={`불러오지 못함 · ${error}`} /></div>}
        {list && list.length === 0 && (
          <Card><EmptyState title="아직 속한 학회 없음" description="참가 코드로 입장하거나 새 학회를 만듦" headingLevel={2} /></Card>
        )}
        <div className="v4-confgrid">
          {(list || []).map((c) => (
            <ClickableCard key={c.id} label={c.name} href={`#/c/${c.slug}/`} padding={5}>
              <VStack gap={3}>
                <span className="v4-confmark" aria-hidden="true">{badgeText(c.name)}</span>
                <VStack gap={1}>
                  <Heading level={2}>{c.name}</Heading>
                  <Text type="supporting">{fmtDay(c.start_date)} – {fmtDay(c.end_date)}{c.venue ? ` · ${c.venue}` : ""}</Text>
                </VStack>
                <HStack gap={1} wrap="wrap">
                  {c.roles.map((r) => <Token key={r} size="sm" color={r === "organizer" ? "blue" : "gray"} label={ROLE_KO[r] || r} />)}
                </HStack>
              </VStack>
            </ClickableCard>
          ))}
        </div>
        <Card>
          <form className="v4-join" onSubmit={join}>
            <TextInput ref={joinRef} id="join-code" label="참가 코드로 입장" value={code} placeholder="예: K7M2Q9XR"
              autoCapitalize="characters" hasAutoCorrect={false}
              onChange={(v) => { setCode(v.toUpperCase().replace(/\s/g, "").slice(0, 8)); setJoinError(""); }}
              status={joinError ? { type: "error", message: joinError } : undefined} statusVariant="detached" />
            <Button type="submit" variant="primary" label="입장" />
          </form>
        </Card>
      </div>
      <CreateDialog isOpen={creating} onClose={() => { setCreating(false); if (q.create) setQuery({ create: null }); }} onCreated={(conf) => {
        setCreating(false);
        notify("학회를 만듦 · 멤버와 일정을 추가함");
        window.location.hash = `#/c/${conf.slug}/admin/schedule`;
      }} />
    </main>
  );
}
