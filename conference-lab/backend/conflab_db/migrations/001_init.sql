-- 001_init: Conference Lab 전체 스키마.
-- 시간: TEXT 'YYYY-MM-DDTHH:MM' (학회 로컬 시각, 시간대는 conference.timezone).
-- 이 파일은 적용 후 고치지 않는다. 바꿀 때는 002_*.sql을 추가한다.

-- 사용자 ---------------------------------------------------------------
CREATE TABLE user (
  id            INTEGER PRIMARY KEY,
  email         TEXT NOT NULL COLLATE NOCASE UNIQUE,
  name          TEXT NOT NULL,
  password_hash TEXT NOT NULL,
  created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now'))
);

-- 학회 구조: 학회 → 발표장 → 세션 → 발표 ----------------------------
CREATE TABLE conference (
  id           INTEGER PRIMARY KEY,
  slug         TEXT NOT NULL UNIQUE,
  name         TEXT NOT NULL,
  start_date   TEXT NOT NULL,
  end_date     TEXT NOT NULL,
  timezone     TEXT NOT NULL DEFAULT 'Asia/Seoul',
  venue        TEXT,
  address      TEXT,
  is_fictional INTEGER NOT NULL DEFAULT 0 CHECK (is_fictional IN (0, 1)),
  created_by   INTEGER REFERENCES user(id) ON DELETE SET NULL,
  created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now')),
  CHECK (start_date <= end_date)
);

CREATE TABLE conference_member (
  conference_id INTEGER NOT NULL REFERENCES conference(id) ON DELETE CASCADE,
  user_id       INTEGER NOT NULL REFERENCES user(id) ON DELETE CASCADE,
  role          TEXT NOT NULL CHECK (role IN ('organizer', 'host', 'speaker', 'attendee')),
  PRIMARY KEY (conference_id, user_id, role)
);
CREATE INDEX conference_member_user_idx ON conference_member(user_id);

CREATE TABLE room (
  id            INTEGER PRIMARY KEY,
  conference_id INTEGER NOT NULL REFERENCES conference(id) ON DELETE CASCADE,
  code          TEXT NOT NULL,
  name          TEXT,
  floor         TEXT,
  track         TEXT,
  location_note TEXT,
  UNIQUE (conference_id, code)
);

CREATE TABLE session (
  id        INTEGER PRIMARY KEY,
  room_id   INTEGER NOT NULL REFERENCES room(id) ON DELETE CASCADE,
  name      TEXT NOT NULL,
  starts_at TEXT NOT NULL,
  ends_at   TEXT NOT NULL,
  CHECK (starts_at < ends_at)
);
CREATE INDEX session_room_idx ON session(room_id, starts_at);

CREATE TABLE session_host (
  session_id INTEGER NOT NULL REFERENCES session(id) ON DELETE CASCADE,
  user_id    INTEGER NOT NULL REFERENCES user(id) ON DELETE CASCADE,
  PRIMARY KEY (session_id, user_id)
);

CREATE TABLE common_event (
  id            INTEGER PRIMARY KEY,
  conference_id INTEGER NOT NULL REFERENCES conference(id) ON DELETE CASCADE,
  name          TEXT NOT NULL,
  starts_at     TEXT NOT NULL,
  ends_at       TEXT NOT NULL,
  place         TEXT,
  CHECK (starts_at < ends_at)
);
CREATE INDEX common_event_conf_idx ON common_event(conference_id, starts_at);

CREATE TABLE talk (
  id           INTEGER PRIMARY KEY,
  session_id   INTEGER NOT NULL REFERENCES session(id) ON DELETE CASCADE,
  title        TEXT NOT NULL,
  subtitle     TEXT,
  abstract     TEXT,
  speaker_name TEXT,
  starts_at    TEXT NOT NULL,
  ends_at      TEXT NOT NULL,
  CHECK (starts_at < ends_at)
);
CREATE INDEX talk_session_idx ON talk(session_id, starts_at);

CREATE TABLE talk_speaker (
  talk_id INTEGER NOT NULL REFERENCES talk(id) ON DELETE CASCADE,
  user_id INTEGER NOT NULL REFERENCES user(id) ON DELETE CASCADE,
  PRIMARY KEY (talk_id, user_id)
);

-- 자료 ------------------------------------------------------------------
-- visibility와 ai_processing은 서로 독립이다 (AGENTS.md §4.1).
CREATE TABLE material (
  id            INTEGER PRIMARY KEY,
  talk_id       INTEGER NOT NULL REFERENCES talk(id) ON DELETE CASCADE,
  file_path     TEXT NOT NULL,
  sha256        TEXT NOT NULL CHECK (length(sha256) = 64),
  mime          TEXT NOT NULL,
  visibility    TEXT NOT NULL DEFAULT 'attendees_only'
                CHECK (visibility IN ('public', 'attendees_only', 'private')),
  ai_processing TEXT NOT NULL DEFAULT 'not_allowed'
                CHECK (ai_processing IN ('allowed', 'not_allowed')),
  status        TEXT NOT NULL DEFAULT 'uploaded'
                CHECK (status IN ('uploaded', 'extracting', 'ready', 'failed')),
  uploaded_by   INTEGER REFERENCES user(id) ON DELETE SET NULL,
  created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now'))
);
CREATE INDEX material_talk_idx ON material(talk_id);

CREATE TABLE slide (
  id                INTEGER PRIMARY KEY,
  material_id       INTEGER NOT NULL REFERENCES material(id) ON DELETE CASCADE,
  page_no           INTEGER NOT NULL CHECK (page_no >= 1),
  image_path        TEXT,
  extraction_failed INTEGER NOT NULL DEFAULT 0 CHECK (extraction_failed IN (0, 1)),
  UNIQUE (material_id, page_no)
);

-- 근거 등급: T1 원문, T2 OCR, T3 VLM 설명 (T3는 fact 근거 금지, AGENTS.md §4.5).
CREATE TABLE slide_part (
  id       INTEGER PRIMARY KEY,
  slide_id INTEGER NOT NULL REFERENCES slide(id) ON DELETE CASCADE,
  source   TEXT NOT NULL CHECK (source IN ('text_layer', 'pptx', 'notes', 'ocr', 'vlm')),
  tier     TEXT NOT NULL CHECK (tier IN ('T1', 'T2', 'T3')),
  text     TEXT NOT NULL,
  CHECK (
    (source IN ('text_layer', 'pptx', 'notes') AND tier = 'T1')
    OR (source = 'ocr' AND tier = 'T2')
    OR (source = 'vlm' AND tier = 'T3')
  )
);
CREATE INDEX slide_part_slide_idx ON slide_part(slide_id);

-- 개인 기록 (기본 비공개) -----------------------------------------------
CREATE TABLE research_profile (
  user_id    INTEGER PRIMARY KEY REFERENCES user(id) ON DELETE CASCADE,
  topic      TEXT NOT NULL DEFAULT '',
  problem    TEXT NOT NULL DEFAULT '',
  keywords   TEXT NOT NULL DEFAULT '[]'
             CHECK (json_valid(keywords) AND json_type(keywords) = 'array'),
  updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now'))
);

CREATE TABLE schedule_item (
  user_id    INTEGER NOT NULL REFERENCES user(id) ON DELETE CASCADE,
  talk_id    INTEGER NOT NULL REFERENCES talk(id) ON DELETE CASCADE,
  status     TEXT NOT NULL DEFAULT 'attend' CHECK (status IN ('attend', 'material_only')),
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now')),
  PRIMARY KEY (user_id, talk_id)
);

CREATE TABLE note (
  id         INTEGER PRIMARY KEY,
  user_id    INTEGER NOT NULL REFERENCES user(id) ON DELETE CASCADE,
  talk_id    INTEGER NOT NULL REFERENCES talk(id) ON DELETE CASCADE,
  slide_id   INTEGER REFERENCES slide(id) ON DELETE CASCADE,
  body       TEXT NOT NULL,
  updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now'))
);
-- SQLite에서 NULL끼리는 UNIQUE에 걸리지 않으므로 부분 인덱스 두 개로 나눈다.
CREATE UNIQUE INDEX note_slide_uq ON note(user_id, slide_id) WHERE slide_id IS NOT NULL;
CREATE UNIQUE INDEX note_talk_uq ON note(user_id, talk_id) WHERE slide_id IS NULL;
CREATE INDEX note_user_talk_idx ON note(user_id, talk_id);

-- 분석·평가 -------------------------------------------------------------
CREATE TABLE analysis (
  id             INTEGER PRIMARY KEY,
  user_id        INTEGER NOT NULL REFERENCES user(id) ON DELETE CASCADE,
  talk_id        INTEGER NOT NULL REFERENCES talk(id) ON DELETE CASCADE,
  gen_mode       TEXT NOT NULL CHECK (gen_mode IN ('a', 'b')),
  model_id       TEXT NOT NULL,
  temperature    REAL,
  included_notes INTEGER NOT NULL DEFAULT 0 CHECK (included_notes IN (0, 1)),
  created_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now'))
);
CREATE INDEX analysis_user_talk_idx ON analysis(user_id, talk_id);

CREATE TABLE analysis_item (
  id              INTEGER PRIMARY KEY,
  analysis_id     INTEGER NOT NULL REFERENCES analysis(id) ON DELETE CASCADE,
  position        INTEGER NOT NULL,
  kind            TEXT NOT NULL CHECK (kind IN ('fact', 'idea', 'condition', 'follow_up')),
  text            TEXT NOT NULL,
  evidence_status TEXT NOT NULL DEFAULT 'unverified'
                  CHECK (evidence_status IN ('verified', 'insufficient', 'unverified')),
  saved_to_note   INTEGER NOT NULL DEFAULT 0 CHECK (saved_to_note IN (0, 1)),
  UNIQUE (analysis_id, position)
);

CREATE TABLE analysis_evidence (
  id       INTEGER PRIMARY KEY,
  item_id  INTEGER NOT NULL REFERENCES analysis_item(id) ON DELETE CASCADE,
  slide_id INTEGER NOT NULL REFERENCES slide(id) ON DELETE CASCADE,
  quote    TEXT
);
CREATE INDEX analysis_evidence_item_idx ON analysis_evidence(item_id);

CREATE TABLE feedback (
  id                  INTEGER PRIMARY KEY,
  user_id             INTEGER NOT NULL REFERENCES user(id) ON DELETE CASCADE,
  analysis_item_id    INTEGER REFERENCES analysis_item(id) ON DELETE CASCADE,
  recommended_talk_id INTEGER REFERENCES talk(id) ON DELETE CASCADE,
  label               TEXT NOT NULL CHECK (label IN ('useful', 'wrong_evidence', 'irrelevant')),
  created_at          TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now')),
  CHECK ((analysis_item_id IS NULL) <> (recommended_talk_id IS NULL))
);

-- 평가 지표용 이벤트. 노트 본문은 넣지 않는다 (AGENTS.md §10).
CREATE TABLE event_log (
  id         INTEGER PRIMARY KEY,
  user_id    INTEGER REFERENCES user(id) ON DELETE SET NULL,
  event      TEXT NOT NULL,
  payload    TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(payload)),
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now'))
);

-- 임베딩 (계산·검색은 하위 프로젝트 ③) ----------------------------------
-- target_id: slide → slide.id, abstract → talk.id, profile → user.id
CREATE TABLE embedding (
  id          INTEGER PRIMARY KEY,
  target_type TEXT NOT NULL CHECK (target_type IN ('slide', 'abstract', 'profile')),
  target_id   INTEGER NOT NULL,
  model       TEXT NOT NULL,
  dim         INTEGER NOT NULL CHECK (dim > 0),
  vector      BLOB NOT NULL CHECK (typeof(vector) = 'blob' AND length(vector) = dim * 4),
  created_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now')),
  UNIQUE (target_type, target_id, model)
);

-- target_id에 FK를 걸 수 없으므로 대상이 지워지면 트리거로 벡터를 지운다.
CREATE TRIGGER embedding_slide_cleanup AFTER DELETE ON slide BEGIN
  DELETE FROM embedding WHERE target_type = 'slide' AND target_id = OLD.id;
END;
CREATE TRIGGER embedding_abstract_cleanup AFTER DELETE ON talk BEGIN
  DELETE FROM embedding WHERE target_type = 'abstract' AND target_id = OLD.id;
END;
CREATE TRIGGER embedding_profile_cleanup AFTER DELETE ON user BEGIN
  DELETE FROM embedding WHERE target_type = 'profile' AND target_id = OLD.id;
END;
