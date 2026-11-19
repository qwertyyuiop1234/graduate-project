"""React 참가자 화면 E2E (v4 · Astryx, localhost, 새로 만든 시험용 DB + 실제 데모 묶음).

준비: npm run build (dist/를 FastAPI가 /app/에서 내보낸다) → seed → real_demo로 DB를 새로 만들고
      uvicorn을 CONFLAB_DB=그 DB, :8765로 띄운다 (README 참고). 작업자는 띄우지 않는다 (미리 만든 결과·예시 경로).
실행: python e2e/e2e_react.py <스크린샷 폴더>  (playwright, 설치된 Chrome 사용, CONFLAB_BASE로 주소를 바꿀 수 있음)

앞부분은 예전 화면에서 확인하던 동작을 v4 화면의 선택자로 그대로 확인하고, 뒷부분(v4)은 새 핵심 흐름을 확인한다:
홈 다음 내 발표 + 겹침 해결과 되돌리기(시연 시계 10:52) · 시간표 지난 시간 접기와 추천 거르기 · 담기 트레이 → 내 연구 ·
근거 시트 열기/닫기와 포커스 복귀 · 320px 거르기 막대 겹침 없음 · 화면 테마(기본 밝게, 어둡게 유지, 기기 설정).
"""
import os
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

BASE = os.environ.get("CONFLAB_BASE", "http://127.0.0.1:8765")
APP = BASE + "/app/"
SLUG = "acl2026-fictional"
C = f"{APP}#/c/{SLUG}"
DEMO = "now=2026-10-15T10:52"  # 학회 첫날 10:52 (시연 시계)
SHOTS = sys.argv[1]
fails = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg, flush=True)
    if not cond:
        fails.append(msg)


def login(page, email="attendee@example.com", password="seed-password"):
    page.wait_for_selector("#email")
    page.fill("#email", email)
    page.fill("#password", password)
    page.click("button[type=submit]")


def toast(page, text, timeout=5000):
    """Astryx 토스트 (role=region '알림' 안 .astryx-toast)"""
    page.wait_for_selector(f".astryx-toast:has-text('{text}')", timeout=timeout)
    return page.locator(".astryx-toast", has_text=text).last


def pager(page):
    return page.inner_text(".talk-pager-n").strip()


def api_json(page, method, path, body=None):
    """이 페이지의 로그인 쿠키로 API를 부른다 (준비·확인용)"""
    return page.evaluate("""async ([m, p, b]) => { const r = await fetch(p, {method: m, headers: {'Content-Type': 'application/json'},
        body: b ? JSON.stringify(b) : undefined}); return r.ok ? r.json() : {status: r.status}; }""", [method, path, body])


def overlap(a, b):
    return not (a["x"] + a["width"] <= b["x"] + 0.5 or b["x"] + b["width"] <= a["x"] + 0.5
                or a["y"] + a["height"] <= b["y"] + 0.5 or b["y"] + b["height"] <= a["y"] + 0.5)


for _ in range(60):
    try:
        urllib.request.urlopen(APP, timeout=2)
        break
    except Exception:
        time.sleep(0.5)

with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome", headless=True)
    page = b.new_page(viewport={"width": 1280, "height": 900})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: m.type == "error" and errors.append(m.text))
    page.goto(APP)
    page.wait_for_selector("h1:has-text('학회 입장')")
    page.fill("#email", "attendee@example.com")
    page.fill("#password", "wrong")
    page.click("button[type=submit]")
    page.wait_for_selector(".lg-err[role=alert]")
    check("맞지 않음" in page.inner_text(".lg-err"), "wrong password shows error")
    errors.clear()  # 401 응답은 의도한 것
    page.fill("#password", "seed-password")
    page.click("button[type=submit]")
    # 예전: 첫 화면은 내 학회 목록. v4(D1): 학회가 1개면 목록을 건너뛰고 그 학회 홈으로 간다
    page.wait_for_function("location.hash.startsWith('#/c/')")
    page.wait_for_selector("main.v4-main.home-page")
    check(f"#/c/{SLUG}/" in page.url, "single conference skips the list to its home after login")
    page.goto(f"{C}/timetable")
    page.wait_for_selector(".tt-grid a.tt-cell")
    body = page.inner_text("main")
    check("CacheSlide" in body and "실제 공개 발표자료" in body, "timetable shows real talk with label")
    # 격자 칸에도 발표자를 '(가상)'과 함께 보이고, 머리줄은 학회 전체를 가상 데이터로 표시한다
    check("가상 데이터" in page.inner_text("header") and "(가상)" in page.inner_text("header"), "header marks fictional data")
    page.screenshot(path=f"{SHOTS}/r1_timetable.png")
    page.get_by_role("radio", name="목록").click()
    page.wait_for_selector(".tt-dlist .tt-row")
    check("(가상)" in page.inner_text("main"), "fictional talks still marked (가상) in list view")
    # 격자 칸은 줄 전체가 링크라 ☆ 버튼이 없다 (링크 안에 버튼을 두지 않음). ☆는 목록 보기 줄에 있다
    page.locator(".tt-row", has_text="CacheSlide").locator(".v4-star").click()
    check("내 일정에 추가함" in toast(page, "내 일정에 추가함").inner_text(), "star saves to schedule")
    page.get_by_role("radio", name="격자").click()
    page.wait_for_selector(".tt-grid")
    page.goto(APP + "#/mine")  # 예전 주소 → #/c/<slug>/mine
    page.wait_for_selector("main.sch-page h1")
    check("CacheSlide" in page.inner_text("main"), "my schedule lists saved talk")
    row = page.locator(".sch-row", has_text="CacheSlide")
    row.locator(".v4-stbtn").click()
    page.get_by_role("menuitemradio", name="자료만 저장").click()
    page.wait_for_timeout(600)
    check("자료만 저장" in page.locator(".sch-row", has_text="CacheSlide").locator(".v4-stbtn").inner_text(),
          "status can switch to material only")
    page.locator(".sch-row a.sch-ttl", has_text="CacheSlide").click()
    page.wait_for_selector(".talk-viewer img")
    page.wait_for_function("() => { const i = document.querySelector('.talk-viewer img'); return i && i.complete && i.naturalWidth > 0; }",
                           timeout=10000)
    check(True, "talk page shows real slide image")
    check("실제 공개 발표자료" in page.inner_text(".talk-dhead"), "talk header labeled real")
    page.get_by_role("button", name="다음 슬라이드").click()
    check(pager(page) == "2 / 27", "slide navigation works")
    page.click("#runA")  # 작업자가 없으면 '미리 만든 결과 보기'
    page.wait_for_selector(".talk-fact", timeout=15000)
    panel = page.inner_text(".talk-panel")
    prov = page.inner_text("#talk-prov")  # 출처 줄: '이 결과: [미리 만든 결과] · 실제 파이프라인 결과 · 모델 · 노트 안 씀'
    check("인용 확인됨" in panel and "AI 제안" in panel and "gemini" in prov.lower(), "analysis shows facts, labeled suggestions, model")
    page.locator(".talk-fact .talk-evchip").first.click()
    try:
        page.wait_for_function("() => document.querySelector('.talk-pager-n')?.textContent.trim() !== '2 / 27'", timeout=3000)
    except Exception:
        pass
    check(pager(page) != "2 / 27", "evidence chip jumps to the cited slide")
    talk_id = page.url.split("#")[1].split("?")[0].split("/talk/")[1].split("/")[0]
    fact_text = next(i["text"] for i in api_json(page, "GET", f"/api/talks/{talk_id}")["analysis"]["items"] if i["kind"] == "fact")
    page.locator(".talk-fact .talk-pick").first.click()
    page.locator(".talk-dtray").get_by_role("button", name="내 연구에 저장").click()
    page.wait_for_selector(".talk-fact .talk-saved-in", timeout=5000)
    check("저장됨" in page.inner_text(".talk-panel"), "selected item saved to my research")
    page.locator(".talk-fact .talk-fbbtn").first.click()
    page.wait_for_timeout(600)
    check(page.locator(".talk-fact .talk-fbbtn[aria-pressed=true]").count() >= 1, "feedback recorded")
    page.screenshot(path=f"{SHOTS}/r2_analysis.png", full_page=True)
    # 데스크톱: 슬라이드 노트·발표 전체 메모는 왼쪽 뷰어 아래 (탭을 바꾸지 않음)
    where = int(pager(page).split("/")[0])
    page.fill("#slide-note", "검증 노트 테스트")
    page.get_by_role("button", name="발표 전체 메모").click()
    page.fill("#talk-memo", "발표 전체 메모 테스트")  # 슬라이드 노트 저장이 메모 때문에 취소되지 않아야 한다
    page.wait_for_timeout(1500)
    page.reload()
    page.wait_for_selector(".talk-page .talk-thumb")
    page.locator(".talk-thumb").nth(where - 1).click()
    page.wait_for_timeout(500)
    check(page.input_value("#slide-note") == "검증 노트 테스트", "slide note autosaved and restored")
    page.get_by_role("button", name="발표 전체 메모").click()
    check(page.input_value("#talk-memo") == "발표 전체 메모 테스트", "talk memo autosaved separately")
    page.get_by_role("tab", name="저장한 항목").click()
    page.wait_for_selector(".talk-savedlist")
    check(fact_text[:15] in page.inner_text(".talk-panel"), "saved items visible in the saved tab")
    check(page.locator(".talk-panel .talk-saved .talk-st").count() >= 1, "saved items show evidence status")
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
    toast(page, "저장하지 못했던 노트 1개")
    check(True, "pending note saved after login")
    page.wait_for_selector(".talk-page .talk-thumb")
    page.locator(".talk-thumb").nth(where - 1).click()
    check(page.input_value("#slide-note") == "끊긴 뒤 쓴 노트", "pending note restored on the talk page")
    # 다른 탭에서 다른 계정으로 로그인하면, 이 탭의 노트를 그 계정으로 저장하지 않는다
    talk_url = page.url
    # 같은 브라우저 쿠키로 다른 계정 로그인 (다른 탭에서 로그인한 것과 같다)
    page.evaluate("""() => fetch('/api/login', {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({email: 'host@example.com', password: 'seed-password'})})""")
    page.fill("#slide-note", "탭 전환 뒤 노트")
    toast(page, "다른 계정")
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
    toast(page, "저장하지 못했던 노트 1개")
    check(True, "the original user's kept note is saved after logging back in")
    page.wait_for_selector(".talk-page .talk-thumb")
    page.locator(".talk-thumb").nth(where - 1).click()
    check(page.input_value("#slide-note") == "탭 전환 뒤 노트", "kept note shown for the original user")
    errors.clear()
    page.get_by_role("tab", name="요약").click()
    page.wait_for_timeout(300)
    check("가상 수치" not in page.inner_text(".talk-panel"), "no fictional summary on real talk")
    link_url = f"{C}/talk/{talk_id}/link"
    page.click(".v4-acct")  # 계정 ▾ 메뉴 → 연구 프로필
    page.get_by_role("menuitem", name="연구 프로필").click()
    page.fill("#pf-topic", "다른 연구 주제")
    page.locator(":is(dialog, [role=dialog])").get_by_role("button", name="저장", exact=True).click()
    toast(page, "프로필 저장함")
    check(True, "profile saves")
    page.goto(link_url)
    page.reload()
    page.wait_for_selector(".talk-fact")
    try:
        page.wait_for_selector(".talk-result .talk-notice", timeout=5000)
    except Exception:
        page.screenshot(path=f"{SHOTS}/fail_profile_notice.png", full_page=True)
    notice = page.locator(".talk-result .talk-notice")
    check(notice.count() > 0 and "테스트 프로필" in notice.first.inner_text(), "profile mismatch notice on top of the result")
    # 이미지를 못 읽으면 추출 텍스트로 대신 보여 준다
    page.route("**/api/slides/*/image", lambda route: route.abort())
    page.goto(link_url)
    page.reload()
    page.wait_for_selector(".talk-viewer .talk-slide:not(.talk-slide--img)", timeout=5000)
    check(page.locator(".talk-viewer img").count() == 0, "broken slide image falls back to text")
    page.unroute("**/api/slides/*/image")
    errors.clear()  # 일부러 막은 이미지 요청 오류
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(f"{C}/timetable")
    page.wait_for_selector(".tt-list .tt-row")
    page.screenshot(path=f"{SHOTS}/r3_mobile.png")
    overflow = page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth + 1")
    check(not overflow, "no horizontal overflow at phone width")
    check(not errors, f"no JS errors {errors[:2]}")
    page.close()

    # ================================================================ v4 핵심 흐름 (휴대폰 390, 시연 시계 10:52)
    ctx = b.new_context(viewport={"width": 390, "height": 844}, has_touch=True)
    ctx.add_init_script("try { localStorage.setItem('conflab:tt-legend-seen', '1') } catch (e) {}")  # 표시 설명 자동 펼침 끔
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: m.type == "error" and errors.append(m.text))
    page.goto(f"{C}/?{DEMO}")
    login(page)
    page.wait_for_selector("main.home-page")
    errors.clear()

    # 1) 홈: 다음 내 발표 + 겹침 해결 (이것만 참석 → 되돌리기)
    tt = api_json(page, "GET", f"/api/conferences/{SLUG}")
    talks = [t | {"room": r["code"]} for r in tt["timetable"]["rooms"] for s in r["sessions"] for t in s["talks"]]
    real = next(t for t in talks if t.get("demo_label"))
    other = next(t for t in talks if t["room"] == "101" and t["starts_at"] == real["starts_at"])
    for t in (real, other):
        api_json(page, "PUT", f"/api/schedule/{t['id']}", {"status": "attend"})
    page.reload()
    page.wait_for_selector(".home-nc")
    nc = page.locator(".home-nc").first
    check("다음 내 발표" in nc.inner_text() and page.locator(".home-nc--cf .home-choice").count() == 2,
          "home next-talk card shows the 11:00 conflict with two choices")
    page.screenshot(path=f"{SHOTS}/v1_home_conflict.png")
    page.get_by_role("button", name=f"이것만 참석: {real['title']}").click()
    t_cf = toast(page, "105호만 참석함")
    mine = api_json(page, "GET", f"/api/conferences/{SLUG}/mine")
    st = {s["talk_id"]: s["status"] for s in mine["schedule"]}
    check(st.get(real["id"]) == "attend" and st.get(other["id"]) == "material_only" and page.locator(".home-nc--cf").count() == 0,
          "attend-only keeps 105 and moves 101 to material only")
    check("101호는 자료만 저장" in t_cf.inner_text(), "conflict toast names the room moved to material only")
    t_cf.get_by_role("button", name="되돌리기").click()
    page.wait_for_selector(".home-nc--cf", timeout=5000)
    for _ in range(20):  # 화면은 먼저 바뀌고(낙관적 갱신) 서버 저장은 그 뒤에 끝난다
        mine = api_json(page, "GET", f"/api/conferences/{SLUG}/mine")
        st = {s["talk_id"]: s["status"] for s in mine["schedule"]}
        if st.get(other["id"]) == "attend":
            break
        page.wait_for_timeout(250)
    check(st.get(real["id"]) == "attend" and st.get(other["id"]) == "attend", "undo restores both talks to attend")

    # 2) 시간표: 지난 시간 접기 (D10) · 추천 거르기 (작업자 없음)
    page.goto(f"{C}/timetable")
    page.wait_for_selector(".tt-fold")
    page.wait_for_timeout(500)
    fold = page.locator(".tt-fold")
    check(fold.get_attribute("aria-expanded") == "false" and "지난 시간" in fold.inner_text()
          and page.locator(".tt-slot-h", has_text="10:00–10:20").count() == 0, "past slots folded into one line")
    check(page.evaluate("scrollY") > 0, "timetable opens at the live/next slot")
    fold.click()
    page.wait_for_selector(".tt-slot-h:has-text('10:00–10:20')")
    check(page.locator(".tt-fold").get_attribute("aria-expanded") == "true" and "past=open" in page.url, "fold opens with past=open")
    page.goto(f"{C}/timetable?filter=rec")
    page.wait_for_selector(".tt-rectop")
    recs_txt = page.inner_text(".tt-rectop")
    check("실시간 추천 꺼짐" in recs_txt and page.get_by_role("button", name="추천받기").count() == 0
          and page.locator(".tt-rectop .v4-send").count() == 0, "rec filter without worker: no button, no SendLine")

    # 3) 담기 트레이 → 내 연구에 저장 → 내 연구에 보임 (휴대폰: 트레이가 하단 탭 자리)
    page.goto(f"{C}/talk/{real['id']}/link")
    page.wait_for_selector(".talk-sug")
    sug = page.locator(".talk-sug").first
    shown = sug.inner_text()
    detail = api_json(page, "GET", f"/api/talks/{real['id']}")
    sug_text = next(i["text"] for i in detail["analysis"]["items"] if i["kind"] != "fact" and i["text"][:20] in shown)
    sug.locator(".talk-pick").click()
    page.wait_for_selector(".v4-bbar .talk-tray")
    check("1개 담음" in page.inner_text(".v4-bbar") and page.locator(".v4-bnav").count() == 0, "picking shows the tray instead of the bottom nav")
    page.screenshot(path=f"{SHOTS}/v2_tray.png")
    page.locator(".v4-bbar").get_by_role("button", name="내 연구에 저장").click()
    toast(page, "내 연구에 1개 저장함")
    page.wait_for_selector(".v4-bnav")
    check(page.locator(".talk-sug").first.locator(".talk-saved-in").count() == 1, "picked suggestion shows saved")
    page.locator(".v4-bnav a", has_text="내 연구").click()
    page.wait_for_selector(".res-group")
    res = page.inner_text(".res-saved")
    check(sug_text[:15] in res and fact_text[:15] in res and "AI 제안 · 연구자 검토 필요" in res, "saved items visible in my research")

    # 4) 근거 시트: 열기 → Esc로 닫기 → 연 칩으로 포커스 복귀
    page.goto(f"{C}/talk/{real['id']}/link")
    chip = page.locator(".talk-fact .talk-evchip").first
    chip.scroll_into_view_if_needed()
    chip.click()
    page.wait_for_selector(":is(dialog, [role=dialog]):has-text('사실 1의 근거')")
    check("ev=" in page.url, "evidence sheet opens with ?ev=")
    page.screenshot(path=f"{SHOTS}/v3_evidence_sheet.png")
    page.keyboard.press("Escape")
    page.wait_for_selector(":is(dialog, [role=dialog]):has-text('사실 1의 근거')", state="hidden", timeout=5000)
    page.wait_for_timeout(300)
    check("ev=" not in page.url and page.evaluate("document.activeElement?.classList.contains('talk-evchip')"),
          "evidence sheet closes and focus returns to the chip")
    check(not errors, f"no JS errors in v4 flows {errors[:2]}")
    ctx.close()

    # 5) 320px: 시간표 거르기 막대·머리줄 겹침 없음, 가로 넘침 없음
    ctx = b.new_context(viewport={"width": 320, "height": 700}, has_touch=True)
    ctx.add_init_script("try { localStorage.setItem('conflab:tt-legend-seen', '1') } catch (e) {}")
    page = ctx.new_page()
    page.goto(f"{C}/timetable?{DEMO}")
    login(page)
    page.wait_for_selector(".tt-bar .tt-chips")
    page.wait_for_timeout(500)
    boxes = page.evaluate("""() => [...document.querySelectorAll('.tt-r1 > *, .v4-hdr-l, .v4-hdr-r')]
        .map(e => { const r = e.getBoundingClientRect(); return {x: r.x, y: r.y, width: r.width, height: r.height, c: e.className}; })""")
    pairs = [(a, c) for i, a in enumerate(boxes) for c in boxes[i + 1:] if overlap(a, c)]
    check(not pairs, f"320px: date toggle, legend button and header parts do not overlap {[(a['c'], c['c']) for a, c in pairs][:2]}")
    bar = page.evaluate("""() => [...document.querySelectorAll('.tt-bar, .tt-r1 > *, .tt-filters')]
        .every(e => { const r = e.getBoundingClientRect(); return r.left >= -0.5 && r.right <= innerWidth + 0.5; })""")
    check(bar and not page.evaluate("document.documentElement.scrollWidth > innerWidth"), "320px: filter bar fits, no horizontal overflow")
    # 학회 이름 앞부분은 말줄임될 수 있지만 '(가상)' 접미사(D5)와 알약 '⚠ 11:00 겹침 ›'은 다 보여야 한다
    cut = page.evaluate("""() => [...document.querySelectorAll('.v4-hdr .v4-pill-t')].filter(e => e.scrollWidth > e.clientWidth + 1)
        .map(e => e.textContent)""")
    suffix = page.evaluate("""() => { const s = document.querySelector('.v4-confbtn-name .v4-nw'), b = document.querySelector('.v4-confbtn');
        if (!s || !b) return false; const r = s.getBoundingClientRect(), q = b.getBoundingClientRect();
        return r.width > 0 && r.right <= q.right + 0.5 && r.left >= q.left - 0.5; }""")
    check(not cut and suffix, f"320px: next pill not cut and '(가상)' suffix visible {cut}")
    page.screenshot(path=f"{SHOTS}/v4_320_timetable.png")
    ctx.close()

    # 6) 화면 테마: 기기가 어두운 모드여도 기본은 밝게 · 계정 메뉴에서 어둡게 → 새로고침해도 유지 · 내 연구에서 기기 설정/밝게
    ctx = b.new_context(viewport={"width": 1280, "height": 900}, color_scheme="dark")
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: m.type == "error" and errors.append(m.text))
    lum = """() => { const m = getComputedStyle(document.body).backgroundColor.match(/\\d+/g).map(Number);
        return (0.2126 * m[0] + 0.7152 * m[1] + 0.0722 * m[2]) / 255; }"""
    page.goto(f"{C}/?{DEMO}")
    check(page.evaluate("document.documentElement.dataset.theme") == "light", "theme: login screen is light on a dark-mode device")
    login(page)
    page.wait_for_selector("main.v4-main.home-page")
    errors.clear()  # 로그인 전 /api/me 401은 의도한 것
    check(page.evaluate("document.documentElement.dataset.theme") == "light" and page.evaluate(lum) > 0.8,
          "theme: home is light by default on a dark-mode device")
    page.screenshot(path=f"{SHOTS}/v4_theme_light.png")
    page.click(".v4-acct")
    page.get_by_role("menuitemradio", name="어둡게").click()
    page.wait_for_timeout(300)
    check(page.evaluate("document.documentElement.dataset.theme") == "dark" and page.evaluate(lum) < 0.2,
          "theme: account menu switches to dark")
    page.reload(wait_until="domcontentloaded")
    early = page.evaluate("document.documentElement.dataset.theme")  # index.html 첫 스크립트가 React보다 먼저 맞춤
    page.wait_for_selector("main.v4-main.home-page")
    check(early == "dark" and page.evaluate(lum) < 0.2, "theme: dark choice survives reload (set before React)")
    page.screenshot(path=f"{SHOTS}/v4_theme_dark.png")
    page.click(".v4-acct")
    check(page.get_by_role("menuitemradio", name="어둡게").get_attribute("aria-checked") == "true", "theme: menu marks the current choice")
    page.keyboard.press("Escape")
    page.goto(f"{C}/research?{DEMO}")
    page.wait_for_selector(".res-theme")
    page.locator(".res-theme").get_by_role("radio", name="기기 설정").click()
    page.wait_for_timeout(300)
    check(page.evaluate("document.documentElement.dataset.theme") is None and page.evaluate(lum) < 0.2,
          "theme: '기기 설정' follows the device (dark here)")
    page.locator(".res-theme").get_by_role("radio", name="밝게").click()
    page.wait_for_timeout(300)
    check(page.evaluate("document.documentElement.dataset.theme") == "light" and page.evaluate(lum) > 0.8,
          "theme: research account card switches back to light")
    check(not errors, f"no JS errors in theme flow {errors[:2]}")
    ctx.close()
    b.close()
print(f"{len(fails)} failure(s)")
sys.exit(1 if fails else 0)
