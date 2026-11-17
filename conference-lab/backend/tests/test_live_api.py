"""Live AI over the API: jobs are queued only while a worker is alive, results come back through the job."""
import pytest
from fastapi.testclient import TestClient

from conflab_api import app as api
from conflab_api import real_analysis
from conflab_db import _q, analysis, jobs, material, open_db, personal, seed, stage3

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


def worker_on():
    conn = db()
    with conn:
        jobs.heartbeat(conn, "test-worker")
    conn.close()


def test_worker_off_falls_back_and_refuses_live_only_requests(seeded):
    c = client()
    main = seeded["talks"]["101-a1"]
    res = c.post(f"/api/talks/{main}/analysis", json={})
    assert res.status_code == 200 and res.json()["source"] == "example" and "job" not in res.json()
    assert c.post(f"/api/talks/{main}/summary").status_code == 503
    assert c.post(f"/api/conferences/{SLUG}/recommendations").status_code == 503
    assert c.get(f"/api/conferences/{SLUG}/mine").json()["live_ai"] is False


def test_analysis_job_is_queued_once_and_private_to_its_owner(seeded):
    worker_on()
    c = client()
    main = seeded["talks"]["101-a1"]
    res = c.post(f"/api/talks/{main}/analysis", json={"include_notes": True})
    assert res.status_code == 202
    job = res.json()["job"]
    assert job["status"] == "queued" and job["kind"] == "analysis"
    # 같은 요청을 두 번 눌러도 작업은 하나
    assert c.post(f"/api/talks/{main}/analysis", json={"include_notes": True}).json()["job"]["id"] == job["id"]
    assert c.get(f"/api/jobs/{job['id']}").json()["job"]["status"] == "queued"
    assert c.get(f"/api/talks/{main}").json()["jobs"]["analysis"]["id"] == job["id"]
    conn = db()
    with conn:
        auth_host = _q.one(conn, "SELECT id FROM user WHERE email = 'host@example.com'")["id"]
        from conflab_db import auth
        auth.add_member(conn, seeded["users"]["organizer"], seeded["conference_id"], auth_host, "attendee")
    conn.close()
    assert client("host@example.com").get(f"/api/jobs/{job['id']}").status_code == 404  # 없는 작업과 구분하지 않는다


def test_analysis_asked_in_off_mode_is_never_queued(seeded):
    """화면이 '실시간 분석 꺼짐 · 외부로 보내지 않음'을 보여 준 채 눌렀으면(live=False) 그 사이 작업자가 켜졌어도
    실시간 작업을 만들지 않고 예시 결과를 준다 (보낸다고 알리지 않은 것을 보내지 않게, AGENTS.md §11)."""
    worker_on()
    c = client()
    main = seeded["talks"]["101-a1"]
    res = c.post(f"/api/talks/{main}/analysis", json={"include_notes": False, "live": False})
    assert res.status_code == 200 and res.json()["source"] == "example" and "job" not in res.json()
    conn = db()
    assert _q.many(conn, "SELECT id FROM ai_job") == []
    conn.close()
    assert c.get(f"/api/talks/{main}").json()["live_ai"] is True  # 화면은 다시 읽어 실시간 버튼으로 바꾼다
    assert c.post(f"/api/talks/{main}/analysis", json={"live": True}).status_code == 202


def test_live_requests_check_gate_profile_and_viewing_rights(seeded):
    worker_on()
    c = client()
    assert c.post(f"/api/talks/{seeded['talks']['101-a2']}/analysis", json={}).status_code == 409
    assert c.post(f"/api/talks/{seeded['talks']['104-p3']}/summary").status_code == 409
    conn = db()
    with conn:
        _q.run(conn, "DELETE FROM research_profile WHERE user_id = ?", (seeded["users"]["attendee"],))
        m = _q.one(conn, "SELECT id FROM material WHERE talk_id = ?", (seeded["talks"]["102-a1"],))["id"]
        _q.run(conn, "UPDATE material SET visibility = 'private' WHERE id = ?", (m,))
    conn.close()
    assert c.post(f"/api/talks/{seeded['talks']['101-a1']}/analysis", json={}).status_code == 422
    assert c.post(f"/api/conferences/{SLUG}/recommendations").status_code == 422
    # 볼 수 없는 자료는 분석하지 않는다 (AI 결과에 슬라이드 인용이 들어가므로), 모두가 보는 요약은 비공개 자료로 만들지 않는다
    private_talk = seeded["talks"]["102-a1"]
    assert c.post(f"/api/talks/{private_talk}/analysis", json={}).status_code == 403
    assert c.post(f"/api/talks/{private_talk}/summary").status_code == 409
    tt = c.get(f"/api/conferences/{SLUG}").json()["timetable"]
    flag = next(t for r in tt["rooms"] for x in r["sessions"] for t in x["talks"] if t["id"] == private_talk)
    assert flag["ai_reason"] == "not_viewable"


def test_finished_analysis_comes_back_with_profile_notice(seeded):
    worker_on()
    c = client()
    main = seeded["talks"]["101-a1"]
    uid = seeded["users"]["attendee"]
    job = c.post(f"/api/talks/{main}/analysis", json={}).json()["job"]
    conn = db()
    with conn:
        assert jobs.claim_next(conn)["id"] == job["id"]
        slide = material.ai_usable_slides(conn, main)["slides"][2]
        snap = personal.profile_snapshot(personal.get_profile(conn, uid, uid))
        aid = analysis.save_analysis(conn, uid, main, gen_mode="b", model_id="gemini-test", profile=snap, items=[
            {"kind": "fact", "text": "순서가 달라 캐시 적중 실패", "evidence_status": "verified",
             "evidence": [{"slide_id": slide["slide_id"], "quote": "요청마다 prefix 순서가 달라 캐시 적중에 실패"}]}])
        jobs.finish(conn, job["id"], aid)
    conn.close()
    body = c.get(f"/api/jobs/{job['id']}").json()
    assert body["job"]["status"] == "done"
    assert body["analysis"]["source"] == "live" and body["analysis"]["notice"] is None
    assert body["analysis"]["items"][0]["pages"] == [3]
    assert c.get(f"/api/talks/{main}").json()["jobs"]["analysis"] is None
    c.put("/api/profile", json={"topic": "다른 주제", "problem": "다른 문제", "keywords": ["x"]})
    assert c.get(f"/api/talks/{main}").json()["analysis"]["notice"] == real_analysis.LIVE_NOTICE


def test_summary_is_shared_per_talk(seeded):
    worker_on()
    c = client()
    talk = seeded["talks"]["101-a3"]
    job = c.post(f"/api/talks/{talk}/summary").json()["job"]
    conn = db()
    with conn:
        jobs.claim_next(conn)
        mid = material.ai_usable_material(conn, talk, shared=True)["material"]["id"]
        stage3.save_summary(conn, talk, model_id="gemini-test", payload={
            "note": "업로드된 발표자료와 초록만 근거로 요약함.", "model_id": "gemini-test", "created_at": "t", "material_id": mid,
            "sentences": [{"text": "문장", "evidence_status": "verified", "pages": [2], "evidence": []}]})
        jobs.finish(conn, job["id"])
        with pytest.raises(Exception):  # 이 자료에 없는 쪽은 근거가 될 수 없다
            stage3.save_summary(conn, talk, model_id="x", payload={"material_id": mid, "sentences": [
                {"text": "a", "evidence_status": "verified", "pages": [99]}]})
    conn.close()
    assert c.get(f"/api/jobs/{job['id']}").json()["summary"]["sentences"][0]["pages"] == [2]
    other = client()  # 다른 세션도 같은 요약을 받는다 (새 작업 없이)
    res = other.post(f"/api/talks/{talk}/summary")
    assert res.status_code == 200 and res.json()["summary"]["model_id"] == "gemini-test"
    assert c.get(f"/api/talks/{talk}").json()["summary"]["sentences"][0]["text"] == "문장"


def test_recommendations_hide_dismissed_and_mark_stale(seeded):
    worker_on()
    c = client()
    uid, conf = seeded["users"]["attendee"], seeded["conference_id"]
    job = c.post(f"/api/conferences/{SLUG}/recommendations").json()["job"]
    assert c.get(f"/api/conferences/{SLUG}/mine").json()["jobs"]["recommend"]["id"] == job["id"]
    t1, t2 = seeded["talks"]["101-a1"], seeded["talks"]["101-a2"]
    conn = db()
    with conn:
        jobs.claim_next(conn)
        snap = personal.profile_snapshot(personal.get_profile(conn, uid, uid))
        rid = stage3.save_recommendations(conn, uid, conf, model_id="gemini-test", profile=snap, payload={"items": [
            {"talk_id": t1, "rank": 1, "reason": "KV cache 재사용과 직접 관련", "reason_source": "ai", "pages": [3]},
            {"talk_id": t2, "rank": 2, "reason": "초록 기준", "reason_source": "none", "pages": []}]})
        jobs.finish(conn, job["id"], rid)
    conn.close()
    done = c.get(f"/api/jobs/{job['id']}").json()["recommendations"]
    assert [i["talk_id"] for i in done["items"]] == [t1, t2] and done["stale"] is False
    c.post(f"/api/recommendations/{t1}/dismiss")
    mine = c.get(f"/api/conferences/{SLUG}/mine").json()
    assert [i["talk_id"] for i in mine["recommendations"]["items"]] == [t2]
    c.put("/api/profile", json={"topic": "다른 주제", "problem": "p", "keywords": []})
    assert c.get(f"/api/conferences/{SLUG}/mine").json()["recommendations"]["stale"] is True


def test_rate_limit_and_stale_worker(seeded, monkeypatch):
    worker_on()
    c = client()
    monkeypatch.setattr(jobs, "HOURLY_LIMIT", 2)
    t = seeded["talks"]
    assert c.post(f"/api/talks/{t['101-a1']}/analysis", json={}).status_code == 202
    assert c.post(f"/api/talks/{t['101-a3']}/analysis", json={}).status_code == 202
    res = c.post(f"/api/talks/{t['101-a4']}/analysis", json={})
    assert res.status_code == 429 and "너무 많음" in res.json()["detail"]
    conn = db()
    with conn:
        _q.run(conn, "UPDATE worker_heartbeat SET seen_at = '2000-01-01T00:00:00'")
        assert jobs.worker_alive(conn) is False
    conn.close()


def test_worker_side_queue_operations(conn):
    from conflab_db import auth, conference
    u = auth.register(conn, "u@example.com", "u", "password123")["id"]
    cid = conference.create_conference(conn, u, slug="cc", name="c", start_date="2026-10-15", end_date="2026-10-15")["id"]
    a = jobs.enqueue(conn, u, "recommend", conference_id=cid)
    b = jobs.enqueue(conn, u, "recommend", conference_id=cid, params={"x": 1})  # 다른 요청은 따로
    assert a["id"] != b["id"]
    first = jobs.claim_next(conn)
    assert first["id"] == a["id"] and first["status"] == "running"
    jobs.set_step(conn, a["id"], "② 생성")
    assert jobs.recover_interrupted(conn) == 1
    assert jobs.get(conn, a["id"])["error"] == jobs.INTERRUPTED
    jobs.fail(conn, b["id"], "x" * 900)
    assert len(jobs.get(conn, b["id"])["error"]) == 500
    assert jobs.claim_next(conn) is None
    with pytest.raises(Exception):
        jobs.enqueue(conn, u, "analysis")  # 분석은 발표가 있어야 한다


def test_summary_hidden_after_material_changes(seeded):
    worker_on()
    c = client()
    talk = seeded["talks"]["101-a3"]
    conn = db()
    with conn:
        mid = material.ai_usable_material(conn, talk, shared=True)["material"]["id"]
        stage3.save_summary(conn, talk, model_id="gemini-test", payload={
            "note": "n", "material_id": mid, "sentences": [{"text": "문장", "evidence_status": "verified", "pages": [2]}]})
    conn.close()
    assert c.get(f"/api/talks/{talk}").json()["summary"]["sentences"][0]["text"] == "문장"
    conn = db()
    with conn:  # 발표자가 같은 자료 자리에 다른 파일을 올렸다
        _q.run(conn, "UPDATE material SET sha256 = ? WHERE id = ?", ("f" * 64, mid))
    conn.close()
    assert c.get(f"/api/talks/{talk}").json()["summary"] is None
    assert c.post(f"/api/talks/{talk}/summary").status_code == 202  # 새로 만들 수 있다
    conn = db()
    with conn:
        _q.run(conn, "UPDATE material SET visibility = 'private' WHERE id = ?", (mid,))
    conn.close()
    assert c.get(f"/api/talks/{talk}").json()["summary"] is None  # 비공개로 바뀐 자료의 요약은 보이지 않는다


def test_jobs_expire_when_no_worker_or_too_old(seeded, monkeypatch):
    worker_on()
    c = client()
    job = c.post(f"/api/talks/{seeded['talks']['101-a1']}/analysis", json={}).json()["job"]
    conn = db()
    with conn:
        _q.run(conn, "UPDATE ai_job SET created_at = '2000-01-01T00:00:00' WHERE id = ?", (job["id"],))
    conn.close()
    body = c.get(f"/api/jobs/{job['id']}").json()["job"]
    assert body["status"] == "failed" and body["error"] == jobs.TOO_OLD
    job2 = c.post(f"/api/talks/{seeded['talks']['101-a3']}/analysis", json={}).json()["job"]
    conn = db()
    with conn:
        _q.run(conn, "DELETE FROM worker_heartbeat")
    conn.close()
    page = c.get(f"/api/talks/{seeded['talks']['101-a3']}").json()
    assert page["jobs"]["analysis"] is None and page["live_ai"] is False  # 끝나지 않을 작업을 기다리지 않는다
    assert c.get(f"/api/jobs/{job2['id']}").json()["job"]["error"] == jobs.WORKER_GONE


def test_profile_is_taken_when_requested(seeded):
    worker_on()
    c = client()
    job = c.post(f"/api/talks/{seeded['talks']['101-a1']}/analysis", json={}).json()["job"]
    c.put("/api/profile", json={"topic": "바뀐 주제", "problem": "p", "keywords": []})
    # 프로필이 바뀌면 같은 요청도 새 작업 (요청한 때의 프로필이 params에 남는다)
    again = c.post(f"/api/talks/{seeded['talks']['101-a1']}/analysis", json={}).json()["job"]
    assert again["id"] != job["id"]
    conn = db()
    import json as _json
    first = _json.loads(jobs.get(conn, job["id"])["params"])
    conn.close()
    assert first["profile"]["topic"] == seed.PROFILE["topic"]


def test_enqueue_takes_the_write_lock_first(tmp_path):
    """두 연결이 거의 동시에 같은 작업을 넣어도 하나만 생긴다 (중복 확인과 넣기가 한 쓰기 트랜잭션)."""
    from conflab_db import auth, conference
    path = tmp_path / "q.db"
    a = open_db(path)
    with a:
        u = auth.register(a, "u@example.com", "u", "password123")["id"]
        cid = conference.create_conference(a, u, slug="cc", name="c", start_date="2026-10-15", end_date="2026-10-15")["id"]
    b = open_db(path)
    b.execute("PRAGMA busy_timeout = 50")
    a.execute("BEGIN IMMEDIATE")  # a가 쓰기 잠금을 잡고 있는 동안 b는 기다리다 실패해야 한다 (확인만 하고 넣지 않음)
    jobs.enqueue(a, u, "recommend", conference_id=cid)
    with pytest.raises(Exception):
        with b:
            jobs.enqueue(b, u, "recommend", conference_id=cid)
    a.commit()
    with b:
        assert jobs.enqueue(b, u, "recommend", conference_id=cid)["id"] == 1  # 이제 같은 작업을 돌려준다
    assert b.execute("SELECT count(*) AS n FROM ai_job").fetchone()["n"] == 1
    a.close()
    b.close()


def test_recover_leaves_jobs_of_a_live_worker(conn):
    from conflab_db import auth, conference
    u = auth.register(conn, "u@example.com", "u", "password123")["id"]
    cid = conference.create_conference(conn, u, slug="cc", name="c", start_date="2026-10-15", end_date="2026-10-15")["id"]
    jobs.enqueue(conn, u, "recommend", conference_id=cid)
    jobs.enqueue(conn, u, "recommend", conference_id=cid, params={"x": 1})
    jobs.heartbeat(conn, "alive")
    mine = jobs.claim_next(conn, "alive")
    gone = jobs.claim_next(conn, "dead")
    assert jobs.recover_interrupted(conn) == 1
    assert jobs.get(conn, mine["id"])["status"] == "running" and jobs.get(conn, gone["id"])["status"] == "failed"
    assert jobs.finish(conn, gone["id"], 1) is False  # 이미 실패로 정리된 작업은 done으로 덮지 않는다
    assert jobs.get(conn, gone["id"])["status"] == "failed"


def test_orphan_running_job_is_cleared_even_when_another_worker_runs(seeded):
    """작업자 A가 정리 없이 죽고 B가 바로 다시 시작해도, A의 작업은 '처리 중'으로 남지 않는다."""
    c = client()
    conn = db()
    with conn:
        jobs.heartbeat(conn, "A")
        job = jobs.enqueue(conn, seeded["users"]["attendee"], "analysis", talk_id=seeded["talks"]["101-a1"])
        jobs.claim_next(conn, "A")
        _q.run(conn, "UPDATE worker_heartbeat SET seen_at = '2000-01-01T00:00:00' WHERE name = 'A'")
        jobs.heartbeat(conn, "B")
    conn.close()
    body = c.get(f"/api/jobs/{job['id']}").json()["job"]
    assert body["status"] == "failed" and body["error"] == jobs.INTERRUPTED
    conn = db()
    with conn:  # 살아 있는 작업자도 너무 오래 붙잡은 작업은 잃은 것으로 본다
        job2 = jobs.enqueue(conn, seeded["users"]["attendee"], "analysis", talk_id=seeded["talks"]["101-a3"])
        jobs.claim_next(conn, "B")
        _q.run(conn, "UPDATE ai_job SET started_at = '2000-01-01T00:00:00' WHERE id = ?", (job2["id"],))
    conn.close()
    assert c.get(f"/api/jobs/{job2['id']}").json()["job"]["status"] == "failed"


def test_reads_do_not_need_the_write_lock(seeded):
    """정리할 작업이 없으면 화면 요청(GET)은 쓰기 잠금 없이 읽기만 한다 (WAL: 다른 쓰기 중에도 막히지 않음)."""
    worker_on()
    c = client()
    holder = db()
    holder.execute("BEGIN IMMEDIATE")
    try:
        assert c.get(f"/api/talks/{seeded['talks']['101-a1']}").status_code == 200
        assert c.get(f"/api/conferences/{SLUG}/mine").status_code == 200
    finally:
        holder.rollback()
        holder.close()


def test_every_viewer_gets_the_non_private_material_first(seeded):
    """비공개 자료가 먼저 올라와 있어도 주최자·참가자 모두 같은(비공개 아닌) 자료와 같은 요약을 본다."""
    talk = seeded["talks"]["101-a3"]
    conn = db()
    with conn:
        priv = _q.one(conn, "SELECT id FROM material WHERE talk_id = ?", (talk,))["id"]  # 먼저 올라온 자료를 비공개로
        _q.run(conn, "UPDATE material SET visibility = 'private' WHERE id = ?", (priv,))
        _q.run(conn, "UPDATE slide_part SET text = '비공개 초안 ' || text WHERE slide_id IN (SELECT id FROM slide WHERE material_id = ?)",
               (priv,))
        pub = material.add_material(conn, seeded["users"]["organizer"], talk, file_path="p.pdf", sha256="b" * 64,
                                    mime="application/pdf", visibility="attendees_only", ai_processing="allowed")["id"]
        for page in (1, 2):
            sid = material.add_slide(conn, pub, page)["id"]
            material.add_slide_part(conn, sid, "text_layer", f"공개 자료 {page}쪽 텍스트입니다 충분히 길게 적습니다")
        material.set_material_status(conn, pub, "ready")
        assert priv < pub
        for uid in (seeded["users"]["organizer"], seeded["users"]["attendee"]):
            assert material.ai_usable_material(conn, talk, viewer_id=uid)["material"]["id"] == pub
        stage3.save_summary(conn, talk, model_id="m", payload={
            "note": "n", "material_id": pub, "sentences": [{"text": "공개 요약", "evidence_status": "verified", "pages": [2]}]})
    conn.close()
    for who in ("attendee@example.com", "organizer@example.com"):
        page = client(who).get(f"/api/talks/{talk}").json()
        assert page["summary"]["sentences"][0]["text"] == "공개 요약", who
        assert "비공개 초안" not in " ".join(x["text"] for x in page["slides"])
