# prototype — 1단계 파이프라인

명세: `../docs/prototype-spec.md`. 주차 계획: `../docs/midterm-plan.md` §4.

지금 있는 것 (1주차): 덱 수집 → 매니페스트 → 슬라이드 단위 추출(텍스트 레이어·PPTX·노트·OCR) → 추출 품질 라벨 도구.
검색·생성·검증은 2주차부터 붙인다.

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

## 커밋하는 것 / 안 하는 것

| 커밋 | 커밋 안 함 (`*.nosync`) |
|---|---|
| `eval/decks.tsv`, `eval/manifest.jsonl` (URL·해시·날짜·상태) | 덱 PDF, 초록 본문, 슬라이드 JSONL·PNG |
| `eval/labels/*.tsv·csv` (슬라이드 ID + 라벨·수치) | 손 전사 (`data.nosync/labels/`), 라벨링 HTML |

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
