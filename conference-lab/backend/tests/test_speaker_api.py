"""Speaker API: my talks and PDF upload (speaker.py)."""
import pymupdf
import pytest
from fastapi.testclient import TestClient

from conflab_api import app as api, speaker
from conflab_db import auth, conference, material, open_db, personal, seed

SLUG = "224479240295"


@pytest.fixture
def world(tmp_path, monkeypatch):
    path = tmp_path / "conflab.db"
    conn = open_db(path)
    with conn:
        out = seed.seed(conn)
        sp = auth.register(conn, "speaker@example.com", "발표자", seed.PASSWORD)["id"]
        org = out["users"]["organizer"]
        auth.add_member(conn, org, out["conference_id"], sp, "speaker")
        talk = out["talks"]["101-a2"]
        conference.add_speaker(conn, org, talk, sp)
    conn.close()
    monkeypatch.setattr(api, "DB_PATH", str(path))
    monkeypatch.setenv("CONFLAB_UPLOAD_ROOT", str(tmp_path / "uploads"))
    return {"talk": talk, "other_talk": out["talks"]["101-a3"], "db": path}


def client(email):
    c = TestClient(api.app)
    assert c.post("/api/login", json={"email": email, "password": seed.PASSWORD}).status_code == 200
    return c


def pdf_bytes(pages=("첫 쪽 텍스트 Hello", "")) -> bytes:
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        if text:
            page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def upload(c, talk, data, **form):
    return c.post(f"/api/talks/{talk}/materials", files={"file": ("deck.pdf", data, "application/pdf")}, data=form)


def test_my_talks_lists_only_own_talks(world):
    rows = client("speaker@example.com").get(f"/api/conferences/{SLUG}/my-talks").json()
    assert [r["id"] for r in rows] == [world["talk"]]
    assert client("attendee@example.com").get(f"/api/conferences/{SLUG}/my-talks").json() == []


def test_upload_splits_pages_with_defaults(world):
    c = client("speaker@example.com")
    r = upload(c, world["talk"], pdf_bytes())
    assert r.status_code == 200
    m = r.json()
    assert (m["visibility"], m["ai_processing"]) == ("attendees_only", "allowed")
    # TestClient는 응답 전에 뒤 작업(쪽 나누기)까지 끝낸다
    mat = [x for x in c.get(f"/api/conferences/{SLUG}/my-talks").json()[0]["materials"] if x["id"] == m["id"]][0]
    assert (mat["status"], mat["pages"], mat["failed_pages"]) == ("ready", 2, 1)  # 텍스트 없는 쪽은 추출 실패로 표시
    conn = open_db(world["db"])
    slides = conn.execute("SELECT id, extraction_failed FROM slide WHERE material_id = ? ORDER BY page_no", (m["id"],)).fetchall()
    text = conn.execute("SELECT tier, text FROM slide_part WHERE slide_id = ?", (slides[0]["id"],)).fetchone()
    conn.close()
    assert text["tier"] == "T1" and "Hello" in text["text"]
    img = client("attendee@example.com").get(f"/api/slides/{slides[0]['id']}/image")
    assert img.status_code == 200 and img.headers["content-type"] == "image/png"


def test_upload_rules(world, monkeypatch):
    c = client("speaker@example.com")
    assert upload(c, world["talk"], b"hello, not a pdf").status_code == 422
    assert upload(c, world["talk"], b"%PDF-1.7 broken").status_code == 422
    assert upload(c, world["talk"], pdf_bytes(), visibility="everyone").status_code == 422
    assert upload(c, world["other_talk"], pdf_bytes()).status_code == 403  # 남의 발표
    assert upload(client("attendee@example.com"), world["talk"], pdf_bytes()).status_code == 403
    monkeypatch.setattr(speaker, "MAX_BYTES", 100)
    assert upload(c, world["talk"], pdf_bytes()).status_code == 413


def test_outsider_gets_404(world):
    conn = open_db(world["db"])
    with conn:
        auth.register(conn, "outsider@example.com", "외부인", seed.PASSWORD)
    conn.close()
    c = client("outsider@example.com")
    assert upload(c, world["talk"], pdf_bytes()).status_code == 404
    assert c.get(f"/api/conferences/{SLUG}/my-talks").status_code == 404


def test_policy_change(world):
    c = client("speaker@example.com")
    mid = upload(c, world["talk"], pdf_bytes()).json()["id"]
    r = c.put(f"/api/materials/{mid}", json={"visibility": "private", "ai_processing": "not_allowed"})
    assert r.status_code == 200 and (r.json()["visibility"], r.json()["ai_processing"]) == ("private", "not_allowed")
    assert client("attendee@example.com").put(f"/api/materials/{mid}", json={"visibility": "public"}).status_code == 403


def test_new_upload_is_shown_and_used_without_deleting_old_notes(world):
    c = client("speaker@example.com")
    first = upload(c, world["talk"], pdf_bytes(("Original deck",))).json()["id"]
    attendee = client("attendee@example.com")
    old_slide = attendee.get(f"/api/talks/{world['talk']}").json()["slides"][0]["id"]
    conn = open_db(world["db"])
    uid = conn.execute("SELECT id FROM user WHERE email = 'attendee@example.com'").fetchone()["id"]
    with conn:
        personal.upsert_note(conn, uid, world["talk"], "Original note", slide_id=old_slide)
    latest = upload(c, world["talk"], pdf_bytes(("Updated deck",))).json()["id"]
    detail = attendee.get(f"/api/talks/{world['talk']}").json()
    assert len(detail["slides"]) == 1 and "Updated deck" in detail["slides"][0]["text"]
    assert detail["notes"] == {}  # old page 1 notes must not attach to new page 1
    assert material.ai_usable_material(conn, world["talk"], viewer_id=uid)["material"]["id"] == latest
    assert conn.execute("SELECT body FROM note WHERE slide_id = ?", (old_slide,)).fetchone()["body"] == "Original note"
    assert material.get_material(conn, first)["status"] == "ready"
    conn.close()
