# ADR-001: 프로토타입 DB로 SQLite를 쓴다

- 날짜: 2026-11-04
- 상태: 채택
- 관련: `docs/superpowers/specs/2026-11-04-sqlite-db-design.md`, AGENTS.md §6

## 배경

- 2차 기획서 14p와 AGENTS.md §6은 PostgreSQL + pgvector를 후보로 적었다.
- 지금은 실제 서비스로 옮기기 위한 프로토타입 단계이고, 팀은 2인이다.
- DB 구축(김수형)과 임베딩·추천(팀원)을 나눠 진행한다.

## 결정

- DB는 SQLite 파일 하나를 쓴다.
- 접근은 표준 라이브러리 `sqlite3`와 원본 SQL로 한다. ORM은 쓰지 않는다.
- 스키마는 `backend/conflab_db/migrations/NNN_*.sql`에 두고 `PRAGMA user_version`으로 적용 상태를 기록한다.
- 임베딩 벡터는 `embedding` 테이블에 float32 BLOB으로 저장한다. 벡터 검색 방식은 하위 프로젝트 ③에서 정한다.
- HTTP 서버(FastAPI 등)는 이 단계에서 만들지 않는다.

## 이유

- 별도 DB 서버를 띄우지 않아도 된다. 파일 하나를 팀원과 주고받을 수 있다.
- 런타임 의존성이 없다.
- 학회 한 곳 규모(발표 수십~수백 개, 슬라이드 수천 장)에서는 성능 문제가 없다고 예상한다. 측정은 하지 않았다.

## 포기한 것

- PostgreSQL FTS, pgvector의 DB 안 벡터 검색.
- 여러 프로세스가 동시에 쓰는 상황의 처리량. WAL 모드에서도 쓰기는 한 번에 하나다.

## PostgreSQL로 옮길 조건

아래 중 하나가 확인되면 다시 검토한다.

- 여러 사용자가 동시에 쓰는 서비스 데모에서 `database is locked` 오류가 반복된다.
- 벡터 수가 늘어 파이썬 쪽 전수 비교가 응답 시간 목표를 넘는다.
- 배포 환경이 여러 서버 인스턴스를 요구한다.

옮길 때 SQL은 대부분 그대로 쓸 수 있다. 바뀌는 부분:
- `strftime` 기본값
- `json_valid` CHECK
- 부분 인덱스 문법
- BLOB 벡터 → `halfvec`
