#!/usr/bin/env bash
# Conference Lab 한 번에 켜기: API(:8000) + 새 화면 v4(:5174) + 예전 화면(:5173) + 실시간 AI 작업자(Gemini).
# Ctrl+C 하나로 모두 끈다.
#
#   scripts/run-all.sh              그대로 켜기 (DB가 없으면 만든다)
#   scripts/run-all.sh --reset      DB를 새로 만든 뒤 켜기 (있던 DB는 지움: 가상 학회 + 101~105호 실제 공개 발표 40개)
#   옵션  --no-worker  작업자 끄기 (Gemini 호출 없음, 미리 만든 결과만)
#         --no-old     예전 화면 끄기
#         --open       새 화면을 브라우저로 열기
#
# 키와 경로는 저장소 루트 .env에서 읽는다 (팀 공통, docs/environment-setup.md · .env.example). 값은 화면에 찍지 않는다.
#   셸에서 export한 값이 .env보다 우선한다 (run.py · uv --env-file과 같음). GEMINI_API_KEY가 없으면 작업자 없이 켠다.
#   CONFLAB_DB · CONFLAB_DATA · CONFLAB_IMAGE_ROOT의 상대경로는 저장소 루트 기준
#   CONFLAB_ORIG        원래 폴더의 conference-lab (예전 화면 · prototype 가상환경 · 슬라이드 그림이 여기 있음)
#   CONFLAB_IMAGE_ROOT  슬라이드 그림 폴더 (기본: $CONFLAB_ORIG/prototype/data.nosync/extracted)
#   V4_PORT             새 화면 포트 (기본 5174). API는 예전 화면이 :8000으로 고정해 부르므로 8000
# 로그: backend/data.nosync/logs/{api,v4,old,worker}.log

set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
REPO="$(cd "$ROOT/.." && pwd)"

# 루트 .env: KEY=값 줄만 읽는다 (셸 코드로 실행하지 않음). 이미 export된 이름은 건드리지 않는다. 값은 찍지 않는다.
ENV_FILE="$REPO/.env"
if [ -f "$ENV_FILE" ]; then
  env_names="" n=0
  while IFS= read -r line || [ -n "$line" ]; do
    n=$((n + 1))
    line="${line%$'\r'}"
    line="${line#"${line%%[![:space:]]*}"}"          # 앞 공백
    case "$line" in ''|'#'*) continue ;; esac
    line="${line#export }"
    key="${line%%=*}" val="${line#*=}"
    if [ "$key" = "$line" ] || ! [[ "$key" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]]; then
      printf '.env %d번째 줄을 읽지 못해 건너뜀 (KEY=값 형식이 아님)\n' "$n" >&2; continue
    fi
    [ -n "${!key+x}" ] && continue                   # 셸 값 우선
    case "$val" in
      \"*\") val="${val#\"}" val="${val%\"}" ;;
      \'*\') val="${val#\'}" val="${val%\'}" ;;
      *) val="${val%% #*}" val="${val%"${val##*[![:space:]]}"}" ;;   # 줄 끝 주석 · 공백
    esac
    export "$key=$val"
    env_names="$env_names $key"
  done < "$ENV_FILE"
  printf '.env 읽음:%s\n' "${env_names:- (새 값 없음)}"
  unset line key val n env_names
fi
for key in CONFLAB_DB CONFLAB_DATA CONFLAB_IMAGE_ROOT; do  # 빈 값은 기본값으로, 상대경로는 저장소 루트 기준
  val="${!key-}"
  if [ -z "$val" ]; then unset "$key"
  else case "$val" in /*) ;; '~/'*) export "$key=$HOME/${val#'~/'}" ;; *) export "$key=$REPO/$val" ;; esac; fi
done
unset key val

ORIG="${CONFLAB_ORIG:-$HOME/Library/Mobile Documents/com~apple~CloudDocs/computer_science/3/2/졸프/conference-lab}"
BACK="$ROOT/backend"
FRONT="$ROOT/frontend"
PY="$BACK/.venv.nosync/bin/python"
DB="${CONFLAB_DB:-$BACK/data.nosync/conflab.db}"
PACKS="$BACK/data.nosync/real_packs"
ONE_PACK="$BACK/data.nosync/real_demo_pack.json"
LOGS="$BACK/data.nosync/logs"
IMG="${CONFLAB_IMAGE_ROOT:-$ORIG/prototype/data.nosync/extracted}"
PROTO="$ORIG/prototype"
API_PORT=8000
V4_PORT="${V4_PORT:-5174}"
OLD_PORT=5173
SLUG=acl2026-fictional

RESET=0 WORKER=1 OLD=1 OPEN=0
for a in "$@"; do
  case "$a" in
    --reset) RESET=1 ;;
    --no-worker) WORKER=0 ;;
    --no-old) OLD=0 ;;
    --open) OPEN=1 ;;
    -h|--help) sed -n '2,/^$/p' "$0"; exit 0 ;;
    *) echo "모르는 옵션: $a (--help)" >&2; exit 2 ;;
  esac
done

say() { printf '%s\n' "$*"; }
die() { printf '오류: %s\n' "$*" >&2; exit 1; }

# ---------------------------------------------------------------- 준비 확인
[ -x "$PY" ] || die "backend 가상환경 없음 → cd \"$BACK\" && UV_PROJECT_ENVIRONMENT=.venv.nosync uv sync"
if [ ! -d "$FRONT/node_modules" ]; then
  say "새 화면 패키지 설치 (npm install)…"
  (cd "$FRONT" && npm install) || die "npm install 실패"
fi
if [ "$OLD" = 1 ] && [ ! -d "$ORIG/frontend/node_modules" ]; then
  say "예전 화면 없음 ($ORIG/frontend/node_modules) → 예전 화면 없이 켬"; OLD=0
fi
[ -d "$IMG" ] || say "슬라이드 그림 폴더 없음 ($IMG) → 실제 발표는 추출 텍스트로 보임"

if [ "$WORKER" = 1 ]; then
  if [ ! -x "$PROTO/.venv.nosync/bin/python" ]; then
    say "prototype 가상환경 없음 ($PROTO/.venv.nosync) → 작업자 없이 켬"; WORKER=0
  elif [ -z "${GEMINI_API_KEY:-}" ]; then
    say "GEMINI_API_KEY 없음 ($ENV_FILE 또는 환경 변수) → 작업자 없이 켬 (분석·요약·추천은 미리 만든 결과만)"; WORKER=0
  fi
fi

busy=""
for p in "$API_PORT" "$V4_PORT" $([ "$OLD" = 1 ] && echo "$OLD_PORT"); do
  lsof -nP -iTCP:"$p" -sTCP:LISTEN >/dev/null 2>&1 && busy="$busy $p"
done
[ -z "$busy" ] || die "포트 사용 중:$busy (이미 켜져 있는지 확인: lsof -nP -iTCP:<포트> -sTCP:LISTEN)"

# ---------------------------------------------------------------- DB
make_db() {
  say "DB 만드는 중: $DB"
  (cd "$BACK" && "$PY" -m conflab_db.seed "$DB" --force) || die "seed 실패"
  # 묶음이 하나라도 모자라면 real_demo는 DB를 바꾸지 않고 2로 끝난다: 40개 → 101·102호 20개 → 1건 순서로 시도
  local full out
  if full=$(cd "$BACK" && "$PY" -m conflab_api.real_demo "$DB" --program "$PACKS" 2>&1); then
    say "$full"; return 0
  fi
  full="${full##*$'\n'}"
  say "전체 프로그램(101~105호 40개)은 넣지 못함: ${full:0:160}"
  if out=$(cd "$BACK" && "$PY" -m conflab_api.real_demo "$DB" --program "$PACKS" --base-only 2>&1); then
    say "$out"
    say "→ 101·102호만 실제 발표로 넣음 (103·104호는 가상). 나머지 묶음을 받은 뒤: real_demo <db> --program <폴더> --expansion-only"
    return 0
  fi
  out="${out##*$'\n'}"
  say "101·102호 실제 프로그램도 넣지 못함: ${out:0:160}"
  if [ -f "$ONE_PACK" ]; then
    say "→ 105호에 실제 발표 1건만"
    (cd "$BACK" && "$PY" -m conflab_api.real_demo "$DB" "$ONE_PACK") || die "real_demo 실패"
  else
    say "실제 발표 묶음 없음 → 가상 학회만"
  fi
}
if [ "$RESET" = 1 ] || [ ! -f "$DB" ]; then make_db; fi
mkdir -p "$LOGS"

# ---------------------------------------------------------------- 켜기 · 끄기
NAMES=() PIDS=()
start() {  # start <이름> <명령…>: 로그는 $LOGS/<이름>.log
  local name=$1; shift
  # 입력은 터미널에서 떼어 둔다 (백그라운드 작업이 터미널을 읽으려다 멈추지 않게)
  "$@" </dev/null >"$LOGS/$name.log" 2>&1 &
  NAMES+=("$name"); PIDS+=("$!")
}
kill_tree() {  # npm → vite처럼 자식까지
  local p=$1 c
  for c in $(pgrep -P "$p" 2>/dev/null); do kill_tree "$c"; done
  kill -TERM "$p" 2>/dev/null
}
STOPPING=0
stop_all() {
  [ "$STOPPING" = 1 ] && return; STOPPING=1
  [ "${#PIDS[@]}" -eq 0 ] && return  # bash 3.2는 set -u에서 빈 배열 펼치기를 오류로 본다
  say ""; say "모두 끄는 중…"
  local i
  for i in "${!PIDS[@]}"; do kill_tree "${PIDS[$i]}"; done
  sleep 1
  for i in "${!PIDS[@]}"; do kill -0 "${PIDS[$i]}" 2>/dev/null && kill -KILL "${PIDS[$i]}" 2>/dev/null; done
  # 작업자는 백그라운드라 Ctrl+C를 무시한 채 시작되어 TERM으로 끝난다 → 스스로 지우지 못한 '살아 있음' 기록을 지운다
  # (이 작업자 = 이름이 ':<pid>'로 끝남, 그리고 2분 넘게 갱신되지 않은 기록. 20초면 이미 꺼진 것으로 봄)
  if [ -n "$WORKER_PID" ]; then
    "$PY" - "$DB" "$WORKER_PID" <<'EOF' 2>/dev/null
import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
with c:
    c.execute("DELETE FROM worker_heartbeat WHERE name LIKE '%:' || ? OR seen_at < strftime('%Y-%m-%dT%H:%M:%S', 'now', '-2 minutes')",
              (sys.argv[2],))
EOF
  fi
  say "끔. 로그: $LOGS"
}
WORKER_PID=""
trap 'stop_all; exit 0' INT TERM
trap 'stop_all' EXIT

run_api() {
  cd "$BACK" && CONFLAB_DB="$DB" CONFLAB_IMAGE_ROOT="$IMG" exec .venv.nosync/bin/uvicorn conflab_api.app:app --port "$API_PORT"
}
run_v4() { cd "$FRONT" && CONFLAB_API="http://127.0.0.1:$API_PORT" exec npm run dev -- --port "$V4_PORT" --strictPort; }
run_old() { cd "$ORIG/frontend" && exec npm run dev -- --port "$OLD_PORT" --strictPort; }
# 모델(bge-m3 · 리랭커 · MiniCheck)은 이미 받아 둔 것을 쓴다 (허브 확인 요청이 멈춘 적이 있어 오프라인으로)
run_worker() {
  cd "$PROTO" && HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PYTHONUNBUFFERED=1 exec .venv.nosync/bin/python -m conflab worker --db "$DB"
}

wait_http() {  # wait_http <이름> <주소> <초>: 응답이 오면 (상태 코드 무관) 준비됨
  local name=$1 url=$2 secs=$3 i code
  for ((i = 0; i < secs * 2; i++)); do
    code=$(curl -s -o /dev/null -w '%{http_code}' "$url" 2>/dev/null || true)
    [ "$code" != "000" ] && [ -n "$code" ] && return 0
    sleep 0.5
  done
  say "$name 시작 안 됨. 로그 끝부분 ($LOGS/$name.log):"; tail -15 "$LOGS/$name.log"
  return 1
}

STARTED_AT=$(date -u +%Y-%m-%dT%H:%M:%S)
say "켜는 중… (로그: $LOGS)"
start api run_api
wait_http api "http://127.0.0.1:$API_PORT/api/me" 30 || exit 1
start v4 run_v4
[ "$OLD" = 1 ] && start old run_old
if [ "$WORKER" = 1 ]; then start worker run_worker; WORKER_PID=$!; fi
wait_http v4 "http://localhost:$V4_PORT/app/" 60 || exit 1
if [ "$OLD" = 1 ]; then wait_http old "http://localhost:$OLD_PORT/app/" 60 || say "예전 화면 없이 계속"; fi

V4="http://localhost:$V4_PORT/app/"
say ""
say "  새 화면 (v4)   $V4"
[ "$OLD" = 1 ] && say "  예전 화면      http://localhost:$OLD_PORT/app/"
say "  학회 중 시연   ${V4}#/c/$SLUG/?now=2026-10-15T10:52   (?now=off로 끔)"
say "  계정           attendee@example.com / seed-password   (주최자 organizer@example.com)"
if [ "$WORKER" = 1 ]; then say "  실시간 AI      작업자 켜는 중 (모델 올리는 데 1분쯤). 준비되면 알림"
else say "  실시간 AI      꺼짐 (미리 만든 결과·예시만)"; fi
say "  끄기           Ctrl+C"
say ""
[ "$OPEN" = 1 ] && open "$V4"

# ---------------------------------------------------------------- 지켜보기
worker_ready() {
  "$PY" - "$DB" "$STARTED_AT" <<'EOF' 2>/dev/null
import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
n = c.execute("SELECT count(*) FROM worker_heartbeat WHERE seen_at >= ?", (sys.argv[2],)).fetchone()[0]
sys.exit(0 if n else 1)
EOF
}
READY=0
while :; do
  for i in "${!PIDS[@]}"; do
    pid=${PIDS[$i]}; name=${NAMES[$i]}
    [ -z "$pid" ] && continue
    if ! kill -0 "$pid" 2>/dev/null; then
      say "$name 꺼짐. 로그 끝부분 ($LOGS/$name.log):"; tail -10 "$LOGS/$name.log"
      PIDS[$i]=""
      [ "$name" = api ] && exit 1
    fi
  done
  if [ "$WORKER" = 1 ] && [ "$READY" = 0 ] && worker_ready; then
    READY=1; say "실시간 AI 작업자 준비됨: 분석·요약·추천 버튼이 Gemini로 동작"
  fi
  sleep 2
done
