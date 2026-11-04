# SQLite DB 계층 설계 (하위 프로젝트 ①)

- 작성일: 2026-11-04
- 브랜치: `feature/db`
- 담당: 김수형 (DB 구축). 임베딩 계산·검색·추천은 팀원 담당이다
- 기준: `../../../AGENTS.md` §2(도메인 모델)·§3(역할과 권한)·§4(데이터·AI 불변 조건)·§10(로깅), 2차 기획서 6·14·16p

---

## 1. 목적과 범위

Conference Lab을 실제 서비스로 옮기는 작업을 다섯 개의 하위 프로젝트로 나눈다.

1. DB 계층
2. 자료 업로드·슬라이드 추출
3. bge-m3 임베딩·추천
4. 프론트엔드
5. AI 연구 연결 분석

이 문서는 ① **DB 계층**만 다룬다.

- 모든 도메인 데이터를 SQLite에 저장하는 Python 패키지 `conflab_db`를 만든다.
- 다른 하위 프로젝트(추출, 임베딩, 이후의 서버·프론트)는 이 패키지를 import해서 쓴다.

### 포함

- 스키마와 마이그레이션 러너
- 도메인별 저장소 함수 (생성·조회·수정)
- 인증: 이메일과 비밀번호 해시
- 학회별 역할과 서버 측 권한 검사 함수
- AI 처리 게이트 (`ai_usable_slides`)
- 임베딩 저장 테이블과 저장·조회 함수
- 목업 가상 학회 시드 스크립트
- pytest 테스트

### 제외

- HTTP 서버: FastAPI 등. 프로토타입 단계에서는 쓰지 않는다
- 세션·토큰 발급
- 파일 파싱과 슬라이드 추출 로직 (②)
- 임베딩 계산, 벡터 검색, 추천 로직 (③)
- 프론트엔드 (④)
- LLM 호출과 근거 검증 로직 (⑤)

DB 계층은 추출 결과와 분석 결과를 **저장**하는 함수만 제공한다.

---

## 2. 결정 사항

| 항목 | 결정 | 이유 |
|---|---|---|
| DB | SQLite (파일 1개) | 프로토타입 규모. 별도 서버가 필요 없다. AGENTS.md §6의 PostgreSQL 후보를 대체하며, 결정 기록은 `docs/adr-001-sqlite.md`에 남긴다 |
| 접근 방식 | 표준 라이브러리 `sqlite3` + 원본 SQL | 의존성이 없고, 팀원이 SQL을 바로 읽을 수 있다 |
| 스키마 관리 | 번호 붙은 SQL 마이그레이션 + `PRAGMA user_version` | 2인 협업. 스키마를 바꿔도 기존 DB(노트·일정)를 지우지 않는다 |
| 비밀번호 | `hashlib.scrypt` (n=2¹⁴, r=8, p=1, 솔트 16바이트) | 표준 라이브러리만 사용한다 |
| 벡터 | `embedding` 테이블에 float32 BLOB으로 저장 | 검색 로직은 팀원 몫이다. sqlite-vec 같은 확장은 쓰지 않는다 |
| 파일 | 원본은 디스크 `data.nosync/files/`에 두고, DB에는 경로와 sha256만 저장 | 실제 발표자료는 커밋하지 않는다 (AGENTS.md §11) |
| 시간 | `TEXT` ISO8601 로컬 시각 (`2026-10-15T10:00`). 시간대는 `conference.timezone`에 둔다 | 문자열 비교로 시간 순서를 정렬하고 겹침을 판정할 수 있다 |
| Python | 3.12, uv, dev 의존성은 `pytest` 하나 | |

---

## 3. 패키지 구조

```
conference-lab/backend/
├── pyproject.toml
├── conflab_db/
│   ├── __init__.py
│   ├── errors.py          # NotFound, PermissionDenied, Conflict, ValidationError, AuthError
│   ├── connect.py         # connect(path) → foreign_keys=ON, journal_mode=WAL, row_factory
│   ├── migrate.py         # migrate(conn): migrations/NNN_*.sql을 user_version 다음 번호부터 적용
│   ├── migrations/
│   │   └── 001_init.sql
│   ├── auth.py            # 사용자, 학회 멤버·역할, 권한 검사
│   ├── conference.py      # 학회, 발표장, 세션, 공통 일정, 발표, 타임테이블
│   ├── material.py        # 자료, 공개 범위·AI 처리 설정, 슬라이드, 슬라이드 부분, AI 게이트
│   ├── personal.py        # 연구 프로필, 내 일정(충돌), 노트
│   ├── analysis.py        # 분석, 분석 항목, 근거, 피드백
│   ├── embedding.py       # 벡터 저장·조회
│   ├── log.py             # 평가용 이벤트 로그
│   └── seed.py            # 목업 가상 학회 주입 (python -m conflab_db.seed <db경로>)
└── tests/
```

### 공통 규칙

- 모든 함수는 첫 인자로 `conn: sqlite3.Connection`을 받는다.
- 반환값은 행 하나면 `dict`, 여러 행이면 `list[dict]`이다.
- 트랜잭션은 호출자가 `with conn:`으로 묶는다. 저장소 함수는 직접 commit하지 않는다. 시드와 테스트 헬퍼는 예외다.
- 권한이 필요한 함수는 `actor_id`를 받고, 첫 줄에서 권한을 검사한다. 실패하면 `PermissionDenied`를 던진다.
- 없는 대상은 `NotFound`를 던진다.
- 제약 위반은 도메인 예외로 바꿔 던진다.
  - UNIQUE 위반은 `Conflict`
  - CHECK·FK 위반이나 입력 규칙 위반은 `ValidationError`
- `connect()`는 매번 `PRAGMA foreign_keys=ON`을 켠다. SQLite는 연결마다 이 설정이 꺼진 상태로 시작한다.

---

## 4. 스키마 (`001_init.sql`)

- 모든 테이블은 `id INTEGER PRIMARY KEY`를 쓴다. 조인 테이블은 복합 PK를 쓴다.
- 생성 시각은 `created_at TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%S','now'))`로 기록한다.

### 4.1 사용자·권한

| 테이블 | 컬럼 | 제약 |
|---|---|---|
| `user` | email, name, password_hash, created_at | email `UNIQUE COLLATE NOCASE` |
| `conference_member` | conference_id, user_id, role | PK(conference_id, user_id, role). role ∈ `organizer`/`host`/`speaker`/`attendee`. 한 사람이 역할 여러 개를 가질 수 있다 |
| `session_host` | session_id, user_id | PK(session_id, user_id) |
| `talk_speaker` | talk_id, user_id | PK(talk_id, user_id). 권한용이다. 화면에 보이는 이름은 `talk.speaker_name`에 따로 둔다 (발표자가 가입하지 않았을 수 있다) |

### 4.2 학회 구조

| 테이블 | 컬럼 | 제약 |
|---|---|---|
| `conference` | slug, name, start_date, end_date, timezone(기본 `Asia/Seoul`), venue, address, is_fictional(0/1), created_by | slug `UNIQUE`. start_date ≤ end_date |
| `room` | conference_id, code, name, floor, track, location_note | `UNIQUE(conference_id, code)` |
| `session` | room_id, name, starts_at, ends_at | starts_at < ends_at |
| `common_event` | conference_id, name, starts_at, ends_at, place | starts_at < ends_at |
| `talk` | session_id, title, subtitle, abstract, speaker_name, starts_at, ends_at | starts_at < ends_at |

### 4.3 자료

| 테이블 | 컬럼 | 제약 |
|---|---|---|
| `material` | talk_id, file_path, sha256, mime, visibility, ai_processing, status, uploaded_by, created_at | visibility ∈ `public`/`attendees_only`/`private`. ai_processing ∈ `allowed`/`not_allowed`. status ∈ `uploaded`/`extracting`/`ready`/`failed`. 기본값: `attendees_only`, `not_allowed`, `uploaded` |
| `slide` | material_id, page_no, image_path, extraction_failed(0/1) | `UNIQUE(material_id, page_no)`. page_no ≥ 1 |
| `slide_part` | slide_id, source, tier, text | source ∈ `text_layer`/`pptx`/`notes`/`ocr`/`vlm`. tier ∈ `T1`/`T2`/`T3`. 조합 CHECK: `vlm`은 T3, `ocr`은 T2, 나머지는 T1 |

- `ai_processing`의 기본값은 `not_allowed`다. 발표자나 주최자가 명시적으로 허용해야 AI 처리에 쓴다.

### 4.4 개인 기록

| 테이블 | 컬럼 | 제약 |
|---|---|---|
| `research_profile` | user_id(PK), topic, problem, keywords(JSON 배열 TEXT), updated_at | `json_valid(keywords)` |
| `schedule_item` | user_id, talk_id, status, created_at | PK(user_id, talk_id). status ∈ `attend`/`material_only` |
| `note` | user_id, talk_id, slide_id(NULL 가능), body, updated_at | 부분 UNIQUE 인덱스 두 개: `(user_id, slide_id) WHERE slide_id IS NOT NULL`, `(user_id, talk_id) WHERE slide_id IS NULL` |

- `slide_id`가 있으면 그 슬라이드가 같은 `talk_id`의 자료에 속해야 한다. 이 검사는 함수에서 한다.

### 4.5 분석·평가

| 테이블 | 컬럼 | 제약 |
|---|---|---|
| `analysis` | user_id, talk_id, gen_mode, model_id, temperature, included_notes(0/1), created_at | gen_mode ∈ `a`/`b` |
| `analysis_item` | analysis_id, kind, text, evidence_status, saved_to_note(0/1), position | kind ∈ `fact`/`idea`/`condition`/`follow_up`. evidence_status ∈ `verified`/`insufficient`/`unverified` |
| `analysis_evidence` | id, item_id, slide_id, quote(NULL 가능) | 같은 항목 안에서 (slide_id, quote) 중복은 `save_analysis`가 거부한다 (fact 하나가 같은 슬라이드의 문장 두 개를 인용할 수 있다) |
| `feedback` | user_id, analysis_item_id(NULL 가능), recommended_talk_id(NULL 가능), label, created_at | label ∈ `useful`/`wrong_evidence`/`irrelevant`. CHECK: 두 대상 중 정확히 하나만 NOT NULL |
| `event_log` | user_id(NULL 가능), event, payload(JSON TEXT), created_at | `json_valid(payload)` |

### 4.6 임베딩

| 테이블 | 컬럼 | 제약 |
|---|---|---|
| `embedding` | target_type, target_id, model, dim, vector(BLOB), created_at | target_type ∈ `slide`/`abstract`/`profile`. `UNIQUE(target_type, target_id, model)`. `length(vector) = dim * 4` |

- `target_id`가 가리키는 대상:
  - `slide`: `slide.id`
  - `abstract`: `talk.id`
  - `profile`: `user.id`
- `target_id`는 대상 테이블이 셋으로 나뉘어 FK를 걸 수 없다. 그래서 `put_embedding`에서 대상이 실제로 있는지 확인한다.
- 대신 트리거 3개가 대상이 지워질 때 벡터도 지운다 (`slide`, `talk`, `user`의 AFTER DELETE). CASCADE로 지워질 때도 트리거가 실행된다 (SQLite 3.51에서 확인).

### 4.7 삭제 규칙

- 학회 구조는 상위를 지우면 하위도 지운다 (`ON DELETE CASCADE`).
  - conference → room → session → talk → material → slide → slide_part
- 사용자를 지우면 개인 기록만 같이 지운다.
  - 같이 지우는 것: profile, schedule_item, note, analysis, feedback, conference_member, session_host, talk_speaker
  - `event_log.user_id`와 `material.uploaded_by`, `conference.created_by`는 `SET NULL`이 된다.
- 슬라이드가 지워지면 노트·근거도 함께 지운다.

---

## 5. 함수 API

| 모듈 | 함수 | 비고 |
|---|---|---|
| `auth` | `register(email, name, password)` | 비밀번호 8자 이상. 중복이면 `Conflict` |
| | `login(email, password) → user` | 실패 이유와 관계없이 같은 `AuthError` |
| | `add_member(actor_id, conference_id, user_id, role)` | organizer만. 단 attendee는 본인 입장 가능 |
| | `roles_of(user_id, conference_id) → set[str]` | |
| | `can_manage_session(user_id, session_id)`, `can_edit_talk(user_id, talk_id)` | bool |
| `conference` | `create_conference(actor_id, ...)` | 생성자를 organizer로 자동 등록 |
| | `add_room`, `add_session`, `add_common_event`, `assign_host` | organizer만 |
| | `add_talk(actor_id, session_id, ...)` | organizer 또는 그 세션 host. 발표 시간은 세션 시간 안이어야 함 |
| | `update_talk(actor_id, talk_id, **fields)` | organizer, 그 세션 host, 그 발표의 speaker (AGENTS.md §3: 발표자는 자기 발표 정보를 관리) |
| | `add_speaker(actor_id, talk_id, user_id)` | organizer 또는 그 세션 host |
| | `timetable(conference_id, date)` | 공통 일정 + 모든 room의 세션·발표 |
| | `room_timetable(room_id, date)` | 공통 일정을 포함한 호실 타임테이블 |
| | `get_talk(talk_id)` | |
| `material` | `add_material(actor_id, talk_id, file_path, sha256, mime, visibility, ai_processing)` | organizer, 세션 host, 그 발표의 speaker |
| | `set_material_policy(actor_id, material_id, visibility=None, ai_processing=None)` | 위와 같은 권한 |
| | `set_material_status`, `add_slide`, `add_slide_part` | 추출 작업(②)이 호출. actor 검사 없음 (백그라운드 작업용) |
| | `get_material(material_id)` | |
| | `can_view_material(user_id, material_id) → bool` | §6 규칙. `user_id=None`은 로그인 안 한 사용자 |
| | `list_materials(user_id, talk_id)`, `list_slides(user_id, material_id)` | 볼 수 있는 자료만. 뷰어용 (AI 처리용이 아님) |
| | `ai_usable_slides(talk_id) → {slides, reason}` | §6 AI 게이트 |
| `personal` | `upsert_profile(user_id, topic, problem, keywords)`, `get_profile(actor_id, user_id)` | 본인만 |
| | `save_schedule(user_id, talk_id, status)`, `remove_schedule` | |
| | `my_schedule(user_id, conference_id)` | 시간순. 각 항목에 `conflicts: [talk_id]` (attend끼리만 비교) |
| | `upsert_note(user_id, talk_id, slide_id, body)` | 빈 문자열이면 삭제 |
| | `list_notes(actor_id, user_id, talk_id)` | 본인만 |
| `analysis` | `save_analysis(user_id, talk_id, gen_mode, model_id, temperature, included_notes, items)` | §6 검사 |
| | `get_analysis(actor_id, analysis_id)` | 본인만 |
| | `mark_saved_to_note(actor_id, item_id)` | 사용자가 고른 항목만 노트에 저장 |
| | `add_feedback(user_id, label, analysis_item_id=None, recommended_talk_id=None)` | |
| `embedding` | `put_embedding(target_type, target_id, model, vector)` | 같은 키는 덮어씀. vector는 float 시퀀스 또는 numpy 배열 |
| | `get_embedding(target_type, target_id, model) → list[float]` | |
| | `iter_embeddings(target_type, model) → iterator[(target_id, bytes)]` | 팀원이 `np.frombuffer(..., np.float32)`로 변환 |
| `log` | `log_event(user_id, event, payload)` | payload에 `body`·`text`·`note` 키가 있으면 `ValidationError` |

- numpy는 의존성으로 넣지 않는다. `put_embedding`은 받은 값(list, tuple, numpy 1차원 배열 모두 가능)을 `array('f')`로 바꿔 저장한다.

---

## 6. 권한과 불변 조건

### 6.1 역할

| 역할 | 할 수 있는 일 |
|---|---|
| organizer | 자기 학회의 모든 구조·멤버·자료를 관리 |
| host | `session_host`로 배정된 세션의 발표 추가·수정, 그 발표의 자료 관리 |
| speaker | `talk_speaker`로 연결된 발표의 자료 업로드와 설정 변경 |
| attendee | 열람, 개인 기록 |

### 6.2 자료 열람 (`can_view_material`)

| visibility | 열람 가능한 사람 |
|---|---|
| `public` | 모두 |
| `attendees_only` | 그 학회의 멤버 (역할 무관) |
| `private` | 그 학회의 organizer, 그 발표의 speaker, 그 세션의 host |

### 6.3 개인 기록

- 프로필·노트·분석은 본인만 읽는다.
- 다른 사람이 요청하면 `PermissionDenied`를 던진다. organizer도 예외가 아니다.

### 6.4 AI 게이트 (`ai_usable_slides`, AGENTS.md §4.1·§4.2)

이 함수가 AI 처리에 쓸 슬라이드 텍스트를 돌려주는 **유일한** 경로다. LLM 호출 코드(⑤)는 반드시 이 함수를 거친다.

**포함 조건**: 아래를 모두 만족하는 슬라이드만 돌려준다.

- 자료의 `ai_processing = 'allowed'`
- 자료의 `status = 'ready'`
- `extraction_failed = 0`

**반환 내용**: 슬라이드마다 `{slide_id, page_no, parts: [{source, tier, text}]}`를 돌려준다.

- `parts`에는 T1·T2만 담는다.
- T3(VLM 설명)는 `weak_parts`에 따로 담는다. 제안의 참고로만 쓴다.

**사유 코드**: 돌려줄 슬라이드가 없으면 `reason`에 이유를 담는다.

| reason | 뜻 |
|---|---|
| `no_material` | 자료 없음 |
| `ai_not_allowed` | 허용된 자료 없음 |
| `not_ready` | 추출 완료 전 |
| `no_usable_slides` | 추출은 끝났지만 쓸 수 있는 슬라이드가 없음 (전부 추출 실패) |

슬라이드가 있으면 `reason`은 `None`이다.

### 6.5 분석 저장 검사 (`save_analysis`, AGENTS.md §4.4·§4.5)

- `fact` 항목은 `evidence`가 한 개 이상이어야 하고, 모든 근거에 `quote`가 있어야 한다. 아니면 `ValidationError`.
- 근거 `slide_id`는 그 발표의 자료에 속해야 한다. 추출 실패 슬라이드면 `ValidationError`.
- 인용 문장(`quote`)이 실제 슬라이드 텍스트와 맞는지는 ⑤의 검증 단계가 판정하고, 결과를 `evidence_status`로 넘긴다. DB는 그 값을 그대로 저장한다.
- `save_analysis`는 `saved_to_note`를 0으로 저장한다 (§4.7: AI 결과 자동 저장 금지).

---

## 7. 시드 (`seed.py`)

`mockups/index-v2.html`의 가상 데이터를 그대로 옮긴다.

**학회 구조**
- 학회: `ACL 2026 (가상)`, `is_fictional=1`
- 호실 4개(101–104), 세션 8개(호실마다 오전·오후), 발표 40개(발표당 20분)
- 공통 일정 4개: 개회, 점심, 초청강연, 시상식
- 날짜는 2026-10-15 하루

**자료와 슬라이드**
- 101-a1 발표에는 목업의 슬라이드 8장과 초록을 넣는다.
- 나머지 발표에는 목업의 기본 슬라이드 6장 템플릿을 넣는다.
- 모든 슬라이드 텍스트는 `text_layer`·T1로 넣는다.

**목업의 예외 사례**

| 발표 | 처리 |
|---|---|
| 101-a2 | `ai_processing='not_allowed'` |
| 104-p3 | 자료 없음 |
| 102-a1 | 5번 슬라이드 `extraction_failed=1` |

**사용자**
- 가상 사용자 3명을 만든다: 주최자, 101호 오전 세션 호스트, 참가자. 이메일은 `@example.com`이다.
- 참가자에게 테스트 프로필(`prototype-spec.md` §3.1)과 목업의 기본 일정 3개를 넣는다.
- 비밀번호는 `seed-password`이다 (가상 계정). README에 적는다.

이미 DB 파일이 있으면 멈춘다. `--force`를 주면 지우고 다시 만든다.

---

## 8. 테스트

`tests/conftest.py`에서 인메모리 DB(`:memory:`)에 마이그레이션을 적용한 `conn` fixture를 제공한다.

| 대상 | 확인 내용 |
|---|---|
| 마이그레이션 | 두 번 실행해도 결과가 같다. `user_version` = 마지막 파일 번호. FK가 켜져 있다 |
| 제약 | 잘못된 enum, starts_at ≥ ends_at, slide_part의 source·tier 불일치, 벡터 길이 불일치를 막는다 |
| 노트 중복 | 같은 사람·같은 슬라이드 노트, 같은 사람·같은 발표 전체 메모가 하나씩만 생긴다 |
| 인증 | 회원가입, 로그인 성공·실패, 이메일 대소문자 무시, 해시에 평문이 없음 |
| 권한 | 역할(organizer/다른 세션 host/담당 host/speaker/attendee/비멤버) × 동작 표 형태의 parametrize 테스트 |
| 자료 열람 | visibility 3종 × 사용자 종류 |
| AI 게이트 | 비허용 자료, 준비 전 자료, 추출 실패 슬라이드, T3 분리, 자료 없음의 사유 코드 |
| 분석 저장 | 근거 없는 fact 거부, 다른 발표 슬라이드 인용 거부, 저장 직후 `saved_to_note=0` |
| 내 일정 | 다른 호실 attend 발표끼리 겹치면 충돌. material_only는 충돌에서 제외 |
| 임베딩 | 넣었다 꺼낸 값이 같다 (float32 오차 내). 덮어쓰기. 없는 대상 거부 |
| 이벤트 로그 | 노트 본문 키 거부 |
| 시드 | 임시 파일 DB에 시드를 끝까지 실행한 뒤 개수를 확인한다 (발표 40, 슬라이드 수) |

---

## 9. 문서 변경

- `docs/adr-001-sqlite.md`: SQLite와 `sqlite3`를 선택한 결정 기록. PostgreSQL·pgvector로 옮길 조건(동시 쓰기, 벡터 규모)도 적는다.
- `AGENTS.md` §6: DB를 SQLite로 확정하고 임베딩 저장 방식을 적는다. 검색 행의 pgvector 언급은 "③에서 결정"으로 바꾼다.
- `AGENTS.md` §7: `backend/` 설치·테스트·시드 명령어를 채운다.
- `backend/README.md`: 팀원용 사용법. 연결, 마이그레이션, 임베딩 함수 예시를 담는다.
