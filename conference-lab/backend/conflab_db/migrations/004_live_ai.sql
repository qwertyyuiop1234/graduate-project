-- 웹에서 요청하는 실시간 AI 작업: 연구 연결 분석, 자료 기반 요약, 발표 추천 (AGENTS.md §5, §6).
-- API 서버는 작업을 줄 세우기만 한다. LLM 호출·검증은 prototype/의 작업자(python -m conflab worker)가 하고
-- 결과를 analysis / talk_summary / recommendation_run에 저장한다.

-- 분석에 쓴 연구 프로필 (topic·problem·keywords JSON). 지금 프로필과 다르면 화면이 안내한다.
ALTER TABLE analysis ADD COLUMN profile TEXT CHECK (profile IS NULL OR json_valid(profile));

-- 검증 결과를 한 줄로 (예: "인용은 확인함 · 한국어 자료라 의미 검사를 아직 하지 못함"). 화면이 근거 상태 옆에 보여 준다.
ALTER TABLE analysis_item ADD COLUMN check_note TEXT;

CREATE TABLE ai_job (
  id            INTEGER PRIMARY KEY,
  user_id       INTEGER NOT NULL REFERENCES user(id) ON DELETE CASCADE,
  kind          TEXT NOT NULL CHECK (kind IN ('analysis', 'summary', 'recommend')),
  talk_id       INTEGER REFERENCES talk(id) ON DELETE CASCADE,
  conference_id INTEGER REFERENCES conference(id) ON DELETE CASCADE,
  params        TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(params)),
  status        TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'done', 'failed')),
  step          TEXT,              -- 진행 단계 (화면 표시용)
  result_id     INTEGER,           -- analysis.id 또는 recommendation_run.id (요약은 talk_id로 찾는다)
  error         TEXT,              -- 사용자에게 보여 줄 실패 이유
  worker        TEXT,              -- 가져간 작업자 이름 (다시 시작할 때 자기·멈춘 작업자의 작업만 정리)
  created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now')),
  started_at    TEXT,
  finished_at   TEXT,
  CHECK (kind = 'recommend' OR talk_id IS NOT NULL),
  CHECK (kind <> 'recommend' OR conference_id IS NOT NULL)
);
CREATE INDEX ai_job_queue ON ai_job(status, id);
CREATE INDEX ai_job_user ON ai_job(user_id, created_at);

-- 발표마다 하나. 슬라이드·초록만 근거로 하므로 사용자와 무관하다 (§4.8). 비공개(private) 자료로는 만들지 않는다.
-- material_id·sha256: 만든 자료. 자료가 바뀌거나 AI 처리 허용이 꺼지면 요약을 보여 주지 않는다.
-- payload: {"note", "model_id", "model_version", "created_at", "prompt_sha", "material_id", "material_sha256",
--           "sentences": [{"text", "evidence_status", "pages": [..], "evidence": [{"page_no", "quote"}]}]}
CREATE TABLE talk_summary (
  talk_id    INTEGER PRIMARY KEY REFERENCES talk(id) ON DELETE CASCADE,
  model_id   TEXT NOT NULL,
  payload    TEXT NOT NULL CHECK (json_valid(payload)),
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now'))
);

-- 사용자·학회별 추천 실행 기록. 화면은 가장 최근 것만 쓴다.
-- profile: 추천에 쓴 프로필. payload: {"query_type", "prompt_sha",
--   "items": [{"talk_id", "rank", "reason", "reason_source": "ai" | "none", "pages": [..]}]}
CREATE TABLE recommendation_run (
  id            INTEGER PRIMARY KEY,
  user_id       INTEGER NOT NULL REFERENCES user(id) ON DELETE CASCADE,
  conference_id INTEGER NOT NULL REFERENCES conference(id) ON DELETE CASCADE,
  model_id      TEXT NOT NULL,
  profile       TEXT NOT NULL CHECK (json_valid(profile)),
  payload       TEXT NOT NULL CHECK (json_valid(payload)),
  created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now'))
);
CREATE INDEX recommendation_run_user ON recommendation_run(user_id, conference_id, id);

-- 작업자가 살아 있는지 (몇 초마다 seen_at을 고친다). 최근 기록이 없으면 API는 실시간 작업을 받지 않는다.
CREATE TABLE worker_heartbeat (
  name    TEXT PRIMARY KEY,
  seen_at TEXT NOT NULL,
  info    TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(info))
);
