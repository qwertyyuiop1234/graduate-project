"""내 연구 화면 API (GET /api/conferences/{slug}/research): 이 사용자 것만, 읽기 전용, 노트 본문·프로필 없음."""
import pytest
from fastapi.testclient import TestClient

from conflab_api import app as api
from conflab_db import analysis, auth, conference, jobs, open_db, personal, seed

SLUG = "acl2026-fictional"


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
    assert c.post("/api/login", json={"email": email, "password": seed.PASSWORD}).status_code == 200
    return c


def db():
    return open_db(api.DB_PATH)


def test_requires_login_and_membership(seeded):
    assert TestClient(api.app).get(f"/api/conferences/{SLUG}/research").status_code == 401
    conn = db()
    with conn:
        auth.register(conn, "outsider@example.com", "외부인", seed.PASSWORD)
    conn.close()
    assert client("outsider@example.com").get(f"/api/conferences/{SLUG}/research").status_code == 403
    assert client().get("/api/conferences/no-such-conf/research").status_code == 404


def test_seeded_attendee_has_notes_but_nothing_saved(seeded):
    body = client().get(f"/api/conferences/{SLUG}/research").json()
    main = seeded["talks"]["101-a1"]
    assert body["saved_items"] == [] and body["analyses"] == [] and body["jobs"] == []
    # 개수만 준다 (본문·프로필은 이 응답에 없음)
    assert body["notes"] == [{"talk_id": main, "slide_notes": 1, "memo": 1}]
    assert "profile" not in body
    # 목록에 나온 발표의 공개 정보만 (제목·시각·호실)
    assert body["talks"] == {str(main): {"id": main, "title": "Prefix 공유 에이전트를 위한 KV cache 재사용 스케줄링",
                                         "demo_label": None, "starts_at": "2026-10-15T10:00",
                                         "ends_at": "2026-10-15T10:20", "room": "101"}}
    assert all(set(n) == {"talk_id", "slide_notes", "memo"} for n in body["notes"])


def test_saved_items_across_talks_with_counts(seeded):
    c, t = client(), seeded["talks"]
    a = c.post(f"/api/talks/{t['101-a1']}/analysis", json={}).json()
    facts = [i for i in a["items"] if i["kind"] == "fact"]
    idea = next(i for i in a["items"] if i["kind"] == "idea")
    assert c.post(f"/api/analysis-items/{idea['id']}/save").status_code == 200
    assert c.post(f"/api/analysis-items/{facts[0]['id']}/save").status_code == 200

    body = c.get(f"/api/conferences/{SLUG}/research").json()
    # 결과 안의 위치 순 (사실이 먼저), 발표 id와 근거 쪽 번호 포함
    assert [i["id"] for i in body["saved_items"]] == [facts[0]["id"], idea["id"]]
    first = body["saved_items"][0]
    assert first["talk_id"] == t["101-a1"] and first["kind"] == "fact" and first["evidence_status"] == "verified"
    assert first["pages"] == [6] and first["analysis_id"] == a["id"]
    assert body["saved_items"][1]["kind"] == "idea"

    n_facts = len(facts)
    n_sugs = len(a["items"]) - n_facts
    assert body["analyses"] == [{
        "id": a["id"], "talk_id": t["101-a1"], "created_at": a["created_at"], "source": "example",
        "facts": n_facts, "verified": sum(f["evidence_status"] == "verified" for f in facts),
        "insufficient": sum(f["evidence_status"] != "verified" for f in facts), "suggestions": n_sugs,
    }]

    # 빼면 사라진다 (같은 저장 API)
    assert c.delete(f"/api/analysis-items/{idea['id']}/save").status_code == 200
    assert [i["id"] for i in c.get(f"/api/conferences/{SLUG}/research").json()["saved_items"]] == [facts[0]["id"]]


def test_counts_use_latest_analysis_per_talk(seeded):
    c, main = client(), seeded["talks"]["101-a1"]
    c.post(f"/api/talks/{main}/analysis", json={})
    second = c.post(f"/api/talks/{main}/analysis", json={}).json()
    body = c.get(f"/api/conferences/{SLUG}/research").json()
    assert [x["id"] for x in body["analyses"]] == [second["id"]]


def test_only_my_own_items_notes_and_jobs(seeded):
    t = seeded["talks"]
    mine = client()
    a = mine.post(f"/api/talks/{t['101-a1']}/analysis", json={}).json()
    mine.post(f"/api/analysis-items/{a['items'][0]['id']}/save")

    # 다른 참가자(주최자)는 같은 학회에서도 내 항목·노트·분석·작업을 보지 못한다
    conn = db()
    with conn:
        org = seeded["users"]["organizer"]
        personal.upsert_note(conn, org, t["102-a1"], "주최자 메모")
        jobs.enqueue(conn, seeded["users"]["attendee"], "analysis", talk_id=t["101-a3"], params={"include_notes": False})
    conn.close()
    other = client("organizer@example.com").get(f"/api/conferences/{SLUG}/research").json()
    assert other["saved_items"] == [] and other["analyses"] == [] and other["jobs"] == []
    assert other["notes"] == [{"talk_id": t["102-a1"], "slide_notes": 0, "memo": 1}]

    body = mine.get(f"/api/conferences/{SLUG}/research").json()
    assert {n["talk_id"] for n in body["notes"]} == {t["101-a1"]}
    assert [(j["talk_id"], j["kind"], j["status"]) for j in body["jobs"]] == [(t["101-a3"], "analysis", "queued")]


def test_other_conference_items_are_left_out(seeded):
    """같은 사용자라도 다른 학회 발표의 항목·노트는 이 학회 응답에 섞이지 않는다."""
    conn = db()
    with conn:
        org, att = seeded["users"]["organizer"], seeded["users"]["attendee"]
        other = conference.create_conference(conn, org, slug="other-conf", name="다른 학회 (가상)",
                                             start_date="2026-11-01", end_date="2026-11-01", is_fictional=True)["id"]
        room = conference.add_room(conn, org, other, code="201", floor="2층")["id"]
        ses = conference.add_session(conn, org, room, name="오전", starts_at="2026-11-01T10:00", ends_at="2026-11-01T11:00")["id"]
        talk = conference.add_talk(conn, org, ses, title="다른 발표", starts_at="2026-11-01T10:00",
                                   ends_at="2026-11-01T10:20")["id"]
        auth.add_member(conn, att, other, att, "attendee")
        personal.upsert_note(conn, att, talk, "다른 학회 메모")
        aid = analysis.save_analysis(conn, att, talk, gen_mode="a", model_id="test",
                                     items=[{"kind": "idea", "text": "다른 학회 제안"}])
        item = analysis.get_analysis(conn, att, aid)["items"][0]["id"]
        analysis.mark_saved_to_note(conn, att, item)
    conn.close()
    c = client()
    here = c.get(f"/api/conferences/{SLUG}/research").json()
    assert here["saved_items"] == [] and here["analyses"] == []
    assert {n["talk_id"] for n in here["notes"]} == {seeded["talks"]["101-a1"]}
    there = c.get("/api/conferences/other-conf/research").json()
    assert [i["id"] for i in there["saved_items"]] == [item]
    assert there["notes"] == [{"talk_id": talk, "slide_notes": 0, "memo": 1}]
    assert there["analyses"][0]["suggestions"] == 1 and there["analyses"][0]["source"] == "prepared"
    assert set(there["talks"]) == {str(talk)} and there["talks"][str(talk)]["room"] == "201"


def test_empty_note_is_not_counted(seeded):
    c, main = client(), seeded["talks"]["101-a1"]
    c.put(f"/api/talks/{main}/notes", json={"slide_id": None, "body": ""})
    body = c.get(f"/api/conferences/{SLUG}/research").json()
    assert body["notes"] == [{"talk_id": main, "slide_notes": 1, "memo": 0}]


def test_live_result_is_marked_live(seeded):
    """작업자가 만든 결과(프로필을 함께 저장)는 source가 live."""
    conn = db()
    with conn:
        att, main = seeded["users"]["attendee"], seeded["talks"]["101-a3"]
        analysis.save_analysis(conn, att, main, gen_mode="a", model_id="gemini-test",
                               items=[{"kind": "idea", "text": "실시간 제안"}], profile={"topic": "t", "problem": "p", "keywords": []})
    conn.close()
    body = client().get(f"/api/conferences/{SLUG}/research").json()
    assert [(a["talk_id"], a["source"], a["suggestions"], a["facts"]) for a in body["analyses"]] == [(main, "live", 1, 0)]
