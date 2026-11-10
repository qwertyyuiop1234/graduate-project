# 1단계 프로토타입 명세

- 작성일: 2026-10-27 (인터뷰 결과)
- 갱신: 2026-11-02. 2차 피드백과 조사 결과를 반영했다 (`midterm-plan.md`, `professor-feedback.md`)
- 상태: **2주차 구축 중 (2026-11-10).** 수집·매니페스트·추출기 v0·추출 라벨 도구(1주차)와 검색 비교·관련도 라벨 도구(2주차)가 `../prototype/`에 있다 (사용법: `../prototype/README.md`). 생성·검증은 Gemini 모델 확정 후
- 기준: `../AGENTS.md` §4·§5·§10.1, 2차 기획서 13·15·17p

---

## 1. 목적

기획서 1단계 **기술 검증**에 2차 피드백의 중간보고 요구를 더한다.

| 확인할 것 | 피드백 |
|---|---|
| 발표자료에서 슬라이드 단위 텍스트를 얼마나 잘 뽑는가 | R3 |
| 프로필 질의가 관련 슬라이드·발표를 위로 올리는가 | R3 |
| 생성된 `fact`가 인용 슬라이드와 실제로 맞는가 | R4 |
| 같은 모델의 범용 사용(B0·B1)과 비교해 무엇이 다른가 | R5 |
| 슬라이드 한 장을 끝까지 따라가는 구체 사례 1건 | R3 |

결과는 스크립트 실행과 HTML 리포트로 확인한다. 중간보고 화면 데모는 목업(`../mockups/`)에 이 파이프라인의 실제 결과 1건을 넣어 따로 만든다.

---

## 2. 결정 사항

| 항목 | 결정 | 근거 |
|---|---|---|
| 샘플 자료 | MLSys·NeurIPS·ICML·USENIX(FAST·OSDI) 공개 발표 슬라이드 15–20개 + 초록. KV cache 후보(`research-2nd-feedback/kv_candidates.tsv`, 조사 표 23건)에서 고르고, "cache"라는 단어만 겹치는 함정 발표(웹 캐시·페이지 캐시) 2–3개를 섞는다 | ACL·EMNLP 최근 본 학회는 공개 슬라이드가 사실상 없음 (`midterm-plan.md` F9–F11) |
| 수집 | 덱 목록 `eval/decks.tsv`(20개: 후보 17 + 함정 3). `conflab collect`가 robots.txt를 확인하고 호스트당 10초 간격으로 PDF와 초록 페이지를 받는다. 매니페스트(URL, sha256, 수집일, 라이선스 상태, 초록 페이지가 그 덱 PDF를 링크하는지)를 남긴다. Underline은 쓰지 않고, Speaker Deck은 `fetch=manual`로 손으로 받는다 | AGENTS §11 |
| 형식 | PDF 위주. PPTX가 있으면 함께 쓴다 | |
| 언어 | 덱은 영어 위주. 한국어 덱은 선택(if(kakao) 등 손으로 몇 개). 프로필은 한·영 혼합 | |
| 추출 | PyMuPDF(텍스트 레이어 + 슬라이드 PNG), python-pptx(표·차트·노트). 글자가 적은 슬라이드(15–20단어 미만)만 OCR. 그림·차트는 VLM 설명. 필드마다 출처 기록(`text_layer` / `pptx` / `notes` / `ocr` / `vlm`) | `research-2nd-feedback/a-extraction-retrieval.md` §7 |
| 근거 등급 | T1 원문·T2 OCR = `fact` 근거 허용, T3 VLM 설명 = 금지 | AGENTS §4.5 |
| 추출 비교 | 텍스트 레이어만 / + OCR / + VLM 설명 / (선택) Docling | |
| 검색 비교 | 어휘(bm25s, DB가 SQLite로 정해져 PG FTS는 뺌) / bge-m3 dense / bge-m3 sparse / 하이브리드 RRF / + 리랭커(bge-reranker-v2-m3). 질의 3종(영어 키워드 / 원문 / LLM 영어 정리). 애니메이션 단계 슬라이드는 한 단위로 합침 | AGENTS §5, `docs/adr-001-sqlite.md` |
| 생성 비교 | (a) 조회 기반 / (b) 덱 전체 + 검색은 인용 정렬용 / 범용 기준 조건 B0·B1 | AGENTS §5, §10.1 |
| LLM | 생성은 **`gemini-3.8-flash`, Gemini API 무료 구간** (구간 2026-11-02, 모델 2026-11-10 결정). 유료 단가 입력 $0.75·출력 $3.75 / 100만 토큰(2026-12-31까지), 실험 전체 유료 추정 $10–15. 2.5 계열은 2026-12-01 자동 전환 예정이라 제외. 비교하는 모든 조건에 같은 모델 스냅샷을 쓴다. 판정용 다른 계열 모델은 미정(Claude·GPT 키 또는 로컬 오픈 모델). 공급자를 바꿀 수 있는 어댑터 구조로 만든다 | AGENTS §6, §11 |
| 무료 구간 제약 | ① 데이터: 입력·출력이 Google 제품 개선에 쓰이고 사람이 열람할 수 있음 → 다른 사람 프로필은 `profile-consent.md` 동의 후에만 보냄. ② 한도: 분당·일일 요청 수 제한 → 생성 호출 추정 약 290회(24쌍 × 조건 4 × k=3)에 검증·질의 정리 호출이 더해짐. 실행을 며칠에 나누고 결과를 캐시. 쓸 모델의 무료 한도는 AI Studio에서 확인 | 약관 확인 2026-11-02 |
| 결과 형태 | CLI 실행 → JSON 저장 + HTML 리포트 (슬라이드 근거와 결과 나란히) | |
| 채점 | 2인 블라인드 판정 + Cohen's κ. 아이디어는 프로필 주인이 평가 | §5 |
| 환경 | uv + `pyproject.toml` | |
| 저장소 | 작업 폴더 `졸프/`(iCloud) + git 데이터 `~/dev/graduate-project.git` + GitHub private `qwertyyuiop1234/graduate-project`. 덱 원본은 `prototype/data.nosync/`, 가상환경은 `.venv.nosync` (iCloud·git 모두 제외) | AGENTS §7 |

---

## 3. 연구 프로필

### 3.1 테스트 프로필 (사용자 실제 연구, 원문 유지)

| 필드 | 값 |
|---|---|
| 연구 주제 | kv cache reuse / inference optimization |
| 현재 해결하려는 문제 | skillagent에서 kv cache reuse에 최적화된 skill schema |
| 관심 키워드 | kv cache, ai system, inference optimization, gpu programming, llm |

- 샘플 원천을 시스템 학회로 바꿔서, 이전의 "프로필은 시스템 분야인데 샘플은 ACL·EMNLP" 불일치는 해소되었다.
- worked example 덱 후보: **CacheSlide(FAST'26, 권장)**, EPIC(ICML'25), KVLink(NeurIPS'25). CacheSlide 초록이 "고정 구간과 변하는 구간이 섞인 에이전트 프롬프트"를 다룬다.

### 3.2 추가 프로필

- 5–8명을 모집한다 (2026-11-02: 5–8명 가능 확인. 연구실 구성원 등, 시스템·ML 분야). 프로필을 받기 전에 `profile-consent.md` 안내문을 보내고 동의를 받는다.
- 각자 프로필 3필드를 쓰고 관심 덱 3개를 고른다. 관련도와 아이디어 평가는 프로필 주인이 직접 한다.
- 모집이 어려우면 테스트 프로필 1개로 worked example과 근거성 지표만 먼저 만든다.

---

## 4. 근거 판정 기준

- `fact`는 인용 슬라이드에 **같은 뜻의 내용**이 있으면 인정한다 (의미 일치).
- **수치는 정규화 후 정확히 일치**해야 인정한다.
- 인용 슬라이드가 `extraction_failed`이거나 근거가 T3(VLM 설명)뿐이면 근거로 쓰지 않는다.
- 사람 라벨 (`fact` 단위):

  | 라벨 | 뜻 |
  |---|---|
  | 지지 | 인용 슬라이드가 `fact`를 완전히 뒷받침 |
  | 부분 지지 | 일부만 뒷받침 |
  | 지지 안 됨 | 인용 슬라이드에 없음. 덱의 다른 슬라이드에 있으면 **오귀속**, 어디에도 없으면 **덱 밖** |
  | 모순 | 인용 슬라이드와 반대 |
  | 판정 불가 | 추출 실패 등 |

- 지지율은 엄격판(부분 지지 = 0)과 관대판(부분 지지 = 0.5)을 모두 보고한다.
- 기준을 넘지 못하면 "근거 부족"이다.

---

## 5. 채점 항목 (HTML 리포트)

| 항목 | 방식 | 쓰임 |
|---|---|---|
| 추출 품질 | 슬라이드별 OK / 부분 / 실패. 50장은 손으로 전사해 단어 재현율 측정 | 추출 비교 |
| 검색 관련도 | 0–3 (TREC DL 정의). 모든 시스템의 상위 10개를 합친 풀만 판정 | 검색 비교 (nDCG@5·10, Recall@10, MRR) |
| 사실 근거 | §4 라벨 | 지지율, 오귀속률, 인용 정밀도·재현율, 수치 일치율 → R4 |
| 검증기 정확도 | 자동 판정 vs 사람 라벨. 망가뜨린 `fact` 30–50개 포함 | 검증기 정밀도·재현율, κ |
| 아이디어 | 프로필 주인의 블라인드 쌍대 선호(주) + 1–5점(적합도·구체성·실행 가능성·유용성·근거 추적성). 독창성은 묻지 않는다 | 범용 LLM 비교 → R5 |
| 재입력 부담 | 행동 수, 직접 넣은 문자 수, 턴 수, 시간. 첫 발표 / n번째 발표 | R5 |

- 비율은 Wilson 95% 신뢰구간과 함께 보고한다.
- 결과는 "실현 가능성 파일럿"으로 쓴다.
- (이전 판에서는 아이디어 유용성을 4단계로 미뤘다. 2차 피드백 R5 때문에 중간보고 파일럿에서 평가한다.)

---

## 6. 산출물

`[있음]`은 만든 것이다 (2026-11-10 기준 모두 구현). 실행 결과(생성·라벨)는 §8.

```
prototype/
├── pyproject.toml, uv.lock, Makefile, README.md   [있음]
├── conflab/
│   ├── collect.py       [있음] 덱 PDF·초록 수집, 10초 간격(리다이렉트 단계마다), 매니페스트
│   ├── robots.py        [있음] robots.txt 해석 (RFC 9309: 와일드카드, 가장 긴 규칙)
│   ├── extract.py       [있음] PDF → 슬라이드 JSONL + PNG, 상태·플래그, PPTX 병합
│   ├── pptx_extract.py  [있음] PPTX 텍스트·표·차트 데이터·노트 (T1)
│   ├── ocr.py           [있음] Tesseract (T2), 글자 적은 슬라이드만
│   ├── sample.py, review.py, stats.py  [있음] 추출 라벨 표본 50장, 라벨링 HTML, Wilson·κ
│   ├── profiles.py, corpus.py  [있음] 프로필 → 질의 3종, 검색 단위 (슬라이드·초록, near-dup 합치기)
│   ├── encoders.py      [있음] bge-m3 dense·sparse, bge-reranker-v2-m3 (로컬), 임베딩 캐시
│   ├── retrieve.py      [있음] bm25 / dense / sparse / RRF 3종 / 리랭커, 발표 순위
│   ├── relevance.py     [있음] 관련도 풀(상위 10 합집합), 라벨링 HTML(0–3), nDCG·Recall·MRR
│   ├── llm.py           [있음] Gemini REST (gemini-3.8-flash): AI 게이트, 요청 해시 캐시, 메타데이터 기록, 재시도·한도 중지
│   ├── prompts.py       [있음] B0·B1·ours 지시문·스키마, 질의 정리·VLM·판정 프롬프트, prompt_sha
│   ├── analyze.py       [있음] B0 · B1 · ours_a(검색한 슬라이드만) · ours_b(덱 전체 + 검색 힌트) × k
│   ├── verify.py        [있음] 코드 검사(인용·숫자·추출 실패) → MiniCheck-Flan-T5-Large → 판정 모델
│   ├── judge.py         [있음] Claude 판정 (선택 의존성, 동의 2번, 대체 모델 표시)
│   ├── factlabel.py     [있음] 사실 근거 라벨 묶음(B0 문장·fact·망가뜨린 fact), 블라인드 HTML, 지표·κ·판정 확정
│   ├── prefs.py         [있음] 프로필 주인 블라인드 쌍대 비교 + 1–5점, 승률
│   ├── report.py        [있음] 결과 리포트, worked example (슬라이드 한 장을 끝까지)
│   ├── stage3.py        [있음] 자료 기반 요약(문장마다 근거·인용 검사), 발표 추천 + 이유 한 문장
│   ├── compare_extract.py [있음] Docling 추출 비교 (OCR 포함·제외), 전사 대비 재현율
│   └── cli_ai.py        [있음] llm-queries · analyze · verify · vlm · fact-pool/eval · prefs/-eval · report · worked-example · burden · summarize · recommend · export-demo
├── image_search/        [있음] 선택 실험: 슬라이드 이미지 검색 (colSmol-256M, 별도 환경)
├── tests/               [있음] pytest 109개 (백엔드 156개)
└── data.nosync/         덱 원본·초록·추출 결과·라벨링 HTML·손 전사 (iCloud·git 제외)
eval/
├── decks.tsv            [있음] 수집할 덱 목록 (커밋)
├── manifest.jsonl       [있음] URL, sha256, 수집일, 라이선스 상태 (커밋)
├── profiles/            프로필 원문 + 동의 기록 (git 제외)
├── test_profile.json    [있음] 본인 테스트 프로필 p00 (§3.1, 커밋)
├── runs/                [있음] 검색 실행 결과 (ID·점수만) + 모델 리비전 메타 (커밋)
└── labels/              추출·관련도·근거·아이디어 라벨, 슬라이드 ID와 수치만 (커밋)
backend/ (팀원 DB·API에 추가)
├── conflab_db/migrations/002_real_demo.sql  [있음] talk.demo_label, prepared_analysis
├── conflab_db/demo.py, conflab_api/real_demo.py, real_analysis.py  [있음] 실제 공개 발표 1건 + 파이프라인 결과 가져오기, AI 게이트 거쳐 저장
└── conflab_api/app.py   [있음] 슬라이드 이미지 API (열람 권한 + 허용 폴더만), 실제 발표는 미리 만든 결과로 분석
frontend/                [있음] React 참가자 화면 (Vite): 시간표·내 일정·발표 상세·내 연구 연결·노트·요약·프로필, FastAPI가 /app/에서 제공, E2E 20개
mockups/index-v3.html    [있음] 실제 발표는 "(가상)" 대신 "실제 공개 발표자료 · 실제 파이프라인 결과", 슬라이드 이미지 표시
```

---

## 7. 미정 (구축 전 결정 필요)

| 항목 | 상태 |
|---|---|
| 생성 LLM | **`gemini-3.8-flash`로 결정 (2026-11-10).** 키 확인 완료. 같은 코드 경로를 `gemini-3.6-flash`로 시험 실행해 확인함(결과는 data.nosync/smoke/, 실험에 안 씀). 3.8-flash는 2026-11-10 저녁 계속 503(과부하)·시간 초과라 실험 실행 대기. 무료 한도는 AI Studio Rate limits 화면에서만 보임. 시험에서 3.6-flash는 약 15건 만에 일일 한도 → 실험(약 45회)은 며칠에 나누거나 유료 전환 검토 |
| 판정용 다른 계열 모델 | 코드는 Claude(`claude-opus-5-5`, `CONFLAB_JUDGE_MODEL`로 변경)로 준비. 키(`ANTHROPIC_API_KEY`)·결정 대기. 없으면 MiniCheck만으로 판정하고 "judge unavailable"·"korean_text_unchecked"를 남김 |
| 중간보고 날짜 | 3–4주 후로 확인됨. 정확한 날짜 미정 |
| 프로필 제공자 | 5–8명 가능으로 확인됨. 명단·동의 미수집 |
| 저장소 | **결정** (§2) |
| 역할 분담 | 미정 (문서·AI 담당 / 웹·평가 담당) |
| worked example 덱 | CacheSlide 권장, 확정 전 |
| 임베딩 모델 | 기본안 bge-m3 (로컬, transformers로 직접 실행, FlagEmbedding과 같은 계산). 비교 후보 Qwen3-Embedding-0.6B 등. 프로토타입은 `data.nosync/index/`에 캐시하고, 웹 연결 때 `conflab_db.embedding`에 넣는다 |
| OCR 엔진 | v0는 Tesseract 5.5(영어 `eng`만 설치됨, 한국어 덱이면 `kor` 추가 필요). PaddleOCR과는 추출 비교로 확정 |
| 의미 일치 자동 검사 | **둔다로 결정.** 방식은 AGENTS §4.5. 정확도는 사람 라벨로 측정 |
| 관련도 척도 | **0–3 (TREC DL 정의)로 결정** |
