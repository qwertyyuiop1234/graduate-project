# frontend — 참가자 화면 + 주최자 관리 화면 (React 19 + Astryx, v4)

`backend/conflab_api`(FastAPI)의 API를 쓰는 React 화면. v4 설계(목업 `../mockups/index-v4.html`)를 Astryx 컴포넌트로 다시 그렸다.
예전 화면(목업 v3 기준)은 원래 폴더(`feature/extraction-pipeline` 쪽)에 그대로 있다. 아래 "예전 화면과 나란히 보기" 참고.

## 쓰는 것

- React 19.3.1 · Vite 5 · `@astryxdesign/core` 0.7.16 + `@astryxdesign/theme-neutral` 0.7.16 (컴포넌트 API: `npx @astryxdesign/cli component <이름>`)
- 테마: `src/theme/conflabTheme.mjs` 한 곳에서 v4 토큰(`--v4-*`)과 Astryx 토큰을 정한다.
  화면은 **밝은 테마로 고정**한다 (2026-11-19 사용자 결정).
  고친 뒤 다시 빌드: `npx astryx theme build src/theme/conflabTheme.mjs --out src/theme/conflab.css`
- CSS 층: reset → astryx-base → astryx-theme → 화면 CSS(`index.css` 공용 `v4-` · 화면마다 `home-` `tt-` `talk-` `sch-` `res-` · 관리 화면 `adm-`)
- 공용 조각은 `src/ui/` (표시 줄 TalkMarks · 실제 공개 배지 · SendLine · ☆ 상태 메뉴 · 위치 시트 · Sheet · 주소 도우미 · 추천 '관심 없음' 대기), 시각은 `src/now.js`

## 화면과 주소 (해시)

발표자에게는 내 연구 옆에 **내 발표** 탭(`#/c/<slug>/my-talks`)이 보인다.
주최자가 일정에서 발표자 계정을 연결하면 해당 발표에 PDF를 올릴 수 있다. PDF만 50MB까지 받으며,
기본 설정은 **참가자만 + AI 처리 허용**이다. 공개 범위와 AI 허용 여부는 업로드 전후 각각 변경할 수 있다.
서버가 PDF 텍스트·쪽 이미지를 추출하고, 화면은 처리 완료까지 상태를 갱신한다. 텍스트가 없는 쪽은 근거로 쓰지 않는다.
자료를 추가로 올려도 기존 슬라이드와 노트는 보존하며, 뷰어와 AI는 공개 범위·AI 허용 조건에 맞는 최신 완료 자료를 우선한다.
발표가 없는 세션도 시간표의 격자·목록에 세션 이름과 시간으로 표시한다. 날짜별 조회는 여전히 첫날만 지원한다.

| 주소 | 화면 |
|---|---|
| `#/` | 로그인(로그아웃 상태) · 내 학회 목록. 학회가 1개면 처음 들어올 때 그 학회 홈으로 건너뜀. `?join=1` 참가 코드 칸, `?code=XXXX` 코드 채움, `?create=1` 새 학회 |
| `#/c/<slug>/` | 홈: 다음 내 발표(겹침이면 [이것만 참석] + 되돌리기) · 끝난 내 발표와 연결 상태 · 호실 현황 · 추천 · 공통 일정 |
| `#/c/<slug>/profile-setup` | 연구 프로필 입력 (프로필이 없으면 홈 전에 한 번, '나중에 입력' 가능) |
| `#/c/<slug>/timetable?day=&filter=mine\|rec&room=&past=open&view=list\|grid` | 시간표 (휴대폰 목록 · 데스크톱 격자/목록, 지난 시간 접기, 추천 거르기) |
| `#/c/<slug>/mine` (`/schedule`) | 내 일정 (겹침 묶음 · 이동 안내 · 끝난 발표 연결 상태 · 데스크톱 이동 순서 평면도) |
| `#/c/<slug>/research` | 내 연구 (프로필 · 저장한 항목 · 노트가 있는 발표 · 계정) |
| `#/c/<slug>/talk/<id>[/link\|slides\|summary\|saved]` | 발표 상세. `?ev=<항목>.<인용>` 근거 시트, `?ref=&rs=` AI 제안 참고 슬라이드, `?slide=n` 그 쪽 열기 |
| `#/c/<slug>/admin/members\|schedule\|info` | 관리 (주최자만, 계정 ▾ 메뉴 · 휴대폰은 내 연구의 계정 카드에 '관리') |

예전 주소 `#/mine`, `#/talk/<id>`는 `VITE_CONF_SLUG`(기본 `224479240295`) 학회로 옮긴다. 권한 검사는 서버가 한다 (AGENTS.md §3).

### 시연 시계 `?now=`

학회 날짜가 지나도 학회 중 화면을 볼 수 있게, 아무 주소 뒤에나 `?now=2026-10-15T10:52`를 붙이면 그 학회 현지 시각으로 고정한다
(이 탭의 sessionStorage에 남음, `?now=off`로 끔). 켜져 있으면 머리줄에 '시연 시각 10:52' 표시가 늘 보인다 (실제 시각이 아님).
예: `http://localhost:5174/app/#/c/224479240295/?now=2026-10-15T10:52`

## 실행

```bash
npm install
npm run dev      # http://localhost:5173/app/ — /api는 CONFLAB_API(기본 http://127.0.0.1:8000)로 프록시
npm run build    # dist/ → FastAPI가 http://localhost:8000/app/ 에서 내보냄
```

실시간 AI(분석·요약·추천)는 작업자(`python -m conflab worker`, `../prototype/README.md`)가 켜져 있을 때만 쓴다. 꺼져 있으면 분석은 미리 만든 결과·예시를,
요약·추천은 '실시간 … 꺼짐 · 외부로 보내지 않음'을 보여 준다. 작업 중 새로고침하거나 다른 화면으로 가도 서버에서 계속 처리되고, 돌아오면 진행 상황을 이어서 보여 준다.

## 한 번에 켜기

```bash
~/dev/conflab-ui-v4/conference-lab/scripts/run-all.sh          # API :8000 + 새 화면 :5174 + 예전 화면 :5173 + 실시간 AI 작업자
~/dev/conflab-ui-v4/conference-lab/scripts/run-all.sh --reset  # DB를 새로 만든 뒤 켜기 (있던 DB는 지움)
```

- 아래 '예전 화면과 나란히 보기'의 1)–4)를 한 터미널에서 한다. DB가 없으면 만들고(가상 학회 + 101~105호 실제 발표 40개. 103~105호 묶음이 없으면 101·102호 20개만, 그것도 없으면 105호에 1건만), 다 켜지면 주소와 계정을 보여 준다.
- 키·경로는 저장소 루트 `.env`에서 읽는다 (`run.py`와 같은 파일, `../docs/environment-setup.md`). 셸에서 export한 값이 우선한다.
- 작업자는 `GEMINI_API_KEY`가 있을 때만 켠다. 모델을 올리는 1분쯤 뒤 '실시간 AI 작업자 준비됨'이 뜬다.
- Ctrl+C 하나로 모두 끈다. 로그는 `backend/data.nosync/logs/{api,v4,old,worker}.log`.
- 옵션: `--no-worker`(Gemini 호출 없음) · `--no-old`(예전 화면 빼기) · `--open`(브라우저 열기). 포트가 이미 쓰이고 있으면 켜지 않고 알려 준다.

## 예전 화면과 나란히 보기

같은 API·같은 DB에 예전 화면(:5173)과 새 화면(:5174)을 함께 붙인다. API는 이 worktree의 backend로 띄운다
(새 화면이 쓰는 `GET /api/conferences/<slug>/research`가 여기에만 있고, 예전 화면이 쓰는 API는 그대로임).

```bash
# 1) API :8000 (이 worktree). 처음이거나 다시 만들 때만 앞 두 줄 (--force는 있던 DB를 지움):
#    가상 학회(seed) → 101~105호를 실제 공개 발표 40개로 (아래 '실제 프로그램')
cd ~/dev/conflab-ui-v4/conference-lab/backend
.venv.nosync/bin/python -m conflab_db.seed data.nosync/conflab.db --force
.venv.nosync/bin/python -m conflab_api.real_demo data.nosync/conflab.db --program data.nosync/real_packs
CONFLAB_IMAGE_ROOT="$HOME/Library/Mobile Documents/com~apple~CloudDocs/computer_science/3/2/졸프/conference-lab/prototype/data.nosync/extracted" \
  .venv.nosync/bin/uvicorn conflab_api.app:app --port 8000

# 2) 예전 화면 :5173 (원래 폴더, 새 터미널)
cd "$HOME/Library/Mobile Documents/com~apple~CloudDocs/computer_science/3/2/졸프/conference-lab/frontend" && npm run dev

# 3) 새 화면 :5174 (이 worktree, 새 터미널)
cd ~/dev/conflab-ui-v4/conference-lab/frontend && CONFLAB_API=http://127.0.0.1:8000 npm run dev -- --port 5174

# 4) 실시간 AI 작업자 (Gemini, 새 터미널, GEMINI_API_KEY 필요). 이 worktree에는 prototype 가상환경이 없어서 원래 폴더의 것을 쓰고,
#    --db로 1)의 API와 같은 DB를 가리킨다 (작업자 코드는 두 브랜치가 같음)
cd "$HOME/Library/Mobile Documents/com~apple~CloudDocs/computer_science/3/2/졸프/conference-lab/prototype" && \
  UV_PROJECT_ENVIRONMENT=.venv.nosync uv run python -m conflab worker --db ~/dev/conflab-ui-v4/conference-lab/backend/data.nosync/conflab.db
```

- 4)가 없으면 분석·요약·추천은 '실시간 … 꺼짐 · 외부로 보내지 않음'으로 미리 만든 결과·예시만 보여 준다. 작업자는 모델(bge-m3·리랭커·MiniCheck)을 올리느라 처음 1분쯤 걸린다.
- 2026-11-18 실제 Gemini(`gemini-3.8-flash`)로 확인: 분석 1–2분, 요약 약 20초, 추천 2–5분 (처음 실행은 임베딩 캐시를 만들어 더 느림).
  MiniCheck는 영어 판정기라 한국어 가상 자료의 사실은 '근거 부족 · 한국어 자료라 의미 검사 못 함'으로, 영어 실제 공개 발표(101·102호)는 '인용 확인됨'으로 나온다.

### 실제 프로그램

- `backend/conflab_api/real_demo.py`의 `PROGRAM`은 101·102호의 기존 20개와 103호 ML 7개, 104호 NLP 7개, 105호 VLM 6개를 배치한다. 학회는 가상 데모이며 실제 발표는 개별 배지로 표시한다.
- 기존 발표 ID를 다시 써서 내 일정을 유지한다. 일부 103·104호 슬롯은 105호로 이동하고, 교체되는 가상 자료의 노트·분석·요약은 정리한다.
- 기존 101·102호 묶음은 테스트 프로필 p00 기준 `ours_b` 분석 1회, MiniCheck 검증, 자료 기반 요약을 포함한다 (`gemini-3.8-flash`).
  CacheSlide·EPIC·KVLink는 중간 실험 결과, 나머지 17개는 2026-11-19에 만든 것 (`prototype/data.nosync/demo_program/`, 실험 결과와 섞이지 않게 따로 둠).
- 묶음(`backend/data.nosync/real_packs/<deck>.json`, 덱 글자가 들어 있어 커밋하지 않음)은 원래 폴더의 prototype에서 만든다 (LLM 호출 없음):

```bash
cd "$HOME/Library/Mobile Documents/com~apple~CloudDocs/computer_science/3/2/졸프/conference-lab/prototype"
OUT=~/dev/conflab-ui-v4/conference-lab/backend/data.nosync/real_packs; D=data.nosync/demo_program
for d in cacheslide-fast26 epic-icml25 kvlink-neurips25; do
  UV_PROJECT_ENVIRONMENT=.venv.nosync uv run python -m conflab export-demo --deck $d --out $OUT/$d.json; done
for d in $(awk -F '\t' 'NR > 1 && $4 != "demo" {print $1}' ../eval/decks.tsv | grep -vE '^(cacheslide-fast26|epic-icml25|kvlink-neurips25)$'); do
  UV_PROJECT_ENVIRONMENT=.venv.nosync uv run python -m conflab export-demo --deck $d --analyses $D/analyses \
    --verified $D/verified --summaries $D/summaries --out $OUT/$d.json; done
```

- 신규 덱은 원본·추출 결과를 `data.nosync` 아래에 두고 `export-demo --slides-only --manifest <수집 매니페스트> --extracted <추출 폴더> --deck <덱 ID> --out <팩 폴더>/<덱 ID>.json`으로 묶는다. 신규 덱의 AI 처리 정책은 `eval/decks.tsv`에서 가져온다.
- 기존 사전 분석 파일이 없는 환경에서는 `export-demo --without-analysis --manifest <수집 매니페스트> --abstracts <초록 폴더>`와 같은 덱·추출·출력 인자로 슬라이드와 수집한 초록을 복원한다. 실시간 AI가 꺼져 있고 사전 결과가 없는 실제 발표에는 분석 결과 없음이 표시된다.
- 새 시드에는 40개 묶음으로 `--program`을 실행한다. 101·102호가 이미 실제 프로그램인 DB에는 신규 묶음 20개와 `--program <팩 폴더> --expansion-only`를 사용한다. 필요한 팩이 누락되면 DB를 변경하지 않는다.
- 101·102호 묶음 20개만 있으면 `--program <팩 폴더> --base-only`: 101·102호만 실제 발표로 바꾸고 103·104호(화면 예시 포함)는 가상 그대로 둔다. 나중에 묶음 20개를 더 받으면 `--expansion-only`로 103~105호를 채운다.
- 단일 팩 모드는 105호가 VLM으로 배정되기 전에 쓸 수 있다. 프로그램 확장 시 단일 팩 세션을 정리한 뒤 105호를 VLM에 배정한다.

- 예전: http://localhost:5173/app/ · 새: http://localhost:5174/app/ (가상 계정 `attendee@example.com` / `seed-password`)
- 실제 공개 발표의 슬라이드 그림은 원래 폴더의 `prototype/data.nosync/extracted`에만 있어서 `CONFLAB_IMAGE_ROOT`로 가리킨다 (없으면 추출 텍스트로 대신 보임).
- 두 화면은 로그인 쿠키를 각자 가진다 (포트가 달라서). 한쪽에서 바꾼 일정·노트는 다른 쪽에서 새로고침하면 보인다.

## E2E (Playwright + 설치된 Chrome, 2026-11-18 기준 모두 통과)

- `e2e/e2e_react.py <스크린샷 폴더>` — **58개**. `npm run build` 뒤 새 DB(seed + 실제 데모 묶음)로 uvicorn을 :8765에 띄우고 실행 (작업자 없음).
  로그인 오류 · 학회 1개면 홈으로 · 실제/가상 표시 · ☆ 저장 · 일정 상태 바꾸기 · 슬라이드 그림·이동 · 미리 만든 결과(사실·AI 제안·모델) · 근거 칩 · 담아서 저장 ·
  피드백 · 노트 자동 저장(입력 중에도 글자 유지) · 세션 끊김 → 다시 로그인 후 노트 저장 · 다른 탭 계정 바뀜 → 저장 거부 · 요약 · 프로필 불일치 안내 ·
  그림 실패 시 텍스트 · 휴대폰 폭 · JS 오류 없음, 그리고 v4 흐름: 홈 다음 내 발표 겹침 → [이것만 참석] → 되돌리기(시연 시계 10:52) ·
  시간표 지난 시간 접기와 열기 · 작업자 없는 추천 거르기 · 휴대폰 담기 트레이 → 내 연구에 저장 → 내 연구에 보임 · 근거 시트 열기/Esc 닫기와 포커스 복귀 ·
  320px 거르기 막대·머리줄 겹침 없음, 화면 테마(기기가 어두운 모드여도 기본 밝게 · 계정 메뉴에서 어둡게 → 새로고침해도 유지 · 내 연구에서 기기 설정/밝게).
- `e2e/e2e_live.py <스크린샷 폴더>` — **31개**. 새 DB·API(:8766, `CONFLAB_LIVE_PORT`)·가짜 작업자(`e2e/fake_worker.py`, 외부 호출 없음)를 직접 띄운다.
  작업자 python은 `CONFLAB_PROTO_PY`(기본 `prototype/.venv.nosync/bin/python`). 보내는 내용 안내 · 진행 단계 · 추천과 '관심 없음'(되돌리기 · 9초 뒤 서버 기록) ·
  시간표 추천 거르기(데스크톱 패널 · 휴대폰 이유 줄) · 노트는 고를 때만 보내고 다음 실행에서 다시 꺼짐 · 실시간 분석 출처 · 한국어 근거의 '근거 부족' 이유 ·
  영어 실제 발표의 인용 확인 · 요약 생성 · 프로필 변경 안내(분석·추천) · 새로고침 후 진행 이어 보기 · 작업자가 꺼지면 안내 · 휴대폰 폭 · JS 오류 없음.
- `e2e/e2e_admin.py <새 시드 DB> <스크린샷 폴더>` — **18개** (CONFLAB_BASE로 주소 변경). 관리 메뉴 노출(계정 ▾) · 예전 주소 이동 · 새 학회 · 멤버 추가·임시 비밀번호 ·
  CSV 전부 취소 · 호실·세션·발표·발표자 연결 · 세션 밖 시간 오류 · 시간표 반영 · 참가 코드 입장 · 임시 비밀번호 로그인 · 삭제 미리 보기·삭제 · 마지막 주최자 보호 · 휴대폰 폭 · JS 오류 없음.

## 보내지 못한 노트

세션 끊김·연결 끊김으로 보내지 못한 노트는 이 브라우저의 `localStorage`(`conflab:pending-notes`)에 사용자 ID별로 남는다.
- 같은 사용자가 다시 로그인하거나 새로고침하면 서버로 보내고 지운다. 다른 사용자로 로그인하면 보내지 않는다.
- 다른 기기에서 그 뒤에 더 새로 쓴 노트가 있으면 덮지 않고 버린다 (서버가 `written_at`과 비교).
- 로그아웃하면 먼저 보내 보고, 남은 것은 브라우저에서 지운다.
- 다른 탭에서 계정이 바뀌면 서버가 저장을 거부한다 (`expect_user_id`). 화면은 지금 계정으로 다시 불러온다.
