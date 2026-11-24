"""The prototype API against a freshly seeded fictional conference."""
import pytest
from fastapi.testclient import TestClient

from conflab_api import app as api
from conflab_db import open_db, seed

SLUG = "224479240295"


@pytest.fixture
def seeded(tmp_path, monkeypatch):
    path = tmp_path / "conflab.db"
    conn = open_db(path)
    with conn:
        out = seed.seed(conn)
    conn.close()
    monkeypatch.setattr(api, "DB_PATH", str(path))
    return out


def client(email="attendee@example.com"):
    c = TestClient(api.app)
    if email:
        assert c.post("/api/login", json={"email": email, "password": seed.PASSWORD}).status_code == 200
    return c


def test_login_required_and_bad_password(seeded):
    c = client(None)
    assert c.get("/api/me").status_code == 401
    assert c.post("/api/login", json={"email": "attendee@example.com", "password": "x"}).status_code == 401
    assert client().get("/api/me").json()["email"] == "attendee@example.com"


def test_common_errors_explain_the_problem_in_korean(seeded):
    assert client(None).get("/api/me").json()["detail"] == "로그인이 필요합니다. 다시 로그인해 주세요."
    c = client()
    assert c.get("/api/talks/999999").json()["detail"] == "없거나 접근할 수 없는 항목입니다."
    talk = seeded["talks"]["101-a1"]
    response = c.put(f"/api/schedule/{talk}", json={"status": "maybe"})
    assert response.status_code == 422
    assert response.json()["detail"] == "일정 상태는 참석 또는 자료만 저장으로 선택해 주세요."
    response = c.get(f"/api/admin/{SLUG}/schedule")
    assert response.status_code == 403
    assert response.json()["detail"] == "이 작업을 수행할 권한이 없습니다."


def test_logout_ends_session(seeded):
    c = client()
    c.post("/api/logout")
    assert c.get("/api/me").status_code == 401


def test_conference_view_has_timetable_and_material_flags(seeded):
    body = client().get(f"/api/conferences/{SLUG}").json()
    rooms = body["timetable"]["rooms"]
    talks = {t["id"]: t for r in rooms for s in r["sessions"] for t in s["talks"]}
    assert len(rooms) == 4 and len(talks) == 40 and len(body["timetable"]["common_events"]) == 4
    assert talks[seeded["talks"]["104-a2"]]["ai_allowed"] is False
    assert talks[seeded["talks"]["104-p3"]]["no_material"] is True


def test_non_member_is_refused(seeded):
    conn = open_db(api.DB_PATH)
    from conflab_db import auth
    with conn:
        auth.register(conn, "outsider@example.com", "외부인", seed.PASSWORD)
    conn.close()
    c = client("outsider@example.com")
    assert c.get(f"/api/conferences/{SLUG}").status_code == 404
    assert c.put(f"/api/schedule/{seeded['talks']['101-a1']}", json={}).status_code == 404
    assert c.get(f"/api/talks/{seeded['talks']['101-a1']}").status_code == 404


def test_schedule_profile_and_dismiss_round_trip(seeded):
    c, t = client(), seeded["talks"]
    mine = c.get(f"/api/conferences/{SLUG}/mine").json()
    assert {s["talk_id"] for s in mine["schedule"]} == {t["101-a1"], t["102-a1"], t["101-p2"]}
    assert c.put(f"/api/schedule/{t['102-a1']}", json={"status": "material_only"}).status_code == 200
    assert c.delete(f"/api/schedule/{t['101-p2']}").status_code == 200
    assert c.put("/api/profile", json={"topic": "새 주제", "problem": "문제", "keywords": ["a", " b "]}).status_code == 200
    assert c.post(f"/api/recommendations/{t['101-a4']}/dismiss").status_code == 200
    mine = c.get(f"/api/conferences/{SLUG}/mine").json()
    assert {(s["talk_id"], s["status"]) for s in mine["schedule"]} == {(t["101-a1"], "attend"), (t["102-a1"], "material_only")}
    assert mine["profile"]["keywords"] == ["a", "b"]
    assert mine["dismissed"] == [t["101-a4"]]
    assert c.put(f"/api/schedule/{t['101-a1']}", json={"status": "maybe"}).status_code == 422


def test_talk_detail_slides_and_notes(seeded):
    c, main = client(), seeded["talks"]["101-a1"]
    d = c.get(f"/api/talks/{main}").json()
    assert d["access"] == "ok" and len(d["slides"]) == 8
    assert d["notes"]["6"].startswith("4K부터") and d["memo"].startswith("질문")
    slide2 = d["slides"][1]["id"]
    c.put(f"/api/talks/{main}/notes", json={"slide_id": slide2, "body": "새 노트"})
    c.put(f"/api/talks/{main}/notes", json={"slide_id": None, "body": ""})
    d = c.get(f"/api/talks/{main}").json()
    assert d["notes"]["2"] == "새 노트" and d["memo"] == ""
    failed = c.get(f"/api/talks/{seeded['talks']['104-a1']}").json()["slides"][4]
    assert failed["failed"] is True and failed["text"] == ""
    assert c.get(f"/api/talks/{seeded['talks']['104-p3']}").json()["access"] == "no_material"


def test_notes_are_private(seeded):
    main = seeded["talks"]["101-a1"]
    d = client("organizer@example.com").get(f"/api/talks/{main}").json()
    assert d["notes"] == {} and d["memo"] == ""


def test_analysis_run_save_and_feedback(seeded):
    c, main = client(), seeded["talks"]["101-a1"]
    a = c.post(f"/api/talks/{main}/analysis", json={"include_notes": True}).json()
    facts = [i for i in a["items"] if i["kind"] == "fact"]
    assert len(facts) == 3 and all(f["evidence_status"] == "verified" for f in facts)
    assert facts[0]["pages"] == [6] and a["included_notes"] is True
    gap = [i for i in a["items"] if i["evidence_status"] == "insufficient"]
    assert len(gap) == 1
    item = facts[0]["id"]
    assert c.post(f"/api/analysis-items/{item}/save").status_code == 200
    assert c.post(f"/api/analysis-items/{item}/feedback", json={"label": "useful"}).status_code == 200
    d = c.get(f"/api/talks/{main}").json()
    assert d["analysis"]["id"] == a["id"]
    assert [i["id"] for i in d["saved_items"]] == [item]
    assert next(i for i in d["analysis"]["items"] if i["id"] == item)["feedback"] == "useful"
    assert c.delete(f"/api/analysis-items/{item}/save").status_code == 200
    assert c.get(f"/api/talks/{main}").json()["saved_items"] == []
    other = client("organizer@example.com")
    assert other.post(f"/api/analysis-items/{item}/save").status_code == 403


def test_analysis_items_carry_their_quotes(seeded):
    """사실은 인용 원문을 같이 보낸다: 화면이 주장 아래 인용을 보여 주고 근거 슬라이드에서 강조한다 (D18·D22)."""
    c, main = client(), seeded["talks"]["101-a1"]
    a = c.post(f"/api/talks/{main}/analysis", json={}).json()
    fact = next(i for i in a["items"] if i["kind"] == "fact")
    assert fact["pages"] == [e["page_no"] for e in fact["evidence"]]  # 예전 화면용 쪽 번호도 그대로
    assert all(e["quote"] for e in fact["evidence"])
    d = c.get(f"/api/talks/{main}").json()
    again = next(i for i in d["analysis"]["items"] if i["id"] == fact["id"])
    assert again["evidence"] == fact["evidence"]
    c.post(f"/api/analysis-items/{fact['id']}/save")
    saved = c.get(f"/api/talks/{main}").json()["saved_items"]
    assert saved[0]["evidence"] == fact["evidence"]
    research = c.get(f"/api/conferences/{SLUG}/research").json()["saved_items"]
    assert research[0]["evidence"] == fact["evidence"]


def test_dismiss_is_not_recorded_for_another_account(seeded):
    """'관심 없음'은 되돌리기 시간이 지난 뒤 보낸다. 그 사이 다른 계정으로 바뀌었으면 그 계정에 기록하지 않는다."""
    c, t = client(), seeded["talks"]
    me = c.get("/api/me").json()["id"]
    assert c.post(f"/api/recommendations/{t['101-a4']}/dismiss", json={"expect_user_id": me + 1000}).status_code == 409
    assert c.get(f"/api/conferences/{SLUG}/mine").json()["dismissed"] == []
    assert c.post(f"/api/recommendations/{t['101-a4']}/dismiss", json={"expect_user_id": me}).status_code == 200
    assert c.get(f"/api/conferences/{SLUG}/mine").json()["dismissed"] == [t["101-a4"]]


def test_analysis_refused_by_ai_gate(seeded):
    c = client()
    assert c.post(f"/api/talks/{seeded['talks']['104-a2']}/analysis", json={}).status_code == 409
    assert c.post(f"/api/talks/{seeded['talks']['104-p3']}/analysis", json={}).status_code == 409


def test_analysis_without_fixture_is_empty(seeded):
    a = client().post(f"/api/talks/{seeded['talks']['103-a1']}/analysis", json={}).json()
    assert a["items"] == []


def test_root_goes_to_app_and_mockup_is_served(seeded):
    r = TestClient(api.app).get("/", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/app/"
    r = TestClient(api.app).get("/mockup")
    assert r.status_code == 200 and "Conference Lab" in r.text
    assert r.headers["cache-control"] == "no-store"
