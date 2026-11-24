"""Organizer admin API against a freshly seeded fictional conference."""
import re

import pytest
from fastapi.testclient import TestClient

from conflab_api import app as api
from conflab_db import open_db, seed

SLUG = "224479240295"
BASE = f"/api/admin/{SLUG}"


@pytest.fixture
def seeded(tmp_path, monkeypatch):
    path = tmp_path / "conflab.db"
    conn = open_db(path)
    with conn:
        out = seed.seed(conn)
    conn.close()
    monkeypatch.setattr(api, "DB_PATH", str(path))
    return out


def client(email="organizer@example.com", password=seed.PASSWORD):
    c = TestClient(api.app)
    if email:
        assert c.post("/api/login", json={"email": email, "password": password}).status_code == 200
    return c


ADMIN_GETS = [BASE, f"{BASE}/members", f"{BASE}/schedule"]


@pytest.mark.parametrize("path", ADMIN_GETS)
def test_admin_needs_login_and_organizer(seeded, path):
    assert client(None).get(path).status_code == 401
    assert client("attendee@example.com").get(path).status_code == 403
    assert client("host@example.com").get(path).status_code == 403
    assert client().get(path).status_code == 200


def test_writes_refused_for_attendee(seeded):
    c = client("attendee@example.com")
    assert c.post(f"{BASE}/members", json={"email": "z@example.com", "name": "z", "role": "attendee"}).status_code == 403
    assert c.post(f"{BASE}/rooms", json={"code": "999"}).status_code == 403
    assert c.post(f"{BASE}/join-code").status_code == 403


def test_my_conferences_create_and_switch(seeded):
    c = client("attendee@example.com")
    assert [(x["slug"], x["roles"]) for x in c.get("/api/conferences").json()] == [(SLUG, ["attendee"])]
    # 주소는 서버가 12자리 숫자로 발급한다. 화면이 보낸 slug는 무시한다
    r = c.post("/api/conferences", json={"slug": "lab-seminar", "name": "연구실 세미나", "start_date": "2026-12-01",
                                         "end_date": "2026-12-02", "venue": "공학관"})
    assert r.status_code == 200
    new = r.json()["slug"]
    assert re.fullmatch(r"[1-9][0-9]{11}", new)
    assert {x["slug"]: x["roles"] for x in c.get("/api/conferences").json()}[new] == ["organizer"]
    assert c.get(f"/api/admin/{new}").status_code == 200
    assert c.get(f"/api/conferences/{new}").json()["timetable"]["rooms"] == []
    assert c.get("/api/conferences/lab-seminar").status_code == 404
    other = c.post("/api/conferences", json={"name": "x", "start_date": "2026-12-01", "end_date": "2026-12-01"}).json()["slug"]
    assert other != new
    # 다른 학회 주최자는 이 학회를 관리할 수 없다
    assert c.get(BASE).status_code == 403


def test_members_add_role_remove(seeded):
    c = client()
    r = c.post(f"{BASE}/members", json={"email": "new@example.com", "name": "새 발표자", "role": "speaker"}).json()
    assert r["created"] and r["temp_password"]
    assert client("new@example.com", r["temp_password"]).get("/api/me").status_code == 200
    rows = {m["email"]: m for m in c.get(f"{BASE}/members").json()}
    assert rows["new@example.com"]["role"] == "speaker" and rows["host@example.com"]["role"] == "host"
    uid = r["user"]["id"]
    assert c.put(f"{BASE}/members/{uid}", json={"role": "organizer"}).status_code == 200
    assert c.put(f"{BASE}/members/{uid}", json={"role": "host"}).status_code == 422
    assert c.post(f"{BASE}/members", json={"email": "new@example.com", "name": "x", "role": "attendee"}).status_code == 409
    me = c.get("/api/me").json()["id"]
    assert c.delete(f"{BASE}/members/{uid}").status_code == 200
    assert c.delete(f"{BASE}/members/{me}").status_code == 409  # 마지막 주최자
    assert c.delete(f"{BASE}/members/{uid}").status_code == 404


def test_csv_import(seeded):
    c = client()
    ok = c.post(f"{BASE}/members/csv", json={"text": "email,name,role\nc1@example.com,씨1,attendee\nc2@example.com,씨2,speaker\n"})
    assert ok.status_code == 200 and [r["created"] for r in ok.json()] == [True, True]
    bad = c.post(f"{BASE}/members/csv", json={"text": "email,name,role\nc3@example.com,씨3,attendee\nc1@example.com,씨1,attendee\n"})
    assert bad.status_code == 422 and "3행" in bad.json()["detail"]
    emails = {m["email"] for m in c.get(f"{BASE}/members").json()}
    assert "c3@example.com" not in emails


def test_join_code(seeded):
    c = client()
    code = c.post(f"{BASE}/join-code").json()["join_code"]
    assert c.get(BASE).json()["join_code"] == code
    outsider = client("attendee@example.com")
    other = outsider.post("/api/conferences", json={"name": "다른 학회", "start_date": "2026-12-01",
                                                    "end_date": "2026-12-01"}).json()["slug"]
    other_code = outsider.post(f"/api/admin/{other}/join-code").json()["join_code"]
    host = client("host@example.com")
    assert host.post("/api/conferences/join", json={"code": other_code}).json()["slug"] == other
    assert host.post("/api/conferences/join", json={"code": "WRONG123"}).status_code == 404
    assert c.delete(f"{BASE}/join-code").json()["join_code"] is None
    assert host.post("/api/conferences/join", json={"code": code}).status_code == 404


def test_schedule_crud_and_delete_preview(seeded):
    c = client()
    room = c.post(f"{BASE}/rooms", json={"code": "201", "name": "201호", "track": "신규"}).json()
    assert c.post(f"{BASE}/rooms", json={"code": "201"}).status_code == 409
    assert c.post(f"{BASE}/rooms", json={"name": "코드 없음"}).status_code == 422
    sess = c.post(f"{BASE}/sessions", json={"room_id": room["id"], "name": "특별 세션",
                                            "starts_at": "2026-10-16T10:00", "ends_at": "2026-10-16T11:00"}).json()
    assert c.post(f"{BASE}/sessions", json={"room_id": room["id"], "name": "기간 밖",
                                            "starts_at": "2026-12-01T10:00", "ends_at": "2026-12-01T11:00"}).status_code == 422
    speaker = c.post(f"{BASE}/members", json={"email": "sp@example.com", "name": "발표자", "role": "speaker"}).json()
    talk = c.post(f"{BASE}/talks", json={"session_id": sess["id"], "title": "새 발표", "starts_at": "2026-10-16T10:00",
                                         "ends_at": "2026-10-16T10:20", "speaker_user_id": speaker["user"]["id"]}).json()
    assert c.post(f"{BASE}/talks", json={"session_id": sess["id"], "title": "세션 밖", "starts_at": "2026-10-16T12:00",
                                         "ends_at": "2026-10-16T12:20"}).status_code == 422
    sched = c.get(f"{BASE}/schedule").json()
    t = next(t for r in sched["rooms"] for s in r["sessions"] for t in s["talks"] if t["id"] == talk["id"])
    assert t["speaker_user_id"] == speaker["user"]["id"]
    assert c.put(f"{BASE}/talks/{talk['id']}", json={"title": "고친 발표", "speaker_user_id": None}).status_code == 200
    assert c.put(f"{BASE}/sessions/{sess['id']}", json={"name": "고친 세션"}).json()["name"] == "고친 세션"
    ev = c.post(f"{BASE}/events", json={"name": "네트워킹", "starts_at": "2026-10-16T17:00", "ends_at": "2026-10-16T18:00"}).json()
    assert c.put(f"{BASE}/events/{ev['id']}", json={"place": "로비"}).json()["place"] == "로비"

    att = client("attendee@example.com")
    att.put(f"/api/schedule/{talk['id']}", json={"status": "attend"})
    preview = c.get(f"{BASE}/rooms/{room['id']}/delete-preview").json()
    assert preview == {"sessions": 1, "talks": 1, "materials": 0, "schedule_items": 1, "notes": 0, "analyses": 0}
    assert c.get(f"{BASE}/users/1/delete-preview").status_code == 404
    assert c.delete(f"{BASE}/events/{ev['id']}").status_code == 200
    assert c.delete(f"{BASE}/rooms/{room['id']}").status_code == 200
    assert c.get(f"{BASE}/talks/{talk['id']}/delete-preview").status_code == 404


def test_ids_from_another_conference_are_404(seeded):
    att = client("attendee@example.com")
    mine = att.post("/api/conferences", json={"name": "내 학회", "start_date": "2026-10-15",
                                              "end_date": "2026-10-16"}).json()["slug"]
    acl_talk = seeded["talks"]["101-a1"]
    assert att.put(f"/api/admin/{mine}/talks/{acl_talk}", json={"title": "탈취"}).status_code == 404
    assert att.delete(f"/api/admin/{mine}/talks/{acl_talk}").status_code == 404
    assert att.get(f"/api/admin/{mine}/talks/{acl_talk}/delete-preview").status_code == 404


def test_outsider_sees_404_not_403(seeded):
    """멤버가 아니면 학회·관리 화면·발표가 있는지도 알리지 않는다 (없는 주소와 같은 404)."""
    c = client("attendee@example.com")
    other = c.post("/api/conferences", json={"name": "다른 학회", "start_date": "2026-12-01", "end_date": "2026-12-01"}).json()["slug"]
    org = client()
    assert org.get(f"/api/conferences/{other}").status_code == 404
    assert org.get(f"/api/admin/{other}").status_code == 404
    assert org.get(f"/api/admin/{other}/members").status_code == 404


def test_join_code_attempts_are_limited(seeded):
    c = client("attendee@example.com")
    for _ in range(10):
        assert c.post("/api/conferences/join", json={"code": "ZZZZZZZZ"}).status_code == 404
    assert c.post("/api/conferences/join", json={"code": "ZZZZZZZZ"}).status_code == 429
    # 다른 사용자는 영향 없음
    assert client().post("/api/conferences/join", json={"code": "ZZZZZZZZ"}).status_code == 404
