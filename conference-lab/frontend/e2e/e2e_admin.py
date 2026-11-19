"""관리 화면 E2E (localhost, 시드로 새로 만든 시험용 DB). 관리 화면도 v4 화면(Astryx + adm- 클래스)이다.
들어가는 길(로그인 · 학회 목록 · 계정 ▾ 메뉴 · 시간표 · ☆)도 v4 화면을 쓴다. 역할·발표자 계정 고르기는 Astryx Selector(콤보박스 → 옵션).

준비: python -m conflab_db.seed <DB> 로 새 DB를 만들고 CONFLAB_DB=<DB>로 uvicorn을 띄운다 (frontend는 npm run build).
실행: python e2e/e2e_admin.py <DB 경로> <스크린샷 폴더>  (playwright, 설치된 Chrome 사용, 기본 주소 http://127.0.0.1:8765)
DB를 쓰는 테스트라 실행할 때마다 DB를 새로 만든다.
"""
import os
import re
import sqlite3
import sys

from playwright.sync_api import sync_playwright

B = os.environ.get("CONFLAB_BASE", "http://127.0.0.1:8765") + "/app/"
DB, S = sys.argv[1], sys.argv[2].rstrip("/") + "/"
res, errs = [], []
def ok(c, m): res.append(("PASS " if c else "FAIL ") + m)
def q(sql): c = sqlite3.connect(DB); r = c.execute(sql).fetchall(); c.close(); return r
def login(pg, email, pw="seed-password"):
    pg.goto(B + "#/"); pg.wait_for_selector("#email")
    pg.fill("#email", email); pg.fill("#password", pw); pg.click("button[type=submit]")
    pg.wait_for_function("!document.querySelector('#email') && !!document.querySelector('main.v4-main') && !document.querySelector('.v4-center')")
def menu(pg):
    """데스크톱 계정 ▾ 메뉴 항목 (관리 · 로그아웃은 여기 있다)"""
    pg.click(".v4-acct"); pg.get_by_role("menuitem").first.wait_for(); items = pg.get_by_role("menuitem").all_inner_texts()
    pg.keyboard.press("Escape"); pg.wait_for_timeout(300); return items
def pick(pg, box, option):
    """Astryx Selector: 콤보박스를 눌러 열고 옵션을 고른다"""
    box.click(); pg.get_by_role("option", name=option, exact=True).click()
def logout(pg):
    pg.click(".v4-acct"); pg.get_by_role("menuitem", name="로그아웃").click(); pg.wait_for_selector("#email")
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome"); pg = b.new_page(viewport={"width": 1280, "height": 900})
    pg.on("pageerror", lambda e: errs.append(str(e)))
    # 1 참가자: 관리 버튼 없음, 목록
    login(pg, "attendee@example.com")
    pg.goto(B + "#/"); pg.wait_for_selector(".v4-confgrid > *"); ok(pg.locator(".v4-confgrid > *").count() == 1, "목록: 참가자는 학회 1개")
    pg.locator(".v4-confgrid > *").first.click(); pg.wait_for_selector("main.home-page")
    ok("관리" not in menu(pg), "참가자에게 관리 메뉴 없음")
    # 예전 주소 이동
    pg.goto(B + "#/talk/1"); pg.wait_for_timeout(1200); ok("#/c/224479240295/talk/1" in pg.url, f"예전 주소 → 학회 주소 ({pg.url.split('#')[1]})")
    # 2 새 학회
    pg.goto(B + "#/"); pg.get_by_role("button", name="새 학회 만들기").click()
    pg.get_by_label("학회 이름").fill("연구실 세미나")
    pg.get_by_label("시작일").fill("2026-12-01"); pg.get_by_label("종료일").fill("2026-12-02"); pg.get_by_label("장소").fill("공학관 101")
    pg.get_by_role("button", name="만들기", exact=True).click(); pg.wait_for_selector("text=학회 관리")
    m = re.search(r"#/c/([1-9][0-9]{11})/admin/schedule", pg.url); ok(m is not None, "새 학회 → 서버가 만든 12자리 주소의 관리·일정으로 이동")
    NEW = m.group(1) if m else "000000000000"
    ok("관리" in menu(pg), "주최자에게 관리 메뉴")
    # 3 멤버 추가
    pg.get_by_role("link", name="멤버", exact=True).click(); pg.wait_for_selector(".adm-mrow")
    add = pg.get_by_role("form", name="멤버 추가")  # 필수 칸 이름은 "이메일 필수"처럼 끝에 '필수'가 붙는다
    add.get_by_label("이메일").fill("new1@example.com"); add.get_by_label("이름").fill("새발표자")
    pick(pg, pg.get_by_role("combobox", name="역할", exact=True), "발표자"); pg.get_by_role("button", name="추가", exact=True).click()
    pg.wait_for_selector(".adm-pwlist code"); temp = pg.inner_text(".adm-pwlist code"); ok(len(temp) == 12, "새 계정 임시 비밀번호 표시")
    # CSV 오류
    pg.get_by_label("또는 직접 붙여넣기").fill("email,name,role\nc1@example.com,씨1,attendee\nbad,,host\n"); pg.get_by_role("button", name="등록", exact=True).click()
    pg.wait_for_selector("text=아무도 등록하지 않았어요"); ok(q("select count(*) from user where email='c1@example.com'")[0][0] == 0, "CSV 오류 → 아무도 등록 안 됨, 3행 안내")
    pg.screenshot(path=S + "1-members.png", full_page=True)
    # 4 일정
    pg.get_by_role("link", name="일정", exact=True).click(); pg.get_by_role("button", name="+ 호실").click()
    pg.get_by_label("호실 코드").fill("A1"); pg.get_by_label("표시 이름").fill("세미나실 A"); pg.get_by_role("button", name="추가", exact=True).click()
    pg.wait_for_selector("text=세미나실 A"); pg.get_by_role("button", name="+ 세션").click()
    pg.get_by_label("세션 이름").fill("오전 발표"); pg.get_by_label("시작").fill("10:00"); pg.get_by_label("끝").fill("11:00"); pg.get_by_role("button", name="추가", exact=True).click()
    pg.wait_for_selector("text=오전 발표"); pg.get_by_role("button", name="+ 발표").click()
    pg.get_by_label("제목").fill("LLM 서빙 소개"); pick(pg, pg.get_by_role("combobox", name="발표자 계정"), "새발표자 · new1@example.com")
    pg.get_by_role("button", name="추가", exact=True).click(); pg.wait_for_selector("text=LLM 서빙 소개")
    ok(pg.locator("text=발표자 새발표자").count() == 1, "발표 추가 + 발표자 계정 연결")
    # 세션 밖 시간 오류
    pg.get_by_role("button", name="+ 발표").click(); pg.get_by_label("제목").fill("밖"); pg.get_by_label("시작").fill("12:00"); pg.get_by_label("끝").fill("12:20")
    pg.get_by_role("button", name="추가", exact=True).click(); pg.wait_for_selector(":is(dialog, [role=dialog]) [role=alert]"); ok(True, "세션 밖 발표 → 오류 표시"); pg.get_by_role("button", name="취소").click()
    pg.screenshot(path=S + "2-schedule.png", full_page=True)
    pg.get_by_role("link", name="시간표", exact=True).click(); pg.wait_for_selector("a.tt-cell"); ok(pg.locator("a.tt-cell").count() == 1, "참가자 시간표에 새 발표")
    # 5 참가 코드
    pg.goto(B + f"#/c/{NEW}/admin/info"); pg.get_by_role("button", name="코드 만들기").click(); pg.wait_for_selector(".adm-joincode")
    code = pg.inner_text(".adm-joincode"); pg.screenshot(path=S + "3-info.png", full_page=True); logout(pg)
    login(pg, "host@example.com"); pg.goto(B + f"#/c/{NEW}/"); pg.wait_for_selector("text=없거나 들어갈 수 없는 학회")
    ok(pg.locator("text=연구실 세미나").count() == 0, "멤버 아님 → 없는 주소와 같은 안내 (학회 이름 안 보임)")
    pg.goto(B + "#/?join=1"); pg.get_by_label("참가 코드로 입장").fill(code); pg.get_by_role("button", name="입장", exact=True).click()
    pg.wait_for_function(f"location.hash.startsWith('#/c/{NEW}/')"); pg.wait_for_selector("main.v4-main")  # 프로필이 없으면 프로필 입력 화면
    ok(NEW in pg.url and "관리" not in menu(pg), "참가 코드 입장 → 참가자(관리 없음)")
    pg.goto(B + f"#/c/{NEW}/timetable?view=list"); pg.wait_for_selector(".tt-row .v4-star")
    pg.locator(".tt-row .v4-star").click(); pg.wait_for_selector(".astryx-toast:has-text('내 일정에 추가함')"); logout(pg)
    # 6 새 계정 로그인
    login(pg, "new1@example.com", temp); pg.goto(B + "#/"); pg.wait_for_selector(".v4-confgrid > *")
    ok(pg.locator(".v4-confgrid > *", has_text="발표자").count() == 1, "임시 비밀번호 로그인 → 발표자 역할"); logout(pg)
    # 7 삭제 미리 보기
    login(pg, "attendee@example.com"); pg.goto(B + f"#/c/{NEW}/admin/schedule"); pg.wait_for_selector("text=LLM 서빙 소개")
    pg.get_by_role("button", name="LLM 서빙 소개 삭제").click(); pg.wait_for_selector("text=참가자 일정 1건")
    ok(True, "삭제 미리 보기: 참가자 일정 1건"); pg.screenshot(path=S + "4-delete.png")
    pg.get_by_role("button", name="삭제", exact=True).click(); pg.wait_for_timeout(800); ok(q("select count(*) from talk where title='LLM 서빙 소개'")[0][0] == 0, "발표 삭제")
    # 8 마지막 주최자
    pg.goto(B + f"#/c/{NEW}/admin/members"); pg.wait_for_selector(".adm-mrow")
    row = pg.locator(".adm-mrow", has_text="attendee@example.com"); pick(pg, row.get_by_role("combobox"), "참가자"); pg.wait_for_selector("text=주최자가 한 명뿐")
    ok(q(f"select role from conference_member m join conference c on c.id=m.conference_id join user u on u.id=m.user_id where c.slug='{NEW}' and u.email='attendee@example.com'")[0][0] == "organizer", "마지막 주최자 보호")
    # 9 모바일
    pg.set_viewport_size({"width": 390, "height": 844}); pg.reload(); pg.wait_for_selector(".adm-mrow"); pg.wait_for_timeout(400)
    w = pg.evaluate("document.documentElement.scrollWidth"); ok(w <= 390, f"모바일 멤버 화면 넘침 없음 ({w})"); pg.screenshot(path=S + "5-mobile-members.png", full_page=True)
    pg.goto(B + f"#/c/{NEW}/admin/schedule"); pg.wait_for_selector("text=세미나실 A"); pg.wait_for_timeout(300)
    w = pg.evaluate("document.documentElement.scrollWidth"); ok(w <= 390, f"모바일 일정 화면 넘침 없음 ({w})"); pg.screenshot(path=S + "6-mobile-schedule.png", full_page=True)
    ok(not errs, f"JS 에러 없음 {errs}")
    b.close()
print("\n".join(res))
sys.exit(1 if any(r.startswith("FAIL") for r in res) else 0)
