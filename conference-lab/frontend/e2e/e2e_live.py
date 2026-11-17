"""실시간 AI(분석·요약·추천) 웹 흐름 E2E. 외부 LLM은 부르지 않는다 (fake_worker.py가 가짜 응답).

이 스크립트가 직접 준비한다: 새 가상 학회 DB(seed) → API 서버(:8766) → 가짜 작업자. 끝나면 모두 멈춘다.
실행: <playwright가 있는 python> e2e/e2e_live.py <스크린샷 폴더>   (npm run build 먼저, 설치된 Chrome 사용)
"""
import os
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

LAB = Path(__file__).resolve().parents[2]
BACKEND, PROTO = LAB / "backend", LAB / "prototype"
PORT = int(os.environ.get("CONFLAB_LIVE_PORT", "8766"))
BASE = f"http://127.0.0.1:{PORT}"
SHOTS = sys.argv[1]
fails = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        fails.append(msg)


tmp = Path(tempfile.mkdtemp(prefix="conflab-live-e2e-"))
db = tmp / "conflab.db"
env = {**os.environ, "CONFLAB_DB": str(db)}
subprocess.run([BACKEND / ".venv.nosync/bin/python", "-m", "conflab_db.seed", str(db)], cwd=BACKEND, check=True,
               capture_output=True)
# 실제 공개 발표(영어) 데모 묶음이 이 컴퓨터에 있으면 함께 넣는다 (저장소에는 없다: 덱 텍스트 포함)
PACK = BACKEND / "data.nosync/real_demo_pack.json"
if PACK.exists():
    subprocess.run([BACKEND / ".venv.nosync/bin/python", "-m", "conflab_api.real_demo", str(db), str(PACK)], cwd=BACKEND,
                   check=True, capture_output=True)
api = subprocess.Popen([BACKEND / ".venv.nosync/bin/uvicorn", "conflab_api.app:app", "--port", str(PORT)], cwd=BACKEND, env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def start_worker():
    return subprocess.Popen([PROTO / ".venv.nosync/bin/python", LAB / "frontend/e2e/fake_worker.py", str(db), "--delay", "1.2"],
                            cwd=PROTO, env={**env, "PYTHONPATH": str(PROTO)}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True)


worker = start_worker()
try:
    assert worker.stdout.readline().strip() == "fake worker ready"
    for _ in range(60):
        try:
            urllib.request.urlopen(BASE + "/app/", timeout=2)
            break
        except Exception:
            time.sleep(0.5)

    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        page = b.new_page(viewport={"width": 1280, "height": 900})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: m.type == "error" and errors.append(m.text))
        page.goto(BASE + "/app/#/c/acl2026-fictional/")
        page.fill("#email", "attendee@example.com")
        page.fill("#password", "seed-password")
        page.click("button[type=submit]")
        page.wait_for_selector(".recs")
        errors.clear()  # 로그인 전 /api/me의 401은 의도한 것

        # 1) 추천
        recs = page.locator(".recs")
        check("Google Gemini API로 보냄" in recs.inner_text(), "recommend shows what will be sent")
        page.click("#runR")
        page.wait_for_selector(".recs [role=status]", timeout=5000)
        check(True, "recommend shows progress")
        page.wait_for_selector(".rec", timeout=30000)
        n = page.locator(".rec").count()
        check(1 <= n <= 5, f"recommendations listed ({n})")
        check("E2E 가짜 추천 이유" in recs.inner_text() and "추천 이유 (AI)" in recs.inner_text(), "AI reason labeled")
        page.screenshot(path=f"{SHOTS}/l1_recommend.png", full_page=True)
        first = page.locator(".rec .title").first.inner_text()
        page.locator(".rec").first.locator("text=관심 없음").click()
        page.wait_for_timeout(800)
        check(first not in page.locator(".recs").inner_text(), "dismissed talk leaves the list")

        # 2) 실시간 분석 (가상 발표, AI 처리 허용)
        page.locator("a.talk", has_text="Speculative Decoding").first.click()
        page.wait_for_selector("#runA")
        check("Google Gemini API로 보내" in page.inner_text(".panel .send"), "analysis shows what will be sent")
        page.check(".ctx input[type=checkbox]")
        check("내 노트" in page.inner_text(".panel .send"), "notes mention appears when chosen")
        page.click("#runA")
        page.wait_for_selector(".progress", timeout=5000)
        check(True, "analysis shows progress steps")
        page.wait_for_selector(".item.fact", timeout=30000)
        panel = page.inner_text(".panel")
        model = page.get_attribute(".ctx.done .tag", "title") or ""  # 모델 이름은 결과 출처 표시의 title에 있다
        check("실시간 생성" in panel and "e2e-fake-model" in model, "result labeled live with model")
        # 한국어 슬라이드: 인용은 코드로 확인하지만 의미 검사(영어 전용 MiniCheck)는 못 해 근거 부족 + 이유
        check("근거 부족" in panel and "한국어 자료라 의미 검사" in panel and "E2E 가짜 응답" in panel,
              "Korean evidence shows why it is not verified")
        check("E2E 가짜 아이디어" in panel, "AI suggestions shown")
        page.screenshot(path=f"{SHOTS}/l2_analysis.png", full_page=True)

        if PACK.exists():  # 영어 실제 발표: 인용 검사 + 의미 검사(가짜 점수) 통과
            back = page.url
            page.goto(BASE + "/app/#/c/acl2026-fictional/")
            page.locator("a.talk.realtalk").first.click()
            page.wait_for_selector("#runA")
            page.click("#runA")
            page.wait_for_selector(".item.fact", timeout=30000)
            panel = page.inner_text(".panel")
            check("실시간 생성" in panel and "인용 확인됨" in panel, "English real talk fact verified live")
            page.goto(back)
            page.reload()
            page.wait_for_selector(".tabs")
        else:
            print("SKIP English real talk (no local demo pack)")

        # 3) 요약
        page.click("[role=tab]:has-text('요약')")
        page.click("#runS")
        page.wait_for_selector(".sumitem", timeout=30000)
        check("E2E 가짜 요약" in page.inner_text(".panel"), "summary generated live")
        check(page.locator(".sumitem .chip.cite").count() >= 1, "summary sentence has evidence chip")

        # 4) 프로필을 바꾸면 결과·추천에 안내
        talk_url = page.url
        page.click("text=연구 프로필")
        page.fill("#pf-topic", "완전히 다른 연구 주제")
        page.click(".modal >> text=저장")
        page.wait_for_selector(".toast:has-text('프로필')", timeout=5000)
        page.goto(talk_url)
        page.reload()
        page.wait_for_selector(".tabs")
        check("다른 연구 프로필로 만든 것" in page.inner_text(".panel"), "live result notices profile change")
        page.goto(BASE + "/app/#/c/acl2026-fictional/")
        page.wait_for_selector(".recs")
        check("연구 프로필이 바뀜" in page.inner_text(".recs"), "recommendations marked stale")

        # 5) 작업 중 새로고침해도 진행 상황을 이어서 보여 준다
        page.click("#runR")
        page.wait_for_selector(".recs [role=status]", timeout=5000)
        page.reload()
        page.wait_for_selector(".recs [role=status]", timeout=5000)
        check(True, "pending job resumes after reload")
        page.wait_for_selector(".rec", timeout=30000)
        check("연구 프로필이 바뀜" not in page.inner_text(".recs"), "new recommendations use the new profile")

        # 6) 작업자가 멈추면 실시간 요청을 받지 않는다
        worker.send_signal(signal.SIGINT)
        worker.wait(timeout=15)
        page.reload()
        page.wait_for_selector(".recs")
        check("추천받을 수 없음" not in page.inner_text(".recs") and page.locator("#runR").count() == 0, "no recommend button when worker is off")
        page.locator("a.talk", has_text="Attention 커널 융합").first.click()
        page.wait_for_selector("#runA")
        check("지금은 실시간 분석을 쓸 수 없음" in page.inner_text(".panel"), "analysis says live analysis is off")
        page.click("[role=tab]:has-text('요약')")
        check("지금은 만들 수 없음" in page.inner_text(".panel"), "summary says it cannot be made now")

        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(BASE + "/app/#/c/acl2026-fictional/")
        page.wait_for_selector(".recs")
        page.screenshot(path=f"{SHOTS}/l3_mobile.png", full_page=True)
        check(not page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth + 1"), "no horizontal overflow at phone width")
        check(not errors, f"no JS errors {errors[:2]}")
        b.close()
finally:
    for proc in (worker, api):
        if proc.poll() is None:
            proc.send_signal(signal.SIGINT)
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
print(f"{len(fails)} failure(s)")
sys.exit(1 if fails else 0)
