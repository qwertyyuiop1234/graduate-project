# Conference Lab

> 학회 발표 내용을 슬라이드 근거와 함께 내 연구에 연결하는 웹 플랫폼

**건국대학교 2026학년도 2학기 졸업프로젝트 I (3177-003)**

| 항목 | 내용 |
|---|---|
| 프로젝트명 | Conference Lab |
| 개발 기간 | 2026.09 ~ 2026.12 |
| 참여 팀원 | 이승현 ([@qwertyyuiop1234](https://github.com/qwertyyuiop1234)), 김수형 ([@rlatngud0210](https://github.com/rlatngud0210)) |
| 형태 | 독립 반응형 웹 (앱 설치 없이 링크·QR로 접속) |

---

## 프로젝트 소개

여러 발표장이 동시에 열리는 오프라인 학회에서 참가자는 일정 앱, PDF 뷰어, 메모 앱, ChatGPT를 오가야 합니다.
발표를 읽는 일과 그 내용을 내 연구에 적용해 보는 일이 서로 다른 도구에서 따로 일어납니다.

Conference Lab은 **발표 탐색 → 일정 → 자료 열람·노트 → 내 연구 연결**을 한 흐름으로 잇습니다.
연구 프로필은 학회에 들어올 때 한 번만 입력하고, 모든 발표에서 다시 씁니다.
핵심 기능인 **내 연구 연결**은 발표 자료를 내 연구에 적용할 아이디어를 제안하고,
그 근거가 된 사실마다 **쪽 번호와 원문 인용, 자동 검증 결과**를 함께 보여 줍니다.

## 주요 기능

| 단계 | 기능 | 설명 |
|---|---|---|
| 1 탐색 | 발표 추천 | 연구 프로필로 관련 발표 5개를 추천하고, 발표마다 추천 이유를 한 줄로 보여 줌 |
| 2 일정 | 시간표 · 내 일정 | 저장한 발표의 시간이 다른 호실 발표와 겹치면 표시. 발표장 위치와 이동 순서 안내 |
| 3 열람 | 슬라이드 뷰어 · 노트 | 슬라이드마다 개인 노트를 남기고 자동 저장. 자료 기반 요약 |
| 4 연결 | **내 연구 연결 (핵심)** | 사실(근거 슬라이드 + 원문 인용)과 AI 제안(적용 아이디어·조건·후속 과제)을 나눠 보여 줌. 사실을 누르면 근거 슬라이드가 바로 열림 |
| 관리 | 주최자 · 호스트 · 발표자 | 학회·발표장·세션 구성, 발표자 초대, 발표자 PDF 업로드와 공개 범위·AI 처리 허용 설정 |

권한 검사는 모두 서버(API)에서 합니다. AI 처리를 허용하지 않은 자료는 외부 API로 보내지 않습니다.

## 데모

가상 학회(ACL 2026 가상)와 실제 공개 발표 자료로 만든 데모 화면입니다.

| 시간표 (겹치는 일정 표시) | 연구 프로필 기반 추천 |
|---|---|
| ![시간표](conference-lab/docs/images/demo-timetable.png) | ![추천](conference-lab/docs/images/demo-recommend.png) |

| 내 연구 연결 (사실마다 근거 슬라이드) | 내 일정 (이동 순서·평면도) |
|---|---|
| ![내 연구 연결](conference-lab/docs/images/demo-research-link.png) | ![내 일정](conference-lab/docs/images/demo-my-schedule.png) |

| 슬라이드 뷰어 · 슬라이드별 노트 | 내 연구 연결 요청 화면 |
|---|---|
| ![뷰어](conference-lab/docs/images/demo-viewer-note.png) | ![연결 요청](conference-lab/docs/images/demo-connect.png) |

최종 발표 자료: [`conference-lab/docs/presentation/ConferenceLab_최종발표.pdf`](conference-lab/docs/presentation/ConferenceLab_최종발표.pdf)

> 화면 속 발표 슬라이드(CacheSlide, FAST 2026 등)는 학회에 공개된 발표 자료이며, 데모에서 짧은 인용으로만 씁니다. 원본 PDF는 저장소에 넣지 않았습니다.

## 시스템 구조

```
연구 프로필 ─┐
             ├─▶ ① 근거 조회 ─▶ ② 근거 기반 생성 ─▶ ③ 인용 검증 ─▶ 사실(근거) + AI 제안
발표 슬라이드 ┘   BM25 · bge-m3     Gemini API          코드 검사 · MiniCheck
                  RRF · 리랭커      (외부)               (로컬)
```

- 검색과 검증은 로컬 서버에서 하고, 외부 LLM(Gemini)에는 질의 정리와 글쓰기에 필요한 글만 보냅니다.
- 웹 화면은 API에 작업을 맡기고, 별도 AI 작업자가 작업 대기열에서 꺼내 처리합니다.

## 기술 스택

| 영역 | 사용 기술 |
|---|---|
| Frontend | React 19, Vite 5, Astryx 디자인 시스템 |
| Backend | Python 3.12+, FastAPI, SQLite, PyMuPDF |
| AI 파이프라인 | BM25(bm25s), bge-m3 dense·sparse, RRF, cross-encoder 리랭커, Tesseract OCR, Gemini API |
| 도구 | uv, pytest, Playwright(E2E) |

## 저장소 구성

```
conference-lab/
├── frontend/     참가자 화면 + 주최자 관리 화면 (React)
├── backend/      conflab_api (FastAPI) · conflab_db (SQLite 계층, 마이그레이션, 권한)
├── prototype/    덱 수집 · 슬라이드 추출(텍스트·PPTX·OCR) · 검색 비교 · 평가 도구
├── eval/         덱 목록, 추출·관련도 라벨, 검색 실험 결과
├── docs/         기획·설계 문서, ADR, 교수님 피드백 반영 기록, 발표 자료
├── scripts/      전체 실행(run-all.sh), 데이터 동기화
└── AGENTS.md     프로젝트 정의와 개발 규칙
```

### 공개 범위

졸업프로젝트의 핵심 로직인 **근거 생성·검증 모듈**은 공개 저장소에서 구현을 뺐습니다.
아래 모듈은 인터페이스만 남아 있고, 호출하면 `비공개 모듈` 오류를 냅니다.

`prototype/conflab/` 의 `prompts` · `analyze` · `verify` · `judge` · `factlabel` · `prefs` · `live` · `stage3`

API 키, 개인 연구 프로필 원문, 원본 발표 자료(PDF)도 커밋하지 않습니다.
그 밖의 코드(웹 화면, API, DB, 수집·추출·검색, 평가 도구)는 모두 공개합니다.

## 실행 방법

필요한 것: Python 3.12+, [uv](https://docs.astral.sh/uv/), Node.js 20+

```bash
# 1. 설정 파일 (API 키 없이도 가상 학회 화면은 실행됨)
cp .env.example .env

# 2. 화면 빌드
cd conference-lab/frontend && npm ci && npm run build && cd -

# 3. 가상 학회 DB 생성 (처음 한 번)
python3 conference-lab/run.py seed

# 4. API 서버 실행 → http://localhost:8000/app/
python3 conference-lab/run.py api
```

가상 계정 (비밀번호는 모두 `seed-password`, 모든 데이터는 가상):

| 이메일 | 역할 |
|---|---|
| `organizer@example.com` | 주최자 |
| `host@example.com` | 세션 호스트 |
| `attendee@example.com` | 참가자 |

- 학회 날짜가 지나도 학회 중 화면을 보려면 주소 끝에 `?now=2026-10-15T10:52`를 붙입니다.
- 실시간 AI 기능(추천·요약·내 연구 연결)은 비공개 모듈을 쓰는 AI 작업자가 필요하므로, 공개 저장소만으로는 실행되지 않습니다.
- 자세한 설정: [`conference-lab/docs/environment-setup.md`](conference-lab/docs/environment-setup.md)

테스트:

```bash
cd conference-lab/backend   && UV_PROJECT_ENVIRONMENT=.venv.nosync uv run pytest -q
cd conference-lab/prototype && make setup && make test
```

## 실험 결과 요약

같은 발표 13개와 연구 프로필 11개로 네 가지 방식을 비교하고, 답을 문장으로 나눠 다른 회사 LLM(Claude)이 판정했습니다.

| 방식 | 슬라이드로 뒷받침된 사실 비율 |
|---|---|
| B0 · Gemini에 자유 질문 | 50% (57/114) |
| Claude에 자유 질문 | 79% (263/334) |
| B1 · Gemini + 출력 스키마 고정 | 100% (47/47) |
| **우리 시스템** · 스키마 + 검색 + 검증 | **100% (89/89)** |

- 정확도는 B1과 같고, 차이는 사실마다 **자동 검증 결과를 함께 보여 준다**는 점입니다. 일부러 틀리게 만든 사실 40개는 검증기가 모두 잡았습니다.
- 검색 방식 일곱 가지(nDCG@10 0.62~0.70)는 이번 실험에서 통계적으로 의미 있는 차이가 없었습니다.
- 내 연구 연결 1회 비용은 Gemini 3.8 Flash 기준 약 0.013달러(약 18원)입니다.

## 문서

- [프로젝트 정의와 개발 규칙 (AGENTS.md)](conference-lab/AGENTS.md)
- [프로토타입 명세](conference-lab/docs/prototype-spec.md) · [중간보고 계획](conference-lab/docs/midterm-plan.md)
- [교수님 피드백 반영 기록](conference-lab/docs/professor-feedback.md)
- 설계 결정 (ADR): [SQLite](conference-lab/docs/adr-001-sqlite.md) · [관리자 삭제](conference-lab/docs/adr-002-admin-hard-delete.md) · [초대 메일](conference-lab/docs/adr-003-invitation-email.md) · [학회 주소](conference-lab/docs/adr-004-conference-address.md)
