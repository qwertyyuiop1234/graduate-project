#!/usr/bin/env bash
# prototype/data.nosync ↔ 공유 Google Drive 폴더 동기화 (덮어쓰기 없음)
#
#   scripts/sync_data.sh check   양쪽 차이만 보여 줌 (아무것도 바꾸지 않음)
#   scripts/sync_data.sh pull    드라이브 → 내 PC: 내게 없는 파일만 받음
#   scripts/sync_data.sh push    내 PC → 드라이브: 드라이브에 없는 파일만 올림
#
# - 같은 경로에 내용이 다른 파일이 있으면 pull·push 모두 멈추고 목록을 보여 준다 (사람이 정함).
# - 로그(*.jsonl 중 LOG_FILES)는 줄 단위 합집합으로 양쪽을 맞춘다.
# - 올리지 않는 것: conflab.db(각자 real_demo로 다시 만듦), index/(기기마다 다시 만듦), .env, 백업 폴더.
# - 드라이브 폴더: CONFLAB_DRIVE 환경 변수. 없으면 Google Drive 앱의 "내 드라이브/conflab-data"를 찾는다.
#   팀원은 공유받은 폴더를 "내 드라이브에 바로가기 추가"한 뒤 CONFLAB_DRIVE로 그 경로를 지정한다.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LOCAL="${CONFLAB_DATA:-$ROOT/prototype/data.nosync}"
if [[ -z "${CONFLAB_DRIVE:-}" ]]; then
  for d in "$HOME"/Library/CloudStorage/GoogleDrive-*/"My Drive"/conflab-data "$HOME"/Library/CloudStorage/GoogleDrive-*/"내 드라이브"/conflab-data; do
    [[ -d "$d" ]] && CONFLAB_DRIVE="$d" && break
  done
fi
DRIVE="${CONFLAB_DRIVE:-}"
[[ -n "$DRIVE" && -d "$DRIVE" ]] || { echo "드라이브 폴더를 찾지 못함. CONFLAB_DRIVE=<공유 폴더 경로> 로 지정" >&2; exit 2; }
[[ -d "$LOCAL" ]] || { echo "로컬 자료 폴더 없음: $LOCAL" >&2; exit 2; }

EXCLUDES=(--exclude '.DS_Store' --exclude '*.db' --exclude '*.db-*' --exclude '.env*' --exclude 'index/'
          --exclude '.omc/' --exclude '*.tmp' --exclude '.*.npy' --exclude 'runs/')
LOG_FILES=(live/llm_log.jsonl llm_log.jsonl)
for f in "${LOG_FILES[@]}"; do EXCLUDES+=(--exclude "/$f"); done

# 같은 경로·다른 내용 (rsync -c --existing: 양쪽에 다 있는 파일만 내용 비교)
conflicts() {
  rsync -rcn --existing --out-format='%n' "${EXCLUDES[@]}" "$LOCAL/" "$DRIVE/" | grep -v '/$' || true
}

merge_logs() {  # 줄 단위 합집합, 시간순. 양쪽에 같은 결과를 쓴다
  for f in "${LOG_FILES[@]}"; do
    [[ -f "$LOCAL/$f" || -f "$DRIVE/$f" ]] || continue
    python3 -I - "$LOCAL/$f" "$DRIVE/$f" <<'EOF'
import json, os, sys
from collections import Counter
paths = sys.argv[1:]
# 파일 안에서 같은 줄이 여러 번 나오는 건 실제 기록이라 남긴다: 줄마다 두 파일 중 많은 쪽 개수만큼
counts, order = Counter(), []
for p in paths:
    if os.path.exists(p):
        c = Counter(l.rstrip("\n") for l in open(p, encoding="utf-8") if l.strip())
        for line, n in c.items():
            if line not in counts:
                order.append(line)
            counts[line] = max(counts[line], n)
rows = [line for line in order for _ in range(counts[line])]
def key(line):
    try:
        d = json.loads(line)
        return str(d.get("ts") or d.get("created_at") or d.get("time") or "")
    except ValueError:
        return ""
rows.sort(key=key)
text = "\n".join(rows) + "\n"
for p in paths:
    os.makedirs(os.path.dirname(p), exist_ok=True)
    if not os.path.exists(p) or open(p, encoding="utf-8").read() != text:
        tmp = p + ".tmp"
        open(tmp, "w", encoding="utf-8").write(text)
        os.replace(tmp, p)
print(f"log {os.path.relpath(paths[0], os.path.dirname(os.path.dirname(paths[0])))}: {len(rows)} lines")
EOF
  done
}

stop_on_conflicts() {
  local c; c="$(conflicts)"
  if [[ -n "$c" ]]; then
    echo "내용이 다른 같은 경로 파일이 있어 멈춤 (덮어쓰지 않음):" >&2
    echo "$c" | sed 's/^/  /' >&2
    echo "어느 쪽이 맞는지 정한 뒤 한쪽 파일을 지우거나 이름을 바꾸고 다시 실행" >&2
    exit 3
  fi
}

case "${1:-}" in
  check)
    echo "로컬: $LOCAL"; echo "드라이브: $DRIVE"
    echo "== 드라이브에 없는 파일 (push 대상)"; rsync -rn --ignore-existing --out-format='  %n' "${EXCLUDES[@]}" "$LOCAL/" "$DRIVE/" | grep -v '/$' || true
    echo "== 로컬에 없는 파일 (pull 대상)"; rsync -rn --ignore-existing --out-format='  %n' "${EXCLUDES[@]}" "$DRIVE/" "$LOCAL/" | grep -v '/$' || true
    echo "== 내용이 다른 파일 (충돌)"; conflicts | sed 's/^/  /'
    ;;
  pull)
    stop_on_conflicts
    rsync -a --ignore-existing "${EXCLUDES[@]}" "$DRIVE/" "$LOCAL/" | tail -3
    merge_logs
    ;;
  push)
    stop_on_conflicts
    rsync -a --ignore-existing "${EXCLUDES[@]}" "$LOCAL/" "$DRIVE/" | tail -3
    merge_logs
    ;;
  *)
    sed -n '2,12p' "$0"; exit 1 ;;
esac
