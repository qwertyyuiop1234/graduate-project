#!/usr/bin/env bash
# prototype/data.nosync ↔ 공유 Google Drive 폴더 동기화 (덮어쓰기 없음, 팀원 누구나 같은 명령)
#
#   scripts/sync_data.sh doctor                 설정 확인: 쓰는 폴더 두 곳, 도구, 파일 수
#   scripts/sync_data.sh check                  양쪽 차이만 보여 줌 (아무것도 바꾸지 않음)
#   scripts/sync_data.sh pull                   드라이브 → 내 PC: 내게 없는 파일만 받음
#   scripts/sync_data.sh pull --take-drive      충돌 파일은 드라이브 것으로 바꿈 (내 것은 .sync-backup/에 보관)
#   scripts/sync_data.sh push                   내 PC → 드라이브: 드라이브에 없는 파일만 올림
#
# - 같은 경로에 내용이 다른 파일이 있으면 멈추고 목록을 보여 준다. 드라이브를 덮어쓰는 옵션은 없다.
# - 로그(LOG_FILES)는 줄 단위 합집합으로 양쪽을 맞춘다.
# - 올리지 않는 것: conflab.db(각자 real_demo로 만듦), index/(기기마다 다시 만듦), .env, 백업, 임시 파일.
# - 폴더 위치 (먼저 찾은 것):
#     1) 환경 변수 CONFLAB_DRIVE / CONFLAB_DATA
#     2) 저장소 루트 .env 의 CONFLAB_DRIVE= / CONFLAB_DATA= 줄 (git 제외 파일, 이 두 줄만 읽음)
#     3) Google Drive 앱의 모든 계정에서 "conflab-data" 폴더 자동 검색
#        (내 드라이브 · My Drive · 공유 드라이브 · Shared drives 아래, 바로가기 포함)
#   팀원: 공유받은 conflab-data를 Drive 웹에서 "내 드라이브에 바로가기 추가" → 자동으로 찾는다.
# - 필요한 것: macOS 또는 Linux, bash, rsync, python3 (추가 설치 없음).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"          # conference-lab/
REPO="$(cd "$ROOT/.." && pwd)"                     # 저장소 루트 (.env 위치)
NAME="conflab-data"
LOG_FILES=(live/llm_log.jsonl llm_log.jsonl)
BACKUP_DIR=".sync-backup"

die() { echo "오류: $*" >&2; exit 2; }
for t in rsync python3; do command -v "$t" >/dev/null 2>&1 || die "$t 이 없음 (macOS: xcode-select --install)"; done

env_value() {  # .env에서 KEY= 한 줄만 읽는다 (다른 값은 읽지도 출력하지도 않음)
  [[ -f "$REPO/.env" ]] || return 0
  sed -n "s/^[[:space:]]*\(export[[:space:]]\{1,\}\)\{0,1\}$1=//p" "$REPO/.env" | tail -1 | sed -e 's/^["'\'']//' -e 's/["'\'']$//'
}

LOCAL="${CONFLAB_DATA:-$(env_value CONFLAB_DATA)}"; LOCAL="${LOCAL:-$ROOT/prototype/data.nosync}"
LOCAL="${LOCAL/#\~/$HOME}"
DRIVE="${CONFLAB_DRIVE:-$(env_value CONFLAB_DRIVE)}"; DRIVE="${DRIVE/#\~/$HOME}"

if [[ -z "$DRIVE" ]]; then
  found=()
  shopt -s nullglob
  for acct in "$HOME"/Library/CloudStorage/GoogleDrive-* "$HOME"/Google\ Drive* "$HOME"/GoogleDrive*; do
    for d in "$acct"/{"My Drive","내 드라이브"}/"$NAME" "$acct"/{"Shared drives","공유 드라이브"}/*/"$NAME" "$acct/$NAME"; do
      [[ -d "$d" ]] && found+=("$d")
    done
  done
  shopt -u nullglob
  if (( ${#found[@]} == 0 )); then
    die "Google Drive에서 '$NAME' 폴더를 찾지 못함.
  - Google Drive 데스크톱 앱이 켜져 있는지 확인
  - 공유받은 폴더는 Drive 웹에서 '내 드라이브에 바로가기 추가'
  - 또는 CONFLAB_DRIVE=<폴더 경로> 를 환경 변수나 저장소 루트 .env 에 적기"
  elif (( ${#found[@]} > 1 )); then
    printf '  %s\n' "${found[@]}" >&2
    die "'$NAME' 폴더가 여러 개라 고를 수 없음. 위 중 하나를 CONFLAB_DRIVE 로 지정"
  fi
  DRIVE="${found[0]}"
fi
[[ -d "$DRIVE" ]] || die "드라이브 폴더 없음: $DRIVE"
DRIVE="$(cd "$DRIVE" && pwd -P)"                   # 바로가기·심볼릭 링크를 실제 경로로
mkdir -p "$LOCAL"; LOCAL="$(cd "$LOCAL" && pwd -P)"
[[ "$LOCAL" != "$DRIVE" ]] || die "로컬과 드라이브가 같은 폴더임"

EXCLUDES=(--exclude '.DS_Store' --exclude '*.db' --exclude '*.db-*' --exclude '.env*' --exclude 'index/'
          --exclude '.omc/' --exclude '*.tmp' --exclude '.*.npy' --exclude 'runs/' --exclude "/$BACKUP_DIR/"
          --exclude '/.sync.lock' --exclude '.tmp.drive*' --exclude '~$*' --exclude $'Icon\r')
for f in "${LOG_FILES[@]}"; do EXCLUDES+=(--exclude "/$f"); done

list_new()   { rsync -rn --ignore-existing --out-format='%n' "${EXCLUDES[@]}" "$1/" "$2/" | grep -v '/$' || true; }
conflicts()  { rsync -rcn --existing --out-format='%n' "${EXCLUDES[@]}" "$LOCAL/" "$DRIVE/" | grep -v '/$' || true; }

LOCK="$DRIVE/.sync.lock"
lock() {  # 두 사람이 동시에 올리면 Drive가 '충돌 사본'을 만든다 → 짧은 잠금
  if [[ -f "$LOCK" ]]; then
    local age; age=$(python3 -I -c 'import os,sys,time;print(int(time.time()-os.path.getmtime(sys.argv[1])))' "$LOCK")
    if (( age < 900 )); then die "다른 사람이 동기화 중 ($(cat "$LOCK" 2>/dev/null), ${age}초 전). 잠시 뒤 다시 실행"; fi
  fi
  echo "$(whoami)@$(hostname -s) $(date '+%F %T')" > "$LOCK"
  trap 'rm -f "$LOCK"' EXIT
}

merge_logs() {  # 줄 단위 합집합, 시간순. 같은 줄이 한 파일 안에 여러 번 있으면 많은 쪽 개수만큼 남긴다
  for f in "${LOG_FILES[@]}"; do
    [[ -f "$LOCAL/$f" || -f "$DRIVE/$f" ]] || continue
    python3 -I - "$LOCAL/$f" "$DRIVE/$f" "$f" <<'EOF'
import json, os, sys
from collections import Counter
a, b, name = sys.argv[1:]
counts, order = Counter(), []
for p in (a, b):
    if os.path.exists(p):
        with open(p, encoding="utf-8") as fh:
            c = Counter(l.rstrip("\n") for l in fh if l.strip())
        for line, n in c.items():
            if line not in counts:
                order.append(line)
            counts[line] = max(counts[line], n)
rows = [line for line in order for _ in range(counts[line])]
def key(line):
    try:
        d = json.loads(line)
        return str(d.get("ts") or d.get("created_at") or d.get("time") or "")
    except (ValueError, AttributeError):
        return ""
rows.sort(key=key)
text = "\n".join(rows) + "\n"
for p in (a, b):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    cur = open(p, encoding="utf-8").read() if os.path.exists(p) else None
    if cur != text:
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, p)
print(f"로그 {name}: {len(rows)}줄")
EOF
  done
}

stop_on_conflicts() {
  local c; c="$(conflicts)"
  [[ -z "$c" ]] && return 0
  echo "내용이 다른 같은 경로 파일 $(echo "$c" | wc -l | tr -d ' ')개가 있어 멈춤 (아무것도 바꾸지 않음):" >&2
  echo "$c" | head -30 | sed 's/^/  /' >&2
  echo "드라이브 것이 맞으면: scripts/sync_data.sh pull --take-drive  (내 것은 $BACKUP_DIR/ 에 보관)" >&2
  echo "내 것이 맞으면: 드라이브 쪽 파일을 직접 지우거나 이름을 바꾼 뒤 push" >&2
  exit 3
}

take_drive() {  # 충돌 파일만: 내 것을 백업하고 드라이브 것으로 바꿈
  local c; c="$(conflicts)"; [[ -z "$c" ]] && return 0
  local dest="$LOCAL/$BACKUP_DIR/$(date +%Y%m%d-%H%M%S)"
  while IFS= read -r rel; do
    mkdir -p "$dest/$(dirname "$rel")"
    cp -p "$LOCAL/$rel" "$dest/$rel"
    cp -p "$DRIVE/$rel" "$LOCAL/$rel"
  done <<< "$c"
  echo "충돌 $(echo "$c" | wc -l | tr -d ' ')개를 드라이브 것으로 바꿈. 내 것: $dest"
}

copy_new() {  # $1 → $2, 없는 파일만
  local n; n="$(list_new "$1" "$2" | wc -l | tr -d ' ')"
  rsync -a --ignore-existing "${EXCLUDES[@]}" "$1/" "$2/"
  echo "새 파일 ${n}개 복사"
}

case "${1:-}" in
  doctor)
    echo "로컬:     $LOCAL ($(find "$LOCAL" -type f | wc -l | tr -d ' ')개 파일)"
    echo "드라이브: $DRIVE ($(find "$DRIVE" -type f | wc -l | tr -d ' ')개 파일)"
    echo "rsync:    $(rsync --version 2>&1 | head -1)"
    echo "python3:  $(python3 --version 2>&1)"
    [[ -f "$LOCK" ]] && echo "잠금:     $(cat "$LOCK")"
    echo "다음: scripts/sync_data.sh check"
    ;;
  check)
    echo "로컬:     $LOCAL"; echo "드라이브: $DRIVE"
    echo "== 드라이브에 없는 파일 (push 대상)"; list_new "$LOCAL" "$DRIVE" | sed 's/^/  /'
    echo "== 로컬에 없는 파일 (pull 대상)";     list_new "$DRIVE" "$LOCAL" | sed 's/^/  /'
    echo "== 내용이 다른 파일 (충돌)";          conflicts | sed 's/^/  /'
    ;;
  pull)
    lock
    if [[ "${2:-}" == "--take-drive" ]]; then take_drive; elif [[ -n "${2:-}" ]]; then die "알 수 없는 옵션: $2"; fi
    stop_on_conflicts
    copy_new "$DRIVE" "$LOCAL"
    merge_logs
    ;;
  push)
    [[ -z "${2:-}" ]] || die "push에는 옵션이 없음 (드라이브는 덮어쓰지 않음)"
    lock
    stop_on_conflicts
    copy_new "$LOCAL" "$DRIVE"
    merge_logs
    ;;
  *)
    sed -n '2,20p' "$0"; exit 1 ;;
esac
