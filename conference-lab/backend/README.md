# conflab_db · conflab_api

Conference Lab의 SQLite 데이터 계층(`conflab_db`)과 목업 화면을 DB에 연결하는 프로토타입 API(`conflab_api`).

DB 계층 설계: `../docs/superpowers/specs/2026-11-04-sqlite-db-design.md`

## 설치와 테스트

iCloud 동기화를 피하려고 가상환경 이름을 `.venv.nosync`로 쓴다.

```bash
cd conference-lab/backend
export UV_PROJECT_ENVIRONMENT=.venv.nosync
uv sync
uv run pytest -q
```

## 가상 학회 DB 만들기

```bash
uv run python -m conflab_db.seed data.nosync/conflab.db          # 이미 있으면 멈춤
uv run python -m conflab_db.seed data.nosync/conflab.db --force  # 지우고 다시 만듦
```

목업(`../mockups/index-v2.html`)의 가상 학회가 들어간다. 모든 데이터는 가상이다.

- 학회: ACL 2026 (가상)
- 규모: 호실 4개, 세션 8개, 발표 40개
- 가상 계정 3개 (비밀번호는 모두 `seed-password`):

| 이메일 | 역할 |
|---|---|
| `organizer@example.com` | 주최자 |
| `host@example.com` | 101호 오전 세션 호스트 |
| `attendee@example.com` | 참가자 (프로필, 일정 3개) |

## 목업 화면을 DB에 연결해서 실행 (목업 v3)

브라우저는 SQLite 파일을 직접 읽지 못하므로 FastAPI 서버가 화면(`../mockups/index-v3.html`)과 DB 사이를 잇는다.

```bash
uv run python -m conflab_db.seed data.nosync/conflab.db          # DB가 없을 때 한 번
uv run uvicorn conflab_api.app:app --reload --port 8000           # http://localhost:8000
```

- 가상 계정으로 로그인한다 (로그인 화면에 계정 버튼이 있음).
- DB 경로를 바꾸려면 `CONFLAB_DB=경로`를 앞에 붙인다.
- 로그인 세션은 서버 메모리에만 있어서, 서버를 다시 켜면 다시 로그인해야 한다.
- 처음 상태로 돌리려면 서버를 끄고 `seed ... --force`로 DB를 다시 만든다.

화면에서 하는 일이 저장되는 테이블:

| 화면 | 테이블 |
|---|---|
| ☆ 내 일정 저장 · 자료만 저장 | `schedule_item` |
| 연구 프로필 | `research_profile` |
| 슬라이드 노트 · 발표 전체 메모 | `note` |
| 내 연구와 연결해 보기 | `analysis`, `analysis_item`, `analysis_evidence` |
| 선택한 항목 저장 | `analysis_item.saved_to_note` |
| 유용함 · 근거 틀림 · 관련 없음 | `feedback` |
| 추천 "관련 없음" (✕) | `feedback` (`recommended_talk_id`) |
| 일정 저장·분석 실행 기록 | `event_log` |

아직 DB에 없는 것:

- **연구 연결 분석은 가짜다.** `conflab_api/mock_analysis.py`가 목업의 예시 결과(101호 10:00 발표 1건)를 돌려주고, 진짜 결과처럼 DB에 저장한다. 다른 발표는 "근거 부족"(항목 0개)이 나온다. 그래도 AI 게이트(`material.ai_usable_slides`)를 거치고, 인용이 슬라이드 텍스트에 실제로 있을 때만 "인용 확인됨"으로 저장한다.
- **자료 기반 요약과 추천(◎, 추천 이유)** 은 아직 테이블이 없어서 HTML 안에 고정돼 있다.
- 슬라이드 이미지는 없다. 슬라이드 텍스트(`slide_part`)로 화면을 그린다.

## 실제 공개 발표 데모 (중간보고)

가상 학회 안에 실제 공개 발표 1건과 prototype 파이프라인의 실제 결과(검증 포함)를 넣는다. 나머지는 계속 가상이다.

```bash
# 1. prototype에서 데모 묶음 만들기 (analyze + verify를 먼저 돌려야 함)
cd ../prototype && UV_PROJECT_ENVIRONMENT=.venv.nosync uv run python -m conflab export-demo
# 2. DB에 넣기 (seed 다음에, 다시 돌리면 바꿔 넣음)
cd ../backend && uv run python -m conflab_api.real_demo data.nosync/conflab.db data.nosync/real_demo_pack.json
```

- 105호 "실제 자료 데모" 세션(11:00–11:20)에 발표가 생긴다. `talk.demo_label`이 있어서 화면에 "(가상)" 대신 "실제 공개 발표자료 · 실제 파이프라인 결과"가 붙는다 (마이그레이션 `002_real_demo.sql`).
- 슬라이드는 실제 PNG를 보여 준다 (`GET /api/slides/{id}/image`, 열람 권한 확인, `prototype/data.nosync/extracted` 아래 파일만, `CONFLAB_IMAGE_ROOT`로 바꿈).
- "내 연구와 연결해 보기"는 미리 만든 결과(`prepared_analysis`)를 AI 게이트(`material.ai_usable_slides`)를 거쳐 저장한다. 추출 실패 슬라이드만 인용한 사실은 빠진다. 결과를 만든 프로필과 지금 프로필이 다르면 그 사실을 "근거 부족" 항목으로 알린다. 노트는 쓰지 않은 결과라 기록은 "노트 제외"로 남는다.
- 데모 묶음에는 덱 텍스트가 들어 있어 `data.nosync/`에만 둔다 (커밋하지 않음).

## 사용법

```python
from conflab_db import open_db, conference, material, personal

conn = open_db("data.nosync/conflab.db")   # 연결 + 마이그레이션

with conn:                                  # 쓰기는 with conn: 으로 묶어야 commit된다
    personal.save_schedule(conn, user_id, talk_id, "attend")

tt = conference.timetable(conn, conference_id, "2026-10-15")
```

- 모든 함수의 첫 인자는 `conn`이다. 결과는 `dict` 또는 `list[dict]`.
- 실패하면 `conflab_db.errors`의 `NotFound`, `PermissionDenied`, `Conflict`, `ValidationError`, `AuthError` 중 하나를 던진다.

## 임베딩 (팀원용)

벡터는 `embedding` 테이블에 float32 BLOB으로 저장한다. `target_id`가 가리키는 대상:

| target_type | target_id |
|---|---|
| `slide` | `slide.id` |
| `abstract` | `talk.id` (초록) |
| `profile` | `user.id` (연구 프로필) |

```python
import numpy as np
from conflab_db import open_db, embedding, material

conn = open_db("data.nosync/conflab.db")

# AI 처리 허용 자료의 슬라이드 텍스트만 꺼낸다 (이 함수 외의 경로로 꺼내지 않는다)
gate = material.ai_usable_slides(conn, talk_id)
for s in gate["slides"]:
    text = "\n".join(p["text"] for p in s["parts"])   # T1·T2만. T3(VLM)는 s["weak_parts"]
    vec = model.encode(text)                           # bge-m3, np.float32
    with conn:
        embedding.put_embedding(conn, "slide", s["slide_id"], "BAAI/bge-m3", vec)

# 전부 읽어서 행렬로
ids, blobs = zip(*embedding.iter_embeddings(conn, "slide", "BAAI/bge-m3"))
matrix = np.stack([np.frombuffer(b, dtype=np.float32) for b in blobs])
```

- 같은 (target_type, target_id, model)로 다시 넣으면 덮어쓴다.
- 슬라이드·발표·사용자가 지워지면 벡터도 트리거로 같이 지워진다.

## 스키마 바꾸기

`conflab_db/migrations/`에 다음 번호 파일(`002_add_xxx.sql`)을 추가한다.

- 이미 적용된 `001_init.sql`은 고치지 않는다.
- `open_db`가 새 파일만 적용한다.
