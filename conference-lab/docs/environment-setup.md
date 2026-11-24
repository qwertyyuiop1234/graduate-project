# 개인 설정과 API 키 관리

저장소 루트 `.env` 하나를 API 서버와 AI 작업자가 같이 읽습니다. 실제 값은 각자 로컬에만 보관하고, Git에는 빈 `.env.example`만 공유합니다. 이 파일에는 서비스 설정·자격 정보만 넣고, 참가자 개인정보나 연구 노트는 기존 DB에 둡니다.

## 처음 설정

저장소 루트에서 실행합니다. 이미 `.env`가 있다면 덮어쓰지 않습니다.

```sh
cp -n .env.example .env
chmod 600 .env
```

에디터로 `.env`를 열어 필요한 값만 채웁니다.

| 항목 | 용도 |
|---|---|
| `GEMINI_API_KEY` | Gemini 생성·요약·추천. 팀원 각자의 키 입력 |
| `ANTHROPIC_API_KEY` | 선택: 다른 모델로 근거 판정할 때 사용 |
| `CONFLAB_JUDGE_MODEL` | 선택: 근거 판정 모델. 비교 실험 중에는 고정 |
| `CONFLAB_SMTP_USER` | 발신 Gmail 주소 |
| `CONFLAB_SMTP_PASSWORD` | Gmail 앱 비밀번호. 일반 로그인 비밀번호가 아님 |
| `CONFLAB_SMTP_HOST`, `CONFLAB_SMTP_PORT` | Gmail 기본값 `smtp.gmail.com`, `587` |
| `CONFLAB_MAIL_FROM` | 선택: 발신 주소. 비워두면 SMTP 사용자 주소 |
| `CONFLAB_MAIL_SENDERS` | 초대 메일을 보낼 수 있는 주최자 로그인 이메일(쉼표 구분). 비워두면 아무도 보내지 못함. 초대로 만든 계정은 제외 |
| `CONFLAB_PUBLIC_URL` | `/app/` 이전 접속 주소. 현재 `http://localhost:8000` |
| `CONFLAB_DB` | API와 AI 작업자가 공유하는 SQLite 파일 |
| `CONFLAB_DATA` | 추출·검색·AI 산출물 폴더 |
| `CONFLAB_IMAGE_ROOT` | 웹에서 보여 줄 슬라이드 이미지 폴더 |
| `CONFLAB_CONTACT` | 선택: 자료 수집 User-Agent에 넣을 연락처 |

값에 공백이나 `#`이 있으면 따옴표로 감쌉니다. Gmail 앱 비밀번호는 표시용 공백을 빼고 입력합니다. 기존 쉘에서 `export`한 값은 `.env`보다 우선하므로 파일 변경이 반영되지 않으면 해당 변수를 `unset`한 뒤 다시 실행합니다.

## 실행

저장소 루트에서 실행합니다. `uv`가 `.env`를 읽으며, 추가 dotenv 라이브러리는 필요 없습니다. 경로 항목은 저장소 루트 기준 상대경로 또는 절대경로를 쓸 수 있습니다.

```sh
# 처음 설치한 팀원만: 가상 학회 DB 생성. 기존 DB가 있으면 실행하지 않음
python3 conference-lab/run.py seed

# 터미널 1: API 서버 → http://localhost:8000/app/
python3 conference-lab/run.py api

# 터미널 2: 실제 AI 작업자 (Gemini 키 필요, 요청 처리 시 API 비용 발생)
python3 conference-lab/run.py worker

# 기존 프로토타입 명령도 같은 설정 사용
python3 conference-lab/run.py prototype --help
```

프론트 최초 설치·변경 시 `cd conference-lab/frontend && npm ci && npm run build`로 빌드합니다. `prototype/Makefile`의 실험 명령도 같은 실행기를 거칩니다. 테스트 명령은 개인 `.env`를 로드하지 않습니다.

`.env`를 수정하면 API와 AI 작업자를 각각 중지(Ctrl+C)하고 다시 실행합니다. 실행기는 이미 실행 중인 서버를 자동으로 종료하지 않습니다. 8000번 포트가 사용 중이면 기존 서버부터 중지하세요. API 서버를 재시작하면 다시 로그인해야 합니다.

직접 `uv run uvicorn` 또는 `uv run python -m conflab`로 실행하면 이 실행기의 `.env` 로딩과 상대경로 정규화가 적용되지 않습니다. 팀에서는 위 명령을 사용하세요. `.env`는 프론트에 전달하지 않으며 키에 `VITE_` 접두사를 붙이지 않습니다.

`localhost` 링크는 본인 컴퓨터에서만 열립니다. 실제 초대 대상이 다른 컴퓨터를 사용한다면 도메인·접속 주소를 정한 후 `CONFLAB_PUBLIC_URL`을 수정하세요. Gmail 앱 비밀번호 발급은 [Google 안내](https://support.google.com/mail/answer/185833?hl=ko)를 참고하세요.
