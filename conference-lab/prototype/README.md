# prototype — 1단계 파이프라인

개인 키·메일·DB 설정은 저장소 루트 `.env`로 관리합니다. 팀 설정과 실행 명령: [환경 설정 안내](../docs/environment-setup.md). API는 `python3 conference-lab/run.py api`, 작업자는 `python3 conference-lab/run.py worker`를 저장소 루트에서 실행합니다.

명세: `../docs/prototype-spec.md`. 주차 계획: `../docs/midterm-plan.md` §4.

지금 있는 것:
- 1주차: 덱 수집 → 매니페스트 → 슬라이드 단위 추출(텍스트 레이어·PPTX·노트·OCR) → 추출 품질 라벨 도구.
- 2주차: 검색 비교(BM25 / bge-m3 dense·sparse / RRF / 리랭커) → 관련도 라벨 풀·HTML → nDCG 등 지표.

- 생성·검증·평가 (구현은 공개 저장소에서 제외, 저장소 루트 README의 '공개 범위' 참고): Gemini(`gemini-3.8-flash`)로 B0·B1·ours_a·ours_b 생성 → 코드 검사·MiniCheck·(있으면) Claude 판정 → 사실 근거 라벨·프로필 주인 비교 평가·리포트·worked example → 백엔드 데모 묶음.

## 준비

```sh
brew install uv tesseract     # tesseract: 글자가 적은 슬라이드 OCR (영어 eng)
cd conference-lab/prototype
make setup                    # .venv.nosync에 환경 생성 (iCloud 동기화 제외)
make test
```

`make` 없이 직접 실행할 때는 `export UV_PROJECT_ENVIRONMENT=.venv.nosync`를 먼저 한다.

## 실행 순서

| 단계 | 명령 | 결과 |
|---|---|---|
| 1 수집 확인 | `make collect-dry` | robots.txt 허용 여부와 요청 간격만 출력. 아무것도 받지 않음 |
| 2 수집 | `make collect` | `data.nosync/raw/<deck_id>.pdf`, `data.nosync/abstracts/<deck_id>.txt`, `../eval/manifest.jsonl` |
| 3 추출 | `make extract` | `data.nosync/extracted/<deck_id>/{slides.jsonl, deck.json, pages/sNNN.png}` |
| 4 표본 | `make sample` | `../eval/labels/extraction_sample.tsv` (슬라이드 ID 50개) |
| 5 라벨 | `make review` → `data.nosync/reports/extraction_review.html`을 브라우저로 연다 | 라벨 CSV, 전사 JSONL 내보내기 |
| 6 집계 | `uv run python -m conflab labels-summary a.csv b.csv` | 비율 + Wilson 95% 구간, 두 판정자의 Cohen's κ |
| 7 재현율 | `uv run python -m conflab recall data.nosync/labels/transcripts.jsonl` | `../eval/labels/extraction_recall.tsv` |

| 8 검색 | `make search` | `../eval/runs/retrieval_runs.tsv` (+ `.meta.json`). 첫 실행 때 bge-m3·리랭커를 받는다 (약 4.5GB, `~/.cache/huggingface`) |
| 8a 결과 보기 | `uv run python -m conflab show --qtype raw --top 5` (`--kind talk`이면 발표 순위, 함정 표시) | 화면 출력만 |
| 9 관련도 풀 | `make pool` → `data.nosync/reports/relevance_<프로필>.html` | `../eval/labels/relevance_pool.tsv`, 라벨 CSV 내보내기 |
| 10 검색 지표 | `uv run python -m conflab retrieval-eval eval/labels/relevance_p00_*.csv` | `../eval/runs/retrieval_metrics.tsv` |

- 덱 하나만: `uv run python -m conflab collect --only cacheslide-fast26`, `... extract --deck cacheslide-fast26`
- OCR 비교: `extract --ocr none | low_text | all` (기본 `low_text`, 15단어 미만), `--ocr-threshold 20`
- 덱 하나의 모든 슬라이드 보기: `review --deck cacheslide-fast26 --out data.nosync/reports/cacheslide.html`

## 덱 목록과 수집 규칙

- 목록은 `../eval/decks.tsv`에서 고친다. `role=trap`은 "cache" 단어만 겹치는 함정 발표, `prior_stars`는 조사 보고서의 관련도 추정(라벨 아님).
- robots.txt는 RFC 9309대로 해석한다 (`conflab/robots.py`: `*`·`$` 와일드카드, 가장 긴 규칙 우선). robots.txt가 401·403이면 그 호스트는 전부 금지(`robots_disallowed`), 429·5xx·네트워크 오류면 이번 실행만 금지하고 `robots_unavailable`로 남겨 다음 실행에 다시 시도한다. http·https 외의 주소와 경로형 S3의 Speaker Deck 버킷도 막는다.
- 같은 호스트에는 10초 이상 간격으로 요청한다. 리다이렉트도 한 단계마다 금지 호스트·robots.txt·간격을 다시 확인한다. `--min-interval`은 10 미만으로 내릴 수 없다.
- 다시 실행하면 이미 받은 덱·초록은 요청하지 않는다. 바뀌지 않을 실패(`not_pdf`, `not_found`, `robots_disallowed`)도 다시 요청하지 않는다. 다시 받으려면 `--refresh`(전부) 또는 `--refresh-abstracts`(초록만). `--refresh`가 실패하면 이전의 성공 기록을 유지하고 `last_refresh_error`만 남긴다.
- `decks.tsv`에서 URL을 고치면 그 덱은 새로 받는다.
- Underline·Speaker Deck은 자동 수집하지 않는다 (`load_decks`가 거부). 손으로 받은 덱은 `fetch=manual`로 적고 `data.nosync/raw/<deck_id>.pdf`로 저장한 뒤 `make collect`를 다시 돌리면 해시가 기록된다.
- User-Agent에는 연락처를 넣지 않는다. 넣으려면 `CONFLAB_CONTACT` 환경 변수를 쓴다.

## 검색 (2주차)

- 프로필: `../eval/test_profile.json`(본인 테스트 프로필, 커밋) + `../eval/profiles/*.json`(다른 사람, 커밋 안 함). 필드는 `profile_id`(p01처럼 번호), `topic`, `problem`, `keywords[]`, 선택 `queries{kw, raw, llm}`, `consent{commit_labels}`.
- 커밋 동의: 검색 순위와 관련도 라벨은 관심 분야를 간접적으로 드러낸다. `consent.commit_labels: true`(`docs/profile-consent.md` 동의 4번)인 프로필만 `eval/runs/`·`eval/labels/`에 쓰고, 나머지는 `data.nosync/runs/`·`data.nosync/labels/`에만 쓴다. 그 사람의 라벨 CSV도 `data.nosync/labels/`에 둔다.
- 질의 3종: `kw` 영어 키워드, `raw` 원문(주제 + 문제 + 키워드), `llm` LLM이 정리한 영어 문장. `llm`은 LLM 단계가 생기기 전까지 `queries.llm`에 값이 있을 때만 쓴다. 키워드가 한국어면 `queries.kw`에 영어 키워드를 따로 적는다.
- 검색 단위: 슬라이드 1장(추출 실패 제외, T1·T2 필드만), 초록은 따로. 애니메이션 단계로 거의 같은 슬라이드(`near_dup_prev`)는 한 단위로 합치고, 단어가 가장 많은 슬라이드를 대표로 쓴다.
- 시스템 7개: `bm25`(bm25s, 영어 불용어 + 어간), `dense`·`sparse`(bge-m3), `rrf_dense_bm25`·`rrf_dense_sparse`·`rrf_all`(RRF k=60, 전체 순위를 합친 뒤 자름), `rrf_all+rerank`(rrf_all 상위 30개를 bge-reranker-v2-m3로 재정렬하고, 31위부터는 rrf_all 순서 그대로).
- 발표 순위(`kind=talk`): 슬라이드 최고 순위로 줄 세운 발표와 초록 순위를 RRF로 합친다. `search`가 끝나면 함정 발표 3개가 몇 위에 오는지 출력한다.
- bge-m3는 transformers로 직접 돌린다. dense는 CLS 벡터, sparse는 `sparse_linear.pt` 가중치로, FlagEmbedding `BGEM3FlagModel`과 같은 계산이다. 모델 커밋 해시는 `.meta.json`에 남는다.
- 임베딩은 `data.nosync/index/`에 텍스트 해시로 캐시한다. 다시 돌리면 바뀐 슬라이드만 인코딩한다.
- 관련도 척도 0–3 (TREC DL 정의를 프로필에 맞게 옮김). 등급 2 이상을 "관련"으로 보고 Recall@10·MRR@10을 계산한다. 풀은 모든 실행의 상위 10개 합집합이고, 순서를 섞어 어느 시스템이 찾았는지 숨긴다. 판정자가 둘이면 등급을 평균하고 κ(정확·이진·이차 가중)를 출력한다.
- 라벨링 페이지(추출·관련도 모두): 판정자 이름을 넣어야 선택할 수 있다. 이름은 브라우저에 기억되고, 라벨은 이름별로 저장된다. CSV를 내보낼 때까지 라벨은 그 브라우저에만 있다.
- `--profiles`로 일부 프로필만 돌릴 때는 `--out`·`--local-out`을 따로 줘야 한다 (기본 파일에는 모든 프로필이 들어 있어서 덮어쓰면 사라진다).
- 모든 계산은 로컬에서 한다. 외부 API로 보내는 것이 없다.

## 생성 · 검증 · 평가 (AI 단계)

```sh
# 키는 환경 변수로만 (~/.zshrc 등). 파일에 적지 않는다.
export GEMINI_API_KEY=...
make experiment      # queries → search → pool → analyze → verify → facts → prefs → report → summarize → recommend → demo
```

| 명령 | 하는 일 | 결과 (모두 data.nosync/, 커밋 안 함) |
|---|---|---|
| `llm-queries` | 프로필을 영어 검색 질의로 정리 (질의 유형 `llm`) | `queries/<프로필>.json` |
| `analyze` | 프로필의 `decks` 3개 × 조건 4개(B0·B1·ours_a·ours_b) × k=3 | `analyses/<프로필>/<덱>/<조건>/s<k>.json` |
| `verify` | 코드 검사(인용·숫자·추출 실패) → MiniCheck-Flan-T5-Large → (애매하면) Claude 판정 | `verified/...` (fact마다 근거 확인됨 / 근거 부족) |
| `fact-pool` | 사실 근거 라벨 묶음: B0 문장 + B1·ours fact + 망가뜨린 fact 40개, 블라인드 HTML | `labels/fact_items.jsonl`, `reports/facts_all.html` |
| `fact-eval 라벨.csv...` | 지지율(엄격·관대), 미지지·모순, 오귀속, 인용 정밀도·재현율, 수치 일치, 근거 부족 비율, 검증기 정확도, κ | `../eval/runs/fact_metrics.tsv` (집계만, 커밋) |
| `prefs` / `prefs-eval` | 프로필 주인용 블라인드 비교(ours vs B1·B0), 승률 | `reports/prefs_<프로필>.html`, `../eval/runs/prefs_metrics.json` |
| `report`, `worked-example` | 조건별 결과 리포트, 슬라이드 한 장을 끝까지 따라가는 페이지 | `reports/analysis_<프로필>.html`, `reports/worked_example_*.html` |
| `vlm` | 그림 위주 슬라이드 설명 (T3, fact 근거로는 안 씀) | `extracted/<덱>/vlm.jsonl` |
| `burden --template` / `burden` | 재입력 부담 walkthrough 기록·집계 | `../eval/labels/burden.tsv` |
| `summarize` | 자료 기반 요약 3–5문장 (슬라이드·초록만, 문장마다 근거 슬라이드, 인용 코드 검사) | `summaries/<덱>.json` |
| `recommend` | 발표 순위 상위 5개 + 추천 이유 한 문장 ("AI 생성" 표시) | `recommendations/<프로필>.json` |
| `export-demo` | 검증된 결과 1건 + 요약 + 덱 → 백엔드 데모 묶음 | `../backend/data.nosync/real_demo_pack.json` |

- **게이트**: 모든 LLM 호출은 `conflab/llm.py`의 `Gate.check`를 거친다. 덱은 `decks.tsv`의 `ai_processing=allowed`, 프로필은 `consent.llm: true`일 때만 보낸다. 판정 호출에는 프로필을 넣지 않는다.
- **재현**: 응답은 요청 해시로 `llm_cache/`에 저장해서 다시 보내지 않는다. 결과마다 모델·모델 버전·날짜·프롬프트 해시(`prompt_sha`)를 남긴다. `llm_log.jsonl`에는 메타데이터만 쓴다 (프롬프트·응답 본문·키 없음).
- **무료 구간 하루 한도**: `gemini-3.8-flash` 무료 구간은 모델별 하루 20회다 (2026-11-10 확인, quotaId `GenerateRequestsPerDayPerProjectPerModel-FreeTier`). 그래서 2026-11-11부터 유료 구간을 쓴다 (`docs/profile-consent.md`). 2026-11-10 시험에서 `gemini-3.6-flash`는 성공한 요청 약 15건 만에 일일 한도(429, quotaId `…PerDay…`)에 걸렸다. 한도에 걸리면 명령이 종료 코드 3으로 멈춘다. 받은 응답은 캐시에 남으므로 다음 날 `make experiment`를 다시 돌리면 이어서 진행한다. 실험 전체는 약 45회(질의 1 + 생성 36 + 요약 3 + 추천 5, VLM 제외)라 무료 구간이면 며칠에 나눠야 한다.
- **실험 모델 고정**: `--model`을 바꾸면 결과가 `data.nosync/smoke/<모델>/`로 가서 실험 결과와 섞이지 않는다 (코드 시험용).
- **인용 규칙**: quote는 슬라이드의 연속 구절(4단어 이상)이어야 한다. "..."로 줄인 인용은 근거로 인정하지 않는다 (부정어가 빠질 수 있음).
- **비교 평가 표본**: (ours s0 vs B1 s0), (ours s1 vs B0 s0). 같은 ours 결과를 두 쌍에 쓰지 않으므로 `analyze --samples`는 2 이상이어야 B0 쌍이 생긴다 (기본 3).
- **그림 설명 검색 변형**: `vlm` 다음 `search --with-vlm --out ../eval/runs/retrieval_runs_vlm.tsv --local-out data.nosync/runs/vlm.local.tsv`. 기본 검색과 따로 저장해서 비교한다.
- **판정 모델**: 선택 설치 `uv sync --group judge` + Anthropic 자격 증명. 없으면 MiniCheck만으로 판정하고 결과에 "judge unavailable"로 남는다.
- **데모**: `cd ../backend && uv run python -m conflab_api.real_demo data.nosync/conflab.db data.nosync/real_demo_pack.json`. 가상 학회에 105호 "실제 자료 데모" 세션이 생기고, 화면에 "실제 공개 발표자료 · 실제 파이프라인 결과"로 표시된다.

## 웹 실시간 작업자 (분석·요약·추천)

웹에서 누른 분석·요약·추천을 처리한다. API(`backend/`)가 줄 세운 작업(`ai_job`)을 같은 SQLite 파일에서 가져온다.

```bash
# GEMINI_API_KEY는 환경 변수로만. 기본 DB는 ../backend/data.nosync/conflab.db
UV_PROJECT_ENVIRONMENT=.venv.nosync uv run python -m conflab worker
# 메모리가 부족하면 bge-m3·리랭커 없이 BM25만:  --lexical    (MiniCheck도 빼려면 --no-minicheck)
```

| 작업 | 처리 (`conflab/live.py`) | Gemini 호출 |
|---|---|---|
| 연구 연결 분석 | 질의 정리(프로필당 1번, 캐시) → 덱 안 검색(rrf_all+rerank) → 생성(기본 `ours_b`, `--gen-mode a`) → 코드 검사 + MiniCheck → `analysis` | 1 (+질의) |
| 자료 기반 요약 | `stage3.summarize` → 인용 코드 검사 → `talk_summary` (발표마다 하나, 프로필은 보내지 않음) | 1 |
| 발표 추천 | 학회 전체 검색(슬라이드 + 초록, 로컬) → 발표 순위 → 상위 5개 이유 한 문장 → `recommendation_run` | 최대 5 (+질의) |

- 슬라이드 텍스트는 `conflab_db.material.ai_usable_material`(백엔드 게이트)로만 읽는다. 요청한 사람이 볼 수 있는 자료만 쓰고, 요약은 비공개 자료로 만들지 않는다.
- LLM을 부를 때마다 직전에 그 게이트를 DB에서 다시 읽어 `llm.Gate`를 새로 만든다 (`GatedClient`, `still_usable`: 같은 자료·같은 텍스트인지까지). 작업 중에 AI 처리 허용이 꺼지거나 파일이 바뀌면 보내지 않는다.
- Ctrl-C로 멈추면 처리 중이던 작업을 실패로 남긴다. 다시 시작할 때는 멈춘 작업자의 작업만 정리한다 (살아 있는 다른 작업자의 작업은 두고).
- 노트는 사용자가 그 분석에 포함하기로 고른 경우에만 보낸다. fact의 근거로는 쓰지 않는다 (`prompts.notes_block`).
- 추천 순위에는 AI 처리 허용 자료의 슬라이드와 발표 초록을 로컬 모델로만 쓴다. 자료가 없거나 AI 처리 비허용인 발표는 초록 순위를 슬라이드 순위 대신 쓰고(`live.fuse_talks`), 이유는 LLM으로 만들지 않는다.
- MiniCheck는 영어 전용이다. 근거 슬라이드가 한국어(한글 30% 이상)면 MiniCheck를 쓰지 않는다. 다른 계열 판정 모델(AGENTS §12, 미정)이 정해지기 전까지 그 사실은 "근거 부족 · 인용은 확인, 한국어 의미 검사 못 함"으로 남는다.
- 캐시·호출 기록은 `data.nosync/live/` (실험 캐시와 따로). 시작할 때 모델을 올리고 한 번 돌려 둔 뒤에 살아 있다고 알린다 (약 1분).
- 2026-11-17 실제 실행(이 Mac, 스왑 사용 중): 분석 40–105초, 요약 10초, 추천 2분. 실제 공개 발표(영어) 분석에서 사실 4개 모두 확인됨, 가상 발표(한국어)는 4개 모두 위 이유로 근거 부족.

## 선택 실험 (중간보고 계획 §4의 "자를 수 있는 항목")

| 실험 | 명령 | 결과 (2026-11-10) |
|---|---|---|
| Docling 추출 비교 | `uv sync --group compare` 후 `python -m conflab extract-compare --engine docling-noocr` (`--engine docling`은 OCR 포함, 매우 느림) | 488장 152초. 슬라이드당 단어 우리 55.0 / Docling 34.7. Docling 단어의 98.5%가 우리 추출에 있고, 우리 단어의 37%는 Docling이 놓침(그림 영역 글자). 빈 슬라이드 우리 0 / Docling 9. OCR 포함 Docling은 27장에 약 86분 → 기본 파이프라인에 쓰지 않음. `../eval/runs/extract_compare_docling-noocr.tsv` |
| 이미지 기반 검색 (ColPali 계열) | `cd image_search && make setup && make run` (torch 버전이 달라 별도 환경) | colSmol-256M, 488장 788초(MPS). 결과는 `../eval/runs/retrieval_runs_image.tsv`(system `image_colsmol`)이고 `pool`·`retrieval-eval`·`show`가 기본으로 함께 읽는다. 함정 발표는 상위 50위 안에 없음. 관련도 지표는 라벨 후 |
| B2 (NotebookLM·ChatGPT Projects) | `python -m conflab b2-kit --profile p00 [--product chatgpt]` → 사람이 `protocol.md`대로 실행 → `b2-import` | 키트는 `data.nosync/b2/`. 프로필 동의 1번·5번(`consent.llm`, `consent.b2`)과 덱 `ai_processing=allowed`가 없으면 키트를 만들지 않는다. 들여온 답은 제품별 조건(`B2_notebooklm`, `B2_chatgpt`)으로 사실 근거 라벨(`fact-pool`)과 리포트에 들어간다. 이미 들여온 답은 `--force` 없이 바꾸지 않는다. 재입력 부담은 `burden` 기록 |

## 커밋하는 것 / 안 하는 것

| 커밋 | 커밋 안 함 (`*.nosync`) |
|---|---|
| `eval/decks.tsv`, `eval/manifest.jsonl` (URL·해시·날짜·상태) | 덱 PDF, 초록 본문, 슬라이드 JSONL·PNG |
| `eval/labels/*.tsv·csv` (슬라이드 ID + 라벨·수치) | 손 전사 (`data.nosync/labels/`), 라벨링 HTML |
| `eval/runs/*` (검색 결과: ID·점수만), `eval/test_profile.json` | 임베딩 캐시 (`data.nosync/index/`), 다른 사람 프로필 (`eval/profiles/`) |

## 슬라이드 JSONL 한 줄

```json
{"slide_id": "cacheslide-fast26/s003", "deck_id": "cacheslide-fast26", "index": 3,
 "status": "ok", "title": {"text": "...", "source": "text_layer"},
 "fields": {"text_layer": {"text": "...", "words": 42, "tier": "T1"},
            "ocr": {"text": "...", "words": 30, "tier": "T2", "mean_conf": 87.2, "low_conf_words": 3, "lang": "eng", "psm": 3, "dpi": 300}},
 "image": "pages/s003.png", "stats": {"image_count": 2, "image_area_ratio": 0.41, "drawing_count": 12},
 "flags": ["sparse_text", "ocr_used"], "near_dup_prev": null, "error": null}
```

- `status`: `ok`(15단어 이상, `--ocr-threshold`와 무관하게 고정) / `low_text` / `extraction_failed`(오류, 텍스트 없음, 숨긴 PPTX 슬라이드 → 근거 금지)
- `flags`: `no_text_layer`, `sparse_text`(텍스트 레이어·PPTX가 OCR 임계값 미만), `ocr_used`, `ocr_error`, `image_heavy`(이미지가 페이지 50% 이상, 겹침 미보정 근사치), `near_dup_prev`(앞 페이지와 단어 자카드 0.9 이상이고 둘 다 5단어 이상, 애니메이션 단계), `hidden`(숨긴 PPTX 슬라이드), `not_rendered`(PPTX만 있어 PNG 없음)
- `deck.json`의 `sources`는 실제 읽은 파일의 sha256이다. 매니페스트 해시와 다르면 `warnings`에 남는다.
- 추출은 임시 폴더에 만든 뒤 바꿔 넣는다. 덱 하나가 실패해도 이전 결과가 남고, 나머지 덱은 계속 처리한다 (종료 코드 1).
- 텍스트는 공백만 정리한다 (레이아웃용 연속 공백 → 하나). 글자 단위로 띄어 쓴 PDF 폰트(예: "T h a n k y o u")는 그대로 남는다. 현재 488장 중 1장.
- 근거 등급: `text_layer`·`pptx`·`notes` = T1, `ocr` = T2. VLM 설명(T3)은 아직 없다.

## 의존성

- PyMuPDF는 1.x로 고정했다 (`<2`). 2.x는 onnxruntime 레이아웃 모델을 함께 설치한다(환경 263MB → 101MB). 레이아웃 모델은 필요하면 Docling처럼 비교 변형으로 따로 시험한다.
- PyMuPDF는 AGPL이다. 졸업 프로젝트 안에서는 문제없지만, 서비스로 배포할 때는 다시 검토한다.
- 검색: torch, transformers, bm25s, PyStemmer, numpy (2026-11-10 추가, 환경 약 840MB). FlagEmbedding은 datasets·peft·ir-datasets 등을 함께 끌어와서 쓰지 않고 같은 계산을 직접 구현했다.
- 검증: MiniCheck-Flan-T5-Large(MIT, 약 3GB, 원본 구현과 같은 계산)를 transformers로 돌린다. 판정용 `anthropic` SDK는 선택 그룹 `judge`.
- 실시간 작업자는 백엔드 DB 계층을 그대로 쓴다: `conflab-db`를 `../backend` 경로 의존성으로 둔다 (그래서 Python 3.12 이상, 2026-11-17).
- `uv sync`는 기본 그룹만 남기고 선택 그룹(`compare`, `judge`) 패키지를 지운다. 둘 다 쓰려면 `uv sync --all-groups`.
