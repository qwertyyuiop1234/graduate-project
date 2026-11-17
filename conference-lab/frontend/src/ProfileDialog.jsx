import { useState } from "react";
import { api } from "./api.js";
import { ErrorBox, Modal } from "./admin/ui.jsx";

export default function ProfileDialog({ profile, onClose, onSaved }) {
  const [topic, setTopic] = useState(profile?.topic || "");
  const [problem, setProblem] = useState(profile?.problem || "");
  const [keywords, setKeywords] = useState((profile?.keywords || []).join(", "));
  const [error, setError] = useState("");

  const save = async (e) => {
    e.preventDefault();
    try {
      await api("PUT", "/api/profile", { topic, problem, keywords: keywords.split(",").map((k) => k.trim()).filter(Boolean) });
      onSaved();
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <Modal title="연구 프로필" onClose={onClose}>
      <form onSubmit={save}>
        <p className="muted small">한 번 입력하면 모든 발표의 분석에 다시 씀 · 기본 비공개, 나만 보기</p>
        <label>연구 주제<input id="pf-topic" value={topic} onChange={(e) => setTopic(e.target.value)} /></label>
        <label>현재 해결하려는 문제<textarea id="pf-problem" rows={2} value={problem} onChange={(e) => setProblem(e.target.value)} /></label>
        <label>관심 키워드 (쉼표로 구분)<input id="pf-keywords" value={keywords} onChange={(e) => setKeywords(e.target.value)} /></label>
        <ErrorBox error={error} />
        <div className="actions">
          <button type="button" className="btn ghost" onClick={onClose}>취소</button>
          <button type="submit" className="btn primary">저장</button>
        </div>
      </form>
    </Modal>
  );
}
