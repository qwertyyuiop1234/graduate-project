# 자료 폴더 동기화 (prototype/data.nosync ↔ Google Drive)

`prototype/data.nosync`는 git에도 iCloud에도 올라가지 않는다. 두 사람이 같은 자료를 쓰도록 Google Drive 폴더 `conflab-data`를 기준본으로 둔다.

## 처음 한 번
1. 이승현이 공유한 `conflab-data` 폴더를 Google Drive 웹에서 **내 드라이브에 바로가기 추가**.
2. Google Drive 데스크톱 앱에서 그 폴더를 **오프라인 사용 가능**으로 둔다 (스트리밍 모드면 읽을 때마다 받는다).
3. 경로를 알려 준다 (예: `export CONFLAB_DRIVE="$HOME/Library/CloudStorage/GoogleDrive-<계정>/My Drive/conflab-data"`).
   본인 드라이브의 `내 드라이브/conflab-data`는 자동으로 찾는다.

## 평소
```bash
scripts/sync_data.sh check   # 차이만 보기 (아무것도 안 바꿈)
scripts/sync_data.sh pull    # 작업 시작 전: 내게 없는 파일만 받음
scripts/sync_data.sh push    # 새 발표·실험을 만든 뒤: 드라이브에 없는 파일만 올림
```

- **덮어쓰지 않는다.** 같은 경로에 내용이 다른 파일이 있으면 멈추고 목록을 보여 준다. 어느 쪽이 맞는지 정해 한쪽을 지우거나 이름을 바꾼 뒤 다시 실행.
- 로그(`live/llm_log.jsonl`, `llm_log.jsonl`)는 줄 단위로 합친다.
- **올리지 않는 것**: `conflab.db`(각자 만듦), `index/`(검색 캐시, 기기마다 다시 만듦), `.env`, 백업 폴더.
- 지우기는 동기화하지 않는다. 파일을 지워야 하면 양쪽에서 직접 지운다.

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
- 기준: 이승현 사본. 김수형 사본에서 신규 공개 발표 20개(`program-expansion`, `extracted/program-expansion`, 1,159쪽), `program-restore/manifest.jsonl`, LLM 캐시 6개, 로그 7줄을 더함. 겹치는 발표 20개는 PDF·슬라이드·이미지가 같아 그대로 둠.
- 이전 사본 백업: `prototype/data-bak-20261124.nosync`, `backend/data.nosync/conflab.db.bak-20261124`.
- 새 DB: 발표 40개, 슬라이드 1,647장, 미리 만든 결과 20건.
