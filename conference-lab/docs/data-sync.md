# 자료 폴더 동기화 (prototype/data.nosync ↔ Google Drive)

`prototype/data.nosync`는 git에도 iCloud에도 올라가지 않는다. 두 사람이 같은 자료를 쓰도록 Google Drive 폴더 `conflab-data`를 기준본으로 두고, 누구나 같은 명령 `scripts/sync_data.sh`로 맞춘다.

필요한 것: macOS(또는 Linux), Google Drive 데스크톱 앱, `rsync`, `python3`. 추가 설치는 없다.

## 처음 한 번 (팀원)
1. Google Drive 웹에서 공유받은 `conflab-data` 폴더 → 오른쪽 클릭 → **바로가기 추가 → 내 드라이브**.
2. Google Drive 데스크톱 앱에서 그 폴더를 **오프라인 사용 가능**으로 둔다. 스트리밍 모드면 비교할 때마다 파일을 내려받아 느리다.
3. 저장소 루트(`졸프/`)에서 확인:
   ```bash
   conference-lab/scripts/sync_data.sh doctor   # 로컬·드라이브 폴더 경로와 파일 수
   conference-lab/scripts/sync_data.sh check    # 차이만 보기
   ```
   폴더는 Drive 앱의 모든 계정에서 `내 드라이브`·`My Drive`·`공유 드라이브`·`Shared drives` 아래 `conflab-data`를 찾는다. 바로가기도 찾는다.
4. 못 찾거나 여러 개가 보이면 경로를 직접 적는다. 둘 중 하나:
   - 환경 변수: `export CONFLAB_DRIVE="$HOME/Library/CloudStorage/GoogleDrive-<계정>/내 드라이브/conflab-data"`
   - 저장소 루트 `.env`(git 제외)에 한 줄: `CONFLAB_DRIVE=...` (스크립트는 이 줄과 `CONFLAB_DATA=` 줄만 읽는다)
   - 자료 폴더가 기본 위치(`conference-lab/prototype/data.nosync`)가 아니면 `CONFLAB_DATA`도 같은 방법으로 적는다.
5. 처음 받기:
   ```bash
   conference-lab/scripts/sync_data.sh pull
   ```
   예전에 받아 둔 자료가 있으면 `deck.json`처럼 내용이 조금 다른 파일 때문에 멈출 수 있다 (예: 생성 시각만 다름). 드라이브 것이 맞으면:
   ```bash
   conference-lab/scripts/sync_data.sh pull --take-drive
   ```
   충돌 파일만 드라이브 것으로 바꾸고, 내 것은 `data.nosync/.sync-backup/<시각>/`에 남긴다.

## 평소
```bash
conference-lab/scripts/sync_data.sh check   # 차이만 보기 (아무것도 안 바꿈)
conference-lab/scripts/sync_data.sh pull    # 작업 시작 전: 내게 없는 파일만 받음
conference-lab/scripts/sync_data.sh push    # 새 발표·실험을 만든 뒤: 드라이브에 없는 파일만 올림
```

- **드라이브는 덮어쓰지 않는다.** 같은 경로에 내용이 다른 파일이 있으면 멈추고 목록을 보여 준다. 내 것이 맞으면 드라이브 쪽 파일을 직접 지우거나 이름을 바꾼 뒤 `push`.
- 로그(`live/llm_log.jsonl`, `llm_log.jsonl`)는 줄 단위로 합친다.
- **올리지 않는 것**: `conflab.db`(각자 만듦), `index/`(검색 캐시, 기기마다 다시 만듦), `.env`, `.sync-backup/`, 임시 파일.
- **지우기는 동기화하지 않는다.** 파일을 지워야 하면 양쪽에서 직접 지운다.
- **동시에 돌리면**: 한 사람이 `pull`·`push` 중이면 드라이브에 `.sync.lock`이 생기고 다른 사람은 멈춘다. 15분이 지난 잠금은 무시한다.

## 자료가 바뀐 뒤 DB 다시 만들기
DB의 슬라이드 ID는 적재할 때 매기는 정수라 DB 파일끼리 합칠 수 없다. pull 뒤에 각자 만든다.

```bash
# 1) 묶음 40개 (LLM 호출 없음) — frontend/README.md "실제 프로그램" 절의 명령
#    신규 20개: --slides-only --manifest data.nosync/program-expansion/manifest.jsonl --extracted data.nosync/extracted/program-expansion
# 2) DB
cd backend
.venv.nosync/bin/python -m conflab_db.seed data.nosync/conflab.db --force
.venv.nosync/bin/python -m conflab_api.real_demo data.nosync/conflab.db --program data.nosync/real_packs
```

`seed --force`는 DB를 새로 만든다. 그 DB의 노트·분석·일정은 사라지므로 필요하면 먼저 파일을 복사해 둔다.

## 2026-11-24 통합 기록
- 기준: 이승현 사본. 김수형 사본에서 신규 공개 발표 20개(`program-expansion`, `extracted/program-expansion`, 1,159쪽), `program-restore/manifest.jsonl`, LLM 캐시 6개, 로그 7줄을 더함. 겹치는 발표 20개는 PDF·슬라이드·이미지가 같아 그대로 둠 (`deck.json`은 생성 시각만 다름 → 김수형 PC에서 첫 `pull` 때 `--take-drive`로 정리).
- 이전 사본 백업: `prototype/data-bak-20261124.nosync`, `backend/data.nosync/conflab.db.bak-20261124`.
- 새 DB: 발표 40개, 슬라이드 1,647장, 미리 만든 결과 20건.
