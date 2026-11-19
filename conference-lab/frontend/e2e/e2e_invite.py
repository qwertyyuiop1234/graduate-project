"""Invitation UI without SMTP credentials; never sends real email. Build first.
Run with a Python environment containing playwright. Uses installed Chrome.
"""
import os
from pathlib import Path
import subprocess
import tempfile
import time
import urllib.request

from playwright.sync_api import sync_playwright

LAB = Path(__file__).resolve().parents[2]
BACKEND = LAB / "backend"
PYTHON = BACKEND / ".venv.nosync/bin/python"
PORT = 8768
BASE = f"http://127.0.0.1:{PORT}"
with tempfile.TemporaryDirectory(prefix="conflab-invite-e2e-") as folder:
    db = Path(folder) / "test.db"
    subprocess.run([PYTHON, "-m", "conflab_db.seed", db], cwd=BACKEND, check=True, capture_output=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith("CONFLAB_SMTP_")}
    env.update(CONFLAB_DB=str(db), CONFLAB_PUBLIC_URL=BASE)
    proc = subprocess.Popen([PYTHON, "-m", "uvicorn", "conflab_api.app:app", "--port", str(PORT)],
                            cwd=BACKEND, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                urllib.request.urlopen(BASE + "/app/")
                break
            except OSError:
                time.sleep(.2)
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            page = browser.new_page(viewport={"width": 390, "height": 844})
            errors = []
            page.on("pageerror", lambda err: errors.append(str(err)))
            page.goto(BASE + "/app/#/c/acl2026-fictional/admin/members")
            page.fill("#email", "organizer@example.com")
            page.fill("#password", "seed-password")
            page.click("button[type=submit]")
            page.wait_for_selector(".addform")
            form = page.locator(".addform").first
            assert form.get_by_label("초대 메일 보내기").is_checked()
            form.get_by_label("이메일", exact=True).fill("invited@example.com")
            form.get_by_label("이름", exact=True).fill("초대테스트")
            form.get_by_role("button", name="추가", exact=True).click()
            notice = page.locator(".info[role=status]")
            notice.wait_for()
            assert "메일 설정이 없어" in notice.inner_text()
            old = notice.locator("code").inner_text()
            assert old
            page.get_by_role("button", name="확인했어요").click()
            row = page.locator(".mrow", has_text="invited@example.com")
            row.get_by_role("button", name="초대 메일 다시 보내기").click()
            assert not page.get_by_label("임시 비밀번호도 새로 발급").is_checked()
            page.get_by_label("임시 비밀번호도 새로 발급").check()
            page.get_by_role("button", name="보내기", exact=True).click()
            notice.wait_for()
            new = notice.locator("code").inner_text()
            assert new != old
            assert page.request.post(BASE+'/api/login', data={'email':'invited@example.com','password':new}).status == 200
            assert page.request.post(BASE+'/api/login', data={'email':'invited@example.com','password':old}).status == 401
            assert not page.evaluate("document.documentElement.scrollWidth > window.innerWidth + 1")
            assert not errors, errors
            browser.close()
            print("PASS invitation default checkbox, missing SMTP result, explicit reissue, login, mobile width, no JS errors")
    finally:
        proc.terminate()
        proc.wait(timeout=10)
