# conflab_db

Conference Lab의 SQLite 데이터 계층. 설계: `../docs/superpowers/specs/2026-11-04-sqlite-db-design.md`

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
