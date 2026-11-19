"""Real public talk demo: import a pack, label it, serve images safely, return the prepared result."""
import json
import unicodedata

import pytest
from fastapi.testclient import TestClient

from conflab_api import app as api
from conflab_api import real_demo
from conflab_db import demo, open_db, seed
from conflab_db.errors import ValidationError

SLUG = "acl2026-fictional"
LABEL = "실제 공개 발표자료 · 실제 파이프라인 결과"


def make_pack(img_dir):
    img_dir.mkdir(parents=True, exist_ok=True)
    slides = []
    for page in (1, 2, 3):
        png = img_dir / f"s{page:03d}.png"
        png.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes([page]))
        slides.append({"page_no": page, "image_path": str(png), "extraction_failed": page == 3,
                       "parts": [] if page == 3 else [{"source": "text_layer", "text": f"Slide {page} reduces TTFT by 3.11x"}]})
    slides[1]["parts"].append({"source": "ocr", "text": "chart: 40% less memory"})
    return {
        "label": LABEL,
        "talk": {"title": "CacheSlide (real)", "subtitle": "USENIX FAST '26", "abstract": "An abstract.",
                 "speaker_name": "USENIX FAST '26 공개 발표자료", "source_url": "https://example.org/x.pdf", "sha256": "a" * 64},
        "slides": slides,
        "analysis": {"model_id": "gemini-3.8-flash", "gen_mode": "b", "profile_id": "p00", "items": [
            {"kind": "fact", "text": "TTFT가 3.11배 줄었다", "evidence_status": "verified",
             "evidence": [{"page_no": 2, "quote": "reduces TTFT by 3.11x"}]},
            {"kind": "fact", "text": "실패 슬라이드만 인용", "evidence_status": "verified",
             "evidence": [{"page_no": 3, "quote": "nothing"}]},
            {"kind": "fact", "text": "근거 부족 사실", "evidence_status": "insufficient",
             "evidence": [{"page_no": 1, "quote": "Slide 1 reduces"}]},
            {"kind": "idea", "text": "skill schema 앞부분 고정", "pages": [1, 2, 3, 2]},
            {"kind": "follow_up", "text": "작은 실험", "pages": []},
        ]},
    }


@pytest.fixture
def seeded(tmp_path, monkeypatch):
    path = tmp_path / "conflab.db"
    conn = open_db(path)
    with conn:
        seed.seed(conn)
    conn.close()
    monkeypatch.setattr(api, "DB_PATH", str(path))
    root = tmp_path / "extracted"
    monkeypatch.setattr(api, "IMAGE_ROOT", root.resolve())
    pack_path = tmp_path / "pack.json"
    pack_path.write_text(json.dumps(make_pack(root / "deck" / "pages"), ensure_ascii=False), encoding="utf-8")
    return path, pack_path, root


def client(email="attendee@example.com"):
    c = TestClient(api.app)
    assert c.post("/api/login", json={"email": email, "password": seed.PASSWORD}).status_code == 200
    return c


def demo_talk(c):
    rooms = c.get(f"/api/conferences/{SLUG}").json()["timetable"]["rooms"]
    return next(t for r in rooms for s in r["sessions"] for t in s["talks"] if t.get("demo_label"))


def test_import_cli_labels_talk_and_is_repeatable(seeded):
    path, pack_path, _ = seeded
    assert real_demo.main([str(path), str(pack_path)]) == 0
    assert real_demo.main([str(path), str(pack_path)]) == 0  # 다시 넣으면 바꿔 넣는다
    c = client()
    t = demo_talk(c)
    assert t["demo_label"] == LABEL and t["title"] == "CacheSlide (real)" and t["ai_allowed"]
    rooms = c.get(f"/api/conferences/{SLUG}").json()["timetable"]["rooms"]
    assert sum(1 for r in rooms for s in r["sessions"] for x in s["talks"] if x.get("demo_label")) == 1
    detail = c.get(f"/api/talks/{t['id']}").json()
    assert detail["talk"]["demo_label"] == LABEL and len(detail["slides"]) == 3
    assert detail["slides"][2]["failed"] and "40% less memory" in detail["slides"][1]["text"]


def test_prepared_result_goes_through_the_gate(seeded):
    path, pack_path, _ = seeded
    real_demo.main([str(path), str(pack_path)])
    c = client()
    t = demo_talk(c)
    a = c.post(f"/api/talks/{t['id']}/analysis", json={"include_notes": True}).json()
    assert a["model_id"] == "gemini-3.8-flash" and a["included_notes"] is False  # 노트를 쓰지 않은 결과다
    facts = [i for i in a["items"] if i["kind"] == "fact"]
    # 추출 실패 슬라이드만 인용한 fact는 빠진다
    assert [(f["text"], f["evidence_status"], f["pages"]) for f in facts] == [
        ("TTFT가 3.11배 줄었다", "verified", [2]), ("근거 부족 사실", "insufficient", [1])]
    idea = next(i for i in a["items"] if i["kind"] == "idea")
    assert idea["pages"] == [1, 2] and idea["evidence_status"] == "unverified"
    # 가상 발표는 그대로 목업 예시
    rooms = c.get(f"/api/conferences/{SLUG}").json()["timetable"]["rooms"]
    fictional = next(x for r in rooms for s in r["sessions"] for x in s["talks"] if not x.get("demo_label") and x["ai_allowed"] and not x["no_material"])
    assert c.post(f"/api/talks/{fictional['id']}/analysis", json={}).json()["model_id"] == "mock-fixture"


def test_gate_refuses_when_ai_not_allowed(seeded):
    path, pack_path, _ = seeded
    real_demo.main([str(path), str(pack_path)])
    conn = open_db(path)
    with conn:
        conn.execute("UPDATE material SET ai_processing = 'not_allowed' WHERE file_path = 'https://example.org/x.pdf'")
    conn.close()
    c = client()
    r = c.post(f"/api/talks/{demo_talk(c)['id']}/analysis", json={})
    assert r.status_code == 409 and "허용하지 않음" in r.json()["detail"]
    assert demo_talk(c)["ai_reason"] == "ai_not_allowed"


def test_slide_image_permission_and_path_guard(seeded):
    path, pack_path, root = seeded
    real_demo.main([str(path), str(pack_path)])
    c = client()
    t = demo_talk(c)
    slides = c.get(f"/api/talks/{t['id']}").json()["slides"]
    r = c.get(slides[0]["image_url"])
    assert r.status_code == 200 and r.headers["content-type"] == "image/png" and r.content.startswith(b"\x89PNG")
    assert TestClient(api.app).get(slides[0]["image_url"]).status_code == 401  # 로그인 필요
    conn = open_db(path)
    with conn:  # 허용 폴더 밖 경로는 내보내지 않는다
        conn.execute("UPDATE slide SET image_path = ? WHERE id = ?", (str(root.parent / "pack.json"), slides[0]["id"]))
    conn.close()
    assert c.get(slides[0]["image_url"]).status_code == 404
    assert c.get("/api/slides/999999/image").status_code == 404


def test_pack_validation(conn):
    with pytest.raises(ValidationError):
        demo._validate({"label": "x"})
    bad = {"label": "x", "talk": {}, "slides": [{"page_no": 2}], "analysis": {"gen_mode": "b"}}
    with pytest.raises(ValidationError):
        demo._validate(bad)


def test_profile_mismatch_is_disclosed(seeded, tmp_path):
    path, pack_path, _ = seeded
    pack = json.loads(pack_path.read_text(encoding="utf-8"))
    pack["analysis"]["profile"] = dict(seed.PROFILE)
    pack_path.write_text(json.dumps(pack, ensure_ascii=False), encoding="utf-8")
    real_demo.main([str(path), str(pack_path)])
    c = client()
    t = demo_talk(c)
    same = c.post(f"/api/talks/{t['id']}/analysis", json={}).json()
    assert same["notice"] is None and not any("테스트 프로필" in i["text"] for i in same["items"])
    c.put("/api/profile", json={"topic": "다른 주제", "problem": "다른 문제", "keywords": ["x"]})
    other = c.post(f"/api/talks/{t['id']}/analysis", json={}).json()
    assert "테스트 프로필" in other["notice"]  # 항목이 아니라 따로 (화면 맨 위에 보여 준다)
    assert not any("테스트 프로필" in i["text"] for i in other["items"])
    assert "테스트 프로필" in c.get(f"/api/talks/{t['id']}").json()["analysis"]["notice"]


def test_demo_summary_shown_only_through_gate(seeded):
    path, pack_path, _ = seeded
    pack = json.loads(pack_path.read_text(encoding="utf-8"))
    pack["analysis"]["summary"] = {"note": "자료와 초록만 근거", "model_id": "gemini-3.8-flash",
                                   "sentences": [{"text": "요약 문장", "evidence_status": "verified", "pages": [2]}]}
    pack_path.write_text(json.dumps(pack, ensure_ascii=False), encoding="utf-8")
    real_demo.main([str(path), str(pack_path)])
    c = client()
    t = demo_talk(c)
    assert c.get(f"/api/talks/{t['id']}").json()["summary"]["sentences"][0]["text"] == "요약 문장"
    conn = open_db(path)
    with conn:
        conn.execute("UPDATE material SET ai_processing = 'not_allowed' WHERE file_path = 'https://example.org/x.pdf'")
    conn.close()
    assert c.get(f"/api/talks/{t['id']}").json()["summary"] is None


def test_partial_evidence_is_downgraded_and_log_matches(seeded):
    path, pack_path, _ = seeded
    pack = json.loads(pack_path.read_text(encoding="utf-8"))
    pack["analysis"]["items"].insert(0, {"kind": "fact", "text": "두 페이지 근거", "evidence_status": "verified",
                                         "evidence": [{"page_no": 2, "quote": "reduces TTFT by 3.11x"},
                                                      {"page_no": 3, "quote": "failed page"}]})
    pack_path.write_text(json.dumps(pack, ensure_ascii=False), encoding="utf-8")
    real_demo.main([str(path), str(pack_path)])
    c = client()
    t = demo_talk(c)
    a = c.post(f"/api/talks/{t['id']}/analysis", json={"include_notes": True}).json()
    first = next(i for i in a["items"] if i["text"] == "두 페이지 근거")
    assert first["evidence_status"] == "insufficient" and first["pages"] == [2]  # 근거 일부가 빠지면 확인되지 않은 것
    conn = open_db(path)
    ev = conn.execute("SELECT payload FROM event_log WHERE event = 'analysis_run' ORDER BY id DESC LIMIT 1").fetchone()
    conn.close()
    assert json.loads(ev["payload"])["included_notes"] is False  # 실제로 저장된 값


def test_image_root_matches_across_unicode_normalization(tmp_path, monkeypatch):
    """macOS가 NFD로 돌려준 한글 경로(묶음의 image_path)도 NFC로 적은 CONFLAB_IMAGE_ROOT 아래로 본다."""
    nfd = tmp_path / unicodedata.normalize("NFD", "졸프") / "extracted"
    png = nfd / "deck" / "s001.png"
    png.parent.mkdir(parents=True)
    png.write_bytes(b"\x89PNG\r\n\x1a\n")
    monkeypatch.setattr(api, "IMAGE_ROOT", (tmp_path / unicodedata.normalize("NFC", "졸프") / "extracted").resolve())
    assert api._image_file(str(png)) is not None
    monkeypatch.setattr(api, "IMAGE_ROOT", (tmp_path / "other").resolve())
    assert api._image_file(str(png)) is None


def test_image_url_only_when_file_exists(seeded):
    """다른 컴퓨터에서 만든 묶음처럼 이미지 파일이 없으면 image_url을 주지 않는다 (화면은 텍스트로 대신)."""
    path, pack_path, root = seeded
    real_demo.main([str(path), str(pack_path)])
    (root / "deck" / "pages" / "s001.png").unlink()
    c = client()
    slides = c.get(f"/api/talks/{demo_talk(c)['id']}").json()["slides"]
    assert slides[0]["image_url"] is None and slides[1]["image_url"]


def test_saved_items_keep_evidence_status(seeded):
    path, pack_path, _ = seeded
    real_demo.main([str(path), str(pack_path)])
    c = client()
    t = demo_talk(c)
    a = c.post(f"/api/talks/{t['id']}/analysis", json={}).json()
    for i in a["items"]:
        assert c.post(f"/api/analysis-items/{i['id']}/save").status_code == 200
    saved = c.get(f"/api/talks/{t['id']}").json()["saved_items"]
    assert {i["evidence_status"] for i in saved} >= {"verified", "insufficient", "unverified"}


def test_note_save_checks_user_and_staleness(seeded):
    """다른 탭에서 계정이 바뀌었거나, 보관했던 노트보다 서버 노트가 더 새로우면 덮지 않는다."""
    path, pack_path, _ = seeded
    real_demo.main([str(path), str(pack_path)])
    c = client()
    t = demo_talk(c)
    me = c.get("/api/me").json()
    url = f"/api/talks/{t['id']}/notes"
    assert c.put(url, json={"body": "memo", "expect_user_id": me["id"] + 1}).status_code == 409
    assert c.put(url, json={"body": "memo", "expect_user_id": me["id"]}).status_code == 200
    assert c.put(url, json={"body": "old draft", "written_at": "2000-01-01T00:00:00.000Z"}).status_code == 409
    assert c.get(f"/api/talks/{t['id']}").json()["memo"] == "memo"
    assert c.put(url, json={"body": "new draft", "written_at": "2999-01-01T00:00:00.000Z"}).status_code == 200
    assert c.put(f"/api/talks/{t['id']}/notes", json={"body": "first", "slide_id": None,
                                                     "written_at": "2000-01-01T00:00:00Z"}).status_code == 409
