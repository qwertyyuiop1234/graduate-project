// 연구 프로필 입력·수정 (§3.1). mode "setup"은 처음 1회 ('나중에 입력' 가능), "edit"은 수정.
// 프로필은 나만 보고, 사용자가 추천·연결을 누를 때 그 요청에만 Google Gemini API로 보낸다 (AGENTS.md §11).
import { useEffect, useState } from "react";
import { Dialog, DialogHeader } from "@astryxdesign/core/Dialog";
import { VStack } from "@astryxdesign/core/VStack";
import { HStack } from "@astryxdesign/core/HStack";
import { TextInput } from "@astryxdesign/core/TextInput";
import { TextArea } from "@astryxdesign/core/TextArea";
import { Button } from "@astryxdesign/core/Button";
import { Token } from "@astryxdesign/core/Token";
import { Banner } from "@astryxdesign/core/Banner";
import { Text } from "@astryxdesign/core/Text";
import { api } from "./api.js";

export default function ProfileDialog({ isOpen, mode = "edit", profile, onClose, onSaved }) {
  const [topic, setTopic] = useState("");
  const [problem, setProblem] = useState("");
  const [keywords, setKeywords] = useState([]);
  const [kw, setKw] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  // 열 때마다 서버 값으로 채운다
  useEffect(() => {
    if (!isOpen) return;
    setTopic(profile?.topic || "");
    setProblem(profile?.problem || "");
    setKeywords(profile?.keywords || []);
    setKw("");
    setError("");
  }, [isOpen, profile]);

  const addKw = () => {
    const parts = kw.split(",").map((k) => k.trim()).filter(Boolean);
    if (parts.length) setKeywords((ks) => [...ks, ...parts.filter((p) => !ks.includes(p))]);
    setKw("");
  };

  const save = async (e) => {
    e.preventDefault();
    const extra = kw.split(",").map((k) => k.trim()).filter(Boolean);
    const all = [...keywords, ...extra.filter((p) => !keywords.includes(p))];
    setBusy(true);
    try {
      await api("PUT", "/api/profile", { topic, problem, keywords: all });
      setError("");
      onSaved();
    } catch {
      setError("저장 못 함 · 다시 시도");
    }
    setBusy(false);
  };

  const setup = mode === "setup";
  return (
    <Dialog isOpen={isOpen} onOpenChange={(o) => !o && onClose()} purpose="form" width={520}>
      <DialogHeader title={setup ? "연구 프로필 입력" : "연구 프로필"} subtitle={setup ? "추천과 내 연구 연결에 씀 · 30초" : "추천과 내 연구 연결에 씀"}
        onOpenChange={(o) => !o && onClose()} />
      <form onSubmit={save}>
        <VStack gap={4} padding={4}>
          <TextInput id="pf-topic" label="연구 주제" value={topic} onChange={setTopic} width="100%" />
          <TextArea id="pf-problem" label="지금 푸는 문제" rows={2} value={problem} onChange={setProblem} width="100%" />
          <VStack gap={2}>
            <TextInput id="pf-keywords" label="관심 키워드" description="키워드 입력 후 Enter" value={kw} onChange={setKw} width="100%"
              onKeyDown={(e) => { if (e.key === "Enter" && !e.nativeEvent.isComposing) { e.preventDefault(); addKw(); } }} />
            {keywords.length > 0 && (
              <HStack gap={1} wrap="wrap">
                {keywords.map((k) => (
                  <Token key={k} label={k} onRemove={() => setKeywords((ks) => ks.filter((x) => x !== k))} />
                ))}
              </HStack>
            )}
          </VStack>
          <Text type="supporting">나만 보기 · 추천·연결을 누를 때 그 요청에만 Google Gemini API로 보냄</Text>
          {error && <div role="alert"><Banner status="error" title={error} /></div>}
          <HStack gap={2} hAlign="end" wrap="wrap">
            <Button variant="ghost" label={setup ? "나중에 입력" : "취소"} onClick={onClose} />
            <Button type="submit" variant="primary" label={setup ? "저장하고 시작" : "저장"} isLoading={busy} />
          </HStack>
        </VStack>
      </form>
    </Dialog>
  );
}
