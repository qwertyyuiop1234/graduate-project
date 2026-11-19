# frontend — 참가자 화면 + 주최자 관리 화면 (React 19 + Astryx, v4)

`backend/conflab_api`(FastAPI)의 API를 쓰는 React 화면. v4 설계(목업 `../mockups/index-v4.html`)를 Astryx 컴포넌트로 다시 그렸다.
예전 화면(목업 v3 기준)은 원래 폴더(`feature/extraction-pipeline` 쪽)에 그대로 있다. 아래 "예전 화면과 나란히 보기" 참고.

## 쓰는 것

- React 19.3.1 · Vite 5 · `@astryxdesign/core` 0.7.16 + `@astryxdesign/theme-neutral` 0.7.16 (컴포넌트 API: `npx @astryxdesign/cli component <이름>`)
- 테마: `src/theme/conflabTheme.mjs` 한 곳에서 v4 토큰(`--v4-*`)과 Astryx 토큰을 정한다.
  화면은 기본 **밝게**. 계정 ▾ 메뉴의 '화면'(휴대폰은 내 연구의 계정 카드)에서 밝게 · 어둡게 · 기기 설정을 고른다.
  고른 값은 이 브라우저의 `localStorage`(`conflab:theme`)에만 남는다 (`src/ui/themeMode.js`, 첫 화면 깜빡임은 `index.html` 첫 스크립트가 막음).
  고친 뒤 다시 빌드: `npx astryx theme build src/theme/conflabTheme.mjs --out src/theme/conflab.css`
- CSS 층: reset → legacy(관리 화면만, `.legacy` 안) → astryx-base → astryx-theme → 화면 CSS(`index.css` 공용 `v4-` · 화면마다 `home-` `tt-` `talk-` `sch-` `res-`)
- 공용 조각은 `src/ui/` (표시 줄 TalkMarks · 실제 공개 배지 · SendLine · ☆ 상태 메뉴 · 위치 시트 · Sheet · 주소 도우미 · 추천 '관심 없음' 대기), 시각은 `src/now.js`

## 화면과 주소 (해시)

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

예전 주소 `#/mine`, `#/talk/<id>`는 `VITE_CONF_SLUG`(기본 `acl2026-fictional`) 학회로 옮긴다. 권한 검사는 서버가 한다 (AGENTS.md §3).

### 시연 시계 `?now=`

학회 날짜가 지나도 학회 중 화면을 볼 수 있게, 아무 주소 뒤에나 `?now=2026-10-15T10:52`를 붙이면 그 학회 현지 시각으로 고정한다
(이 탭의 sessionStorage에 남음, `?now=off`로 끔). 켜져 있으면 머리줄에 '시연 시각 10:52' 표시가 늘 보인다 (실제 시각이 아님).
예: `http://localhost:5174/app/#/c/acl2026-fictional/?now=2026-10-15T10:52`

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

- 아래 '예전 화면과 나란히 보기'의 1)–4)를 한 터미널에서 한다. DB가 없으면 만들고(가상 학회 + 101·102호 실제 발표 20개), 다 켜지면 주소와 계정을 보여 준다.
- 작업자는 `GEMINI_API_KEY`(환경 변수 또는 `~/.zshrc`)가 있을 때만 켠다. 모델을 올리는 1분쯤 뒤 '실시간 AI 작업자 준비됨'이 뜬다.
- Ctrl+C 하나로 모두 끈다. 로그는 `backend/data.nosync/logs/{api,v4,old,worker}.log`.
- 옵션: `--no-worker`(Gemini 호출 없음) · `--no-old`(예전 화면 빼기) · `--open`(브라우저 열기). 포트가 이미 쓰이고 있으면 켜지 않고 알려 준다.

## 예전 화면과 나란히 보기

같은 API·같은 DB에 예전 화면(:5173)과 새 화면(:5174)을 함께 붙인다. API는 이 worktree의 backend로 띄운다
(새 화면이 쓰는 `GET /api/conferences/<slug>/research`가 여기에만 있고, 예전 화면이 쓰는 API는 그대로임).

```bash
# 1) API :8000 (이 worktree). 처음이거나 다시 만들 때만 앞 두 줄 (--force는 있던 DB를 지움):
#    가상 학회(seed) → 101·102호 20칸을 실제 공개 발표 20개로 (아래 '실제 프로그램')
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

### 실제 프로그램 (101·102호 = 실제 공개 발표 20개)

- 수집한 공개 덱 20개(`eval/decks.tsv`, 모두 AI 처리 허용)가 모두 KV cache·LLM 서빙 주제라, 주제가 맞는 101·102호 세션 4개(20칸)만 바꾼다.
  103호(다국어)·104호(대화·음성)는 가상 그대로이고, 화면 예시(AI 처리 비허용 104-a2 · 추출 실패 104-a1 5쪽 · 자료 없음 104-p3)도 104호에 있다.
  어느 덱이 어느 칸에 가는지는 `backend/conflab_api/real_demo.py`의 `PROGRAM`.
- 바뀐 발표는 같은 칸·같은 ID를 쓰므로 내 일정은 남고, 가상 슬라이드에 달린 노트·분석·요약은 지운다. 제목·초록·슬라이드는 실제 것, 발표자는 'FAST '26 발표'처럼 학회 이름만.
- 발표마다 미리 만든 결과가 있다: 테스트 프로필 p00 기준 `ours_b` 분석 1회 + MiniCheck 검증 + 자료 기반 요약 (`gemini-3.8-flash`).
  CacheSlide·EPIC·KVLink는 중간 실험 결과, 나머지 17개는 2026-11-19에 만든 것 (`prototype/data.nosync/demo_program/`, 실험 결과와 섞이지 않게 따로 둠).
- 묶음(`backend/data.nosync/real_packs/<deck>.json`, 덱 글자가 들어 있어 커밋하지 않음)은 원래 폴더의 prototype에서 만든다 (LLM 호출 없음):

```bash
cd "$HOME/Library/Mobile Documents/com~apple~CloudDocs/computer_science/3/2/졸프/conference-lab/prototype"
OUT=~/dev/conflab-ui-v4/conference-lab/backend/data.nosync/real_packs; D=data.nosync/demo_program
for d in cacheslide-fast26 epic-icml25 kvlink-neurips25; do
  UV_PROJECT_ENVIRONMENT=.venv.nosync uv run python -m conflab export-demo --deck $d --out $OUT/$d.json; done
for d in $(cut -f1 ../eval/decks.tsv | tail -n +2 | grep -vE '^(cacheslide-fast26|epic-icml25|kvlink-neurips25)$'); do
  UV_PROJECT_ENVIRONMENT=.venv.nosync uv run python -m conflab export-demo --deck $d --analyses $D/analyses \
    --verified $D/verified --summaries $D/summaries --out $OUT/$d.json; done
```

- 묶음이 하나라도 없으면 `--program`은 아무것도 바꾸지 않는다 (실제·가상이 섞인 세션을 만들지 않음). 예전 방식(105호에 CacheSlide 1건, `real_demo <db> <pack>`)도 그대로 쓸 수 있고, E2E는 그 방식으로 돈다.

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
