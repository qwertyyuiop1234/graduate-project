"""React 참가자 화면 E2E (localhost, 새로 만든 시험용 DB + 실제 데모 묶음).

준비: seed → real_demo로 DB를 새로 만들고 uvicorn을 CONFLAB_DB=그 DB로 띄운다 (README 참고).
실행: python e2e/e2e_react.py <스크린샷 폴더>  (playwright, 설치된 Chrome 사용)
"""
import os
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

BASE = os.environ.get("CONFLAB_BASE", "http://127.0.0.1:8765")
SHOTS = sys.argv[1]
fails = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        fails.append(msg)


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
    page.goto(BASE + "/app/")
    page.wait_for_selector("text=로그인")
    page.fill("#email", "attendee@example.com")
    page.fill("#password", "wrong")
    page.click("button[type=submit]")
    page.wait_for_selector(".info.warn")
    check("맞지 않음" in page.inner_text(".info.warn"), "wrong password shows error")
    errors.clear()  # 401 응답은 의도한 것
    page.fill("#password", "seed-password")
    page.click("button[type=submit]")
    page.wait_for_selector(".card.conf")  # 첫 화면은 내 학회 목록 (#/)
    page.goto(BASE + "/app/#/c/acl2026-fictional/")
    page.wait_for_selector("a.talk")
    body = page.inner_text("main")
    check("CacheSlide" in body and "실제 공개 발표자료" in body, "timetable shows real talk with label")
    # 새 그리드 시간표는 발표 칸에 발표자를 넣지 않는다: 머리글이 학회 전체를 가상으로 표시하고, 목록 보기는 발표마다 표시한다
    check("가상 데이터" in page.inner_text("header") and "(가상)" in page.inner_text("header"), "header marks fictional data")
    page.screenshot(path=f"{SHOTS}/r1_timetable.png")
    page.click("button:has-text('목록')")
    check("(가상)" in page.inner_text("main"), "fictional talks still marked (가상) in list view")
    page.click("button:has-text('그리드')")
    real = page.locator("a.talk.realtalk").first
    real.locator("button.star").click()
    page.wait_for_selector(".toast")
    check("저장" in page.inner_text(".toast"), "star saves to schedule")
    page.goto(BASE + "/app/#/mine")
    page.wait_for_selector("main h1")
    check("CacheSlide" in page.inner_text("main"), "my schedule lists saved talk")
    page.locator(".card", has_text="CacheSlide").locator("text=자료만 저장으로 변경").click()
    page.wait_for_timeout(500)
    check("참석으로 변경" in page.locator(".card", has_text="CacheSlide").inner_text(), "status can switch to material only")
    page.locator("a.title", has_text="CacheSlide").click()
    page.wait_for_selector(".slide img")
    page.wait_for_function("() => { const i = document.querySelector('.slide img'); return i && i.complete && i.naturalWidth > 0; }", timeout=10000)
    check(True, "talk page shows real slide image")
    check("실제 공개 발표자료" in page.inner_text(".talkhead"), "talk header labeled real")
    page.click("text=다음 ›")
    check(page.inner_text(".navrow span") == "2 / 27", "slide navigation works")
    page.click("#runA")
    page.wait_for_selector(".item.fact", timeout=15000)
    panel = page.inner_text(".panel")
    model = page.get_attribute(".ctx.done .tag", "title") or ""  # 모델 이름은 결과 출처 표시의 title에 있다
    check("인용 확인됨" in panel and "AI 제안" in panel and "gemini" in model, "analysis shows facts, labeled suggestions, model")
    page.locator(".item.fact .chip.cite").first.click()
    check(page.inner_text(".navrow span") != "2 / 27", "evidence chip jumps to the cited slide")
    page.locator(".item.fact input[type=checkbox]").first.check()
    page.click("text=선택한 항목 저장")
    page.wait_for_timeout(800)
    check("노트에 저장됨" in page.inner_text(".panel"), "selected item saved to note")
    page.locator(".item.fact .fb button").first.click()
    page.wait_for_timeout(600)
    check(page.locator(".item.fact .fb button.on").count() >= 1, "feedback recorded")
    page.screenshot(path=f"{SHOTS}/r2_analysis.png", full_page=True)
    page.click("[role=tab]:has-text('노트')")
    where = int(page.inner_text(".navrow span").split("/")[0])
    page.fill("#slide-note", "검증 노트 테스트")
    page.fill(".panel textarea >> nth=1", "발표 전체 메모 테스트")  # 슬라이드 노트 저장이 메모 때문에 취소되지 않아야 한다
    page.wait_for_timeout(1500)
    page.reload()
    page.wait_for_selector(".tabs")
    page.click("[role=tab]:has-text('노트')")
    page.click(f"button.thumb[aria-label='슬라이드 {where}']")
    page.wait_for_timeout(500)
    check(page.input_value("#slide-note") == "검증 노트 테스트", "slide note autosaved and restored")
    check(page.input_value(".panel textarea >> nth=1") == "발표 전체 메모 테스트", "talk memo autosaved separately")
    check("저장한 AI 항목" in page.inner_text(".panel"), "saved items visible in notes tab")
    check(page.locator(".panel .item .tag.ok, .panel .item .tag.warn").count() >= 1, "saved items show evidence status")
    # 입력하는 동안 자동 저장이 끼어들어도 글자가 사라지지 않는다
    page.fill("#slide-note", "")
    page.locator("#slide-note").press_sequentially("천천히 쓰는 노트 입력", delay=90)
    page.wait_for_timeout(900)
    check(page.input_value("#slide-note") == "천천히 쓰는 노트 입력", "typing during autosave keeps every character")
    # 세션이 끊기면 로그인으로 돌아가고, 저장 못 한 노트는 다시 로그인한 뒤 저장된다
    page.context.clear_cookies()
    page.fill("#slide-note", "끊긴 뒤 쓴 노트")
    page.wait_for_selector("#email", timeout=5000)
    check(True, "401 sends the user back to login")
    errors.clear()  # 끊긴 세션의 401은 의도한 것
    page.fill("#password", "seed-password")
    page.click("button[type=submit]")
    page.wait_for_selector(".tabs")
    check("저장하지 못했던 노트 1개" in page.inner_text(".toast"), "pending note saved after login")
    page.click("[role=tab]:has-text('노트')")
    page.click(f"button.thumb[aria-label='슬라이드 {where}']")
    check(page.input_value("#slide-note") == "끊긴 뒤 쓴 노트", "pending note restored on the talk page")
    # 다른 탭에서 다른 계정으로 로그인하면, 이 탭의 노트를 그 계정으로 저장하지 않는다
    talk_url = page.url
    talk_id = talk_url.rstrip("/").split("/")[-1]
    # 같은 브라우저 쿠키로 다른 계정 로그인 (다른 탭에서 로그인한 것과 같다)
    page.evaluate("""() => fetch('/api/login', {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({email: 'host@example.com', password: 'seed-password'})})""")
    page.fill("#slide-note", "탭 전환 뒤 노트")
    page.wait_for_selector(".toast:has-text('다른 계정')", timeout=5000)
    check(True, "save refused when another tab switched the account")
    page.wait_for_timeout(800)
    host_notes = page.evaluate(f"() => fetch('/api/talks/{talk_id}').then(r => r.json()).then(d => JSON.stringify(d.notes || {{}}))")
    check("탭 전환 뒤 노트" not in host_notes, "other account did not receive the note")
    errors.clear()  # 의도한 409
    page.evaluate("() => fetch('/api/logout', {method: 'POST'})")
    page.goto(talk_url)
    page.reload()
    page.wait_for_selector("#email")
    page.fill("#password", "seed-password")  # 기본 계정 = attendee
    page.click("button[type=submit]")
    page.wait_for_selector(".toast:has-text('저장하지 못했던 노트 1개')", timeout=5000)
    check(True, "the original user's kept note is saved after logging back in")
    page.wait_for_selector(".tabs")
    page.click("[role=tab]:has-text('노트')")
    page.click(f"button.thumb[aria-label='슬라이드 {where}']")
    check(page.input_value("#slide-note") == "탭 전환 뒤 노트", "kept note shown for the original user")
    errors.clear()
    page.click("[role=tab]:has-text('요약')")
    check("가상 수치" not in page.inner_text(".panel"), "no fictional summary on real talk")
    talk_url = page.url
    page.click("text=연구 프로필")
    page.fill("#pf-topic", "다른 연구 주제")
    page.click(".modal >> text=저장")
    page.wait_for_selector(".toast:has-text('프로필')", timeout=5000)  # 앞의 알림이 남아 있을 수 있다
    check(True, "profile saves")
    page.reload()
    page.wait_for_selector(".tabs")
    check("테스트 프로필" in page.inner_text(".panel .info.warn"), "profile mismatch notice on top of the result")
    # 이미지를 못 읽으면 추출 텍스트로 대신 보여 준다
    page.route("**/api/slides/*/image", lambda route: route.abort())
    page.goto(talk_url)
    page.reload()
    page.wait_for_selector(".slide pre.slidetext", timeout=5000)
    check(True, "broken slide image falls back to text")
    page.unroute("**/api/slides/*/image")
    errors.clear()  # 일부러 막은 이미지 요청 오류
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(BASE + "/app/#/c/acl2026-fictional/")
    page.wait_for_selector("a.talk")
    page.screenshot(path=f"{SHOTS}/r3_mobile.png")
    overflow = page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth + 1")
    check(not overflow, "no horizontal overflow at phone width")
    check(not errors, f"no JS errors {errors[:2]}")
    b.close()
print(f"{len(fails)} failure(s)")
sys.exit(1 if fails else 0)
