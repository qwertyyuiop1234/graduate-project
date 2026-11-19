"""실시간 AI(분석·요약·추천) 웹 흐름 E2E (v4 화면). 외부 LLM은 부르지 않는다 (fake_worker.py가 가짜 응답).

이 스크립트가 직접 준비한다: 새 가상 학회 DB(seed) → API 서버(:8766) → 가짜 작업자. 끝나면 모두 멈춘다.
실행: <playwright가 있는 python> e2e/e2e_live.py <스크린샷 폴더>   (npm run build 먼저, 설치된 Chrome 사용)
환경 변수: CONFLAB_LIVE_PORT(기본 8766) · CONFLAB_PROTO_PY(작업자 python, 기본 prototype/.venv.nosync/bin/python)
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
PROTO_PY = os.environ.get("CONFLAB_PROTO_PY", str(PROTO / ".venv.nosync/bin/python"))
PORT = int(os.environ.get("CONFLAB_LIVE_PORT", "8766"))
BASE = f"http://127.0.0.1:{PORT}"
SLUG = "acl2026-fictional"
C = f"{BASE}/app/#/c/{SLUG}"
SHOTS = sys.argv[1]
fails = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg, flush=True)
    if not cond:
        fails.append(msg)


def toast(page, text, timeout=5000):
    page.wait_for_selector(f".astryx-toast:has-text('{text}')", timeout=timeout)
    return page.locator(".astryx-toast", has_text=text).last


def rec_status(page):
    """추천 진행 줄 (role=status). 작업 중이면 '추천 … 1–2분 걸릴 수 있음'"""
    page.wait_for_function("() => [...document.querySelectorAll('.home-recs [role=status]')].some(e => e.textContent.includes('추천'))",
                           timeout=8000)


def open_talk(page, title):
    """시간표 격자에서 그 발표 칸을 눌러 연다 (끝난 발표라 '내 연구 연결' 탭이 기본)"""
    page.goto(f"{C}/timetable")
    page.wait_for_selector(".tt-grid a.tt-cell")
    page.locator("a.tt-cell", has_text=title).first.click()
    page.wait_for_selector(".talk-page .talk-panel")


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
    return subprocess.Popen([PROTO_PY, LAB / "frontend/e2e/fake_worker.py", str(db), "--delay", "1.2"],
                            cwd=PROTO, env={**env, "PYTHONPATH": str(PROTO), "PYTHONDONTWRITEBYTECODE": "1"},
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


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
        page.goto(f"{C}/")
        page.fill("#email", "attendee@example.com")
        page.fill("#password", "seed-password")
        page.click("button[type=submit]")
        page.wait_for_selector(".home-recs")
        errors.clear()  # 로그인 전 /api/me의 401은 의도한 것

        # 1) 추천 (홈 '내 연구와 가까운 발표')
        recs = page.locator(".home-recs")
        check("Google Gemini API로 보냄" in recs.inner_text(), "recommend shows what will be sent")
        page.locator(".home-recs").get_by_role("button", name="추천받기").click()
        rec_status(page)
        check(True, "recommend shows progress")
        page.wait_for_selector(".home-rec", timeout=30000)
        n = page.locator(".home-rec").count()
        check(1 <= n <= 5, f"recommendations listed ({n})")
        check("E2E 가짜 추천 이유" in recs.inner_text() and "AI 이유" in recs.inner_text(), "AI reason labeled")
        toast(page, "새로 만듦")
        page.screenshot(path=f"{SHOTS}/l1_recommend.png", full_page=True)
        first = page.locator(".home-rec .home-rec-ttl").first.inner_text()
        page.locator(".home-rec").first.get_by_role("button", name="관심 없음").click()
        page.wait_for_timeout(300)
        check(first not in page.locator(".home-recs").inner_text(), "dismissed talk leaves the list")
        # v4 (D9): 되돌리기로 다시 보이고, 되돌리지 않으면 잠시 뒤 서버에 '관심 없음'으로 기록된다
        toast(page, "추천에서 뺌").get_by_role("button", name="되돌리기").click()
        page.wait_for_timeout(300)
        check(first in page.locator(".home-recs").inner_text(), "undo brings the dismissed talk back")
        first_id = int(page.locator(".home-rec .home-rec-ttl").first.get_attribute("href").rstrip("/").split("/")[-1])
        page.locator(".home-rec").first.get_by_role("button", name="관심 없음").click()
        page.wait_for_timeout(10500)
        dismissed = page.evaluate(f"() => fetch('/api/conferences/{SLUG}/mine').then(r => r.json()).then(m => m.dismissed || [])")
        check(first_id in dismissed and first not in page.locator(".home-recs").inner_text(),
              "dismissal is recorded on the server after the undo window")

        # 1b) 시간표 추천 거르기: 데스크톱 오른쪽 패널 · 휴대폰 이유 줄 (같은 추천, 관심 없음으로 뺀 것은 빠짐)
        left = page.locator(".home-rec").count()
        page.goto(f"{C}/timetable?filter=rec")
        page.wait_for_selector(".tt-recpanel")
        check(page.locator(".tt-recpanel .tt-rprow").count() == left and first not in page.inner_text(".tt-recpanel")
              and "Google Gemini API로 보냄" in page.inner_text(".tt-recpanel"), "timetable rec filter panel lists the same recommendations")
        page.screenshot(path=f"{SHOTS}/l1b_timetable_rec.png")
        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(f"{C}/timetable?filter=rec&past=open")
        page.wait_for_selector(".tt-list .tt-row")
        rows = page.locator(".tt-list .tt-row")
        check(rows.count() == left and page.locator(".tt-list .tt-row .tt-why").count() == left
              and "E2E 가짜 추천 이유" in page.inner_text(".tt-list"), "phone rec filter shows only recommended rows with reasons")
        page.set_viewport_size({"width": 1280, "height": 900})

        # 2) 실시간 분석 (가상 발표, AI 처리 허용)
        open_talk(page, "Speculative Decoding")
        page.wait_for_selector("#runA")
        check("Google Gemini API로 보냄" in page.inner_text(".talk-panel .v4-send"), "analysis shows what will be sent")
        # 노트는 있을 때만 고를 수 있다: 슬라이드 노트를 쓰면 '내 노트도 함께 보냄'이 나타나고, 고르면 안내 줄에 붙는다
        page.fill("#slide-note", "E2E 노트")
        page.wait_for_selector(".talk-note-st:has-text('자동 저장됨')", timeout=5000)
        box = page.get_by_role("checkbox", name="내 노트도 함께 보냄")
        check(not box.is_checked(), "notes are off by default")
        box.check()
        check("슬라이드 노트 1" in page.inner_text(".talk-panel .v4-send"), "notes mention appears when chosen")
        page.click("#runA")
        page.wait_for_selector(".talk-running", timeout=5000)
        check(page.locator(".talk-running .astryx-stepper, .talk-running [aria-label='분석 진행 단계']").count() >= 1,
              "analysis shows progress steps")
        page.wait_for_selector(".talk-fact", timeout=30000)
        panel = page.inner_text(".talk-panel")
        prov = page.inner_text("#talk-prov")
        check("실시간 생성" in prov and "e2e-fake-model" in prov, "result labeled live with model")
        check("프로필 + 노트" in prov, "result line says the notes were sent")
        # 한국어 슬라이드: 인용은 코드로 확인하지만 의미 검사(영어 전용 MiniCheck)는 못 해 근거 부족 + 이유
        check("근거 부족" in panel and "한국어 자료라 의미 검사" in panel and "E2E 가짜 응답" in panel,
              "Korean evidence shows why it is not verified")
        check("E2E 가짜 아이디어" in panel, "AI suggestions shown")
        page.screenshot(path=f"{SHOTS}/l2_analysis.png", full_page=True)
        page.locator(".talk-rerun").get_by_role("button", name="다시 실행 설정 열기").click()
        check(not page.get_by_role("checkbox", name="내 노트도 함께 보냄").is_checked(), "notes are off again for the next run")
        back = page.url

        if PACK.exists():  # 영어 실제 발표: 인용 검사 + 의미 검사(가짜 점수) 통과
            open_talk(page, "CacheSlide")
            page.wait_for_selector("#runA")
            page.click("#runA")
            page.wait_for_selector(".talk-fact", timeout=30000)
            panel = page.inner_text(".talk-panel")
            check("실시간 생성" in page.inner_text("#talk-prov") and "인용 확인됨" in panel, "English real talk fact verified live")
            page.goto(back)
            page.reload()
            page.wait_for_selector(".talk-page .talk-panel")
        else:
            print("SKIP English real talk (no local demo pack)")

        # 3) 요약
        page.get_by_role("tab", name="요약").click()
        page.wait_for_selector(".talk-panel .talk-summ-h")
        check("프로필·노트는 안 보냄" in page.inner_text(".talk-panel .v4-send"), "summary says profile and notes are not sent")
        page.click("#runS")
        page.wait_for_selector(".talk-summ-list", timeout=30000)
        check("E2E 가짜 요약" in page.inner_text(".talk-panel"), "summary generated live")
        check(page.locator(".talk-summ-list .talk-evchip").count() >= 1, "summary sentence has evidence chip")

        # 4) 프로필을 바꾸면 결과·추천에 안내
        talk_link = back.split("?")[0]
        page.click(".v4-acct")
        page.get_by_role("menuitem", name="연구 프로필").click()
        page.fill("#pf-topic", "완전히 다른 연구 주제")
        page.locator(":is(dialog, [role=dialog])").get_by_role("button", name="저장", exact=True).click()
        toast(page, "프로필 저장함")
        page.goto(talk_link)
        page.reload()
        page.wait_for_selector(".talk-fact")
        page.wait_for_selector(".talk-panel:has-text('결과를 만든 뒤 프로필이 바뀜')")
        check("결과를 만든 뒤 프로필이 바뀜" in page.inner_text(".talk-panel"), "live result notices profile change")
        page.goto(f"{C}/")
        page.wait_for_selector(".home-recs .home-rec")
        page.wait_for_selector(".home-recs:has-text('추천을 만든 뒤 프로필이 바뀜')")
        check("추천을 만든 뒤 프로필이 바뀜" in page.inner_text(".home-recs"), "recommendations marked stale")

        # 5) 작업 중 새로고침해도 진행 상황을 이어서 보여 준다
        page.locator(".home-recs").get_by_role("button", name="다시 추천받기").click()
        rec_status(page)
        page.reload()
        rec_status(page)
        check(True, "pending job resumes after reload")
        page.wait_for_function("() => document.querySelector('.home-recs [role=status]')?.textContent === ''", timeout=30000)
        page.wait_for_selector(".home-rec", timeout=30000)
        check("추천을 만든 뒤 프로필이 바뀜" not in page.inner_text(".home-recs"), "new recommendations use the new profile")

        # 6) 작업자가 멈추면 실시간 요청을 받지 않는다
        worker.send_signal(signal.SIGINT)
        worker.wait(timeout=15)
        page.reload()
        page.wait_for_selector(".home-recs")
        check("실시간 추천 꺼짐" in page.inner_text(".home-recs") and page.locator(".home-recs").get_by_role("button", name="추천받기").count() == 0,
              "no recommend button when worker is off")
        open_talk(page, "Attention 커널 융합")
        page.wait_for_selector("#runA")
        check("실시간 분석 꺼짐 · 외부로 보내지 않음" in page.inner_text(".talk-panel") and "예시 결과 보기" in page.inner_text("#runA"),
              "analysis says live analysis is off")
        page.get_by_role("tab", name="요약").click()
        page.wait_for_selector(".talk-panel .talk-summ-h")
        check("자료 기반 요약 없음" in page.inner_text(".talk-panel") and page.locator("#runS").count() == 0,
              "summary says it cannot be made now")

        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(f"{C}/")
        page.wait_for_selector(".home-recs")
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
