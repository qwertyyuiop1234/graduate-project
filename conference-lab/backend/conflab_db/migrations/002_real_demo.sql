-- 중간보고 데모: 가상 학회 안에 실제 공개 발표 1건과 실제 파이프라인 결과를 넣는다 (AGENTS.md §8, §11).

-- 값이 있으면 화면에 "(가상)" 대신 이 표시를 붙인다. 예: "실제 공개 발표자료 · 실제 파이프라인 결과"
ALTER TABLE talk ADD COLUMN demo_label TEXT;

-- prototype/ 파이프라인이 미리 만든 연구 연결 결과 (검증 포함). 분석 요청 때 AI 게이트를 거쳐 analysis로 저장한다.
-- payload: {"profile_id", "model_version", "created_at", "prompt_sha",
--           "items": [{"kind", "text", "evidence_status", "evidence": [{"page_no", "quote"}], "pages": [..]}]}
CREATE TABLE prepared_analysis (
  talk_id    INTEGER PRIMARY KEY REFERENCES talk(id) ON DELETE CASCADE,
  model_id   TEXT NOT NULL,
  gen_mode   TEXT NOT NULL CHECK (gen_mode IN ('a', 'b')),
  payload    TEXT NOT NULL CHECK (json_valid(payload)),
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
);
