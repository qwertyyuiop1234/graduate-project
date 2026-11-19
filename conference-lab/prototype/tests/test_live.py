"""웹 실시간 작업자: 가상 학회 DB + 가짜 Gemini 응답으로 분석·요약·추천 작업을 끝까지 처리한다."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from conflab.live import LexicalRetriever, Worker, serve
from conflab_db import _q, analysis, auth, jobs, open_db, personal, seed, stage3
from tests.test_ai import FakeTransport, ok_response

QUOTE_OK = "요청마다 prefix 순서가 달라 캐시 적중에 실패"


class FakeScorer:
    model_id = "fake-minicheck"
    revision = "test"

    def score(self, docs, claims):
        return [0.9 for _ in claims]


@pytest.fixture
def world(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(auth, "SCRYPT_N", 2**4)
    path = tmp_path / "conflab.db"
    conn = open_db(path)
    with conn:
        info = seed.seed(conn)
    conn.close()
    return path, info


def worker(path: Path, tmp_path: Path, replies) -> tuple[Worker, FakeTransport]:
    t = FakeTransport(replies)
    w = Worker(path, retriever=LexicalRetriever(), scorer=lambda: FakeScorer(), cache_dir=tmp_path / "cache",
               log_path=tmp_path / "log.jsonl", api_key="test-key", transport=t, min_interval=0)
    return w, t


def enqueue(path: Path, user_id: int, kind: str, **kw) -> int:
    conn = open_db(path)
    with conn:
        job = jobs.enqueue(conn, user_id, kind, **kw)
    conn.close()
    return job["id"]


def job_row(path: Path, job_id: int) -> dict:
    conn = open_db(path)
    try:
        return jobs.get(conn, job_id)
    finally:
        conn.close()


def sent_text(t: FakeTransport, i: int = 0) -> str:
    return json.dumps(t.calls[i]["body"], ensure_ascii=False)


def test_analysis_job_runs_pipeline_and_saves_verified_items(world, tmp_path: Path):
    path, info = world
    uid, main = info["users"]["attendee"], info["talks"]["101-a1"]
    reply = {
        "facts": [
            {"text": "prefix 순서가 다르면 캐시 적중에 실패한다", "claim_en": "Different prefix order causes cache misses.",
             "evidence": [{"slide_id": "talk1/s003", "quote": QUOTE_OK}]},
            {"text": "지어낸 사실", "claim_en": "Made up.", "evidence": [{"slide_id": "talk1/s002", "quote": "this is not on the slide at all"}]},
            {"text": "없는 슬라이드", "claim_en": "x", "evidence": [{"slide_id": "talk1/s099", "quote": "nothing here to see now"}]},
        ],
        "ideas": [{"text": "skill schema 공통 부분을 앞에 고정", "slide_ids": ["talk1/s004", "talk9/s001"]}],
        "conditions": [{"text": "단일 GPU 기준", "slide_ids": ["talk1/s005"]}],
        "follow_ups": [{"text": "두 버전 비교", "slide_ids": []}],
    }
    w, t = worker(path, tmp_path, [(200, ok_response(json.dumps(reply, ensure_ascii=False)))])
    job_id = enqueue(path, uid, "analysis", talk_id=main, params={"include_notes": True})
    assert w.run_once() is True
    job = job_row(path, job_id)
    assert job["status"] == "done" and job["error"] is None
    body = sent_text(t)
    # 실험과 같은 지시문·스키마, 덱 전체(ours_b) + 이 사용자의 프로필 + 고른 노트
    assert t.calls[0]["body"]["systemInstruction"] and "[slide_id: talk1/s008]" in body
    assert "skillagent" in body and "[내 노트]" in body and "4K부터 TTFT" in body and "멀티 GPU에서도" in body
    assert "PagedAttention" not in body  # 다른 발표 자료는 보내지 않는다
    conn = open_db(path)
    a = analysis.get_analysis(conn, uid, job["result_id"])
    conn.close()
    facts = [i for i in a["items"] if i["kind"] == "fact"]
    # 시드 슬라이드는 한국어: MiniCheck(영어 전용)를 쓰지 않고, 판정 모델이 정해지기 전까지 근거 부족 + 이유
    assert [(f["text"], f["evidence_status"]) for f in facts] == [
        ("prefix 순서가 다르면 캐시 적중에 실패한다", "insufficient"), ("지어낸 사실", "insufficient")]
    assert "한국어 자료라 의미 검사" in facts[0]["check_note"] and "찾지 못함" in facts[1]["check_note"]
    idea = next(i for i in a["items"] if i["kind"] == "idea")
    assert [e["page_no"] for e in idea["evidence"]] == [4]  # 다른 발표 슬라이드는 뺀다
    assert a["included_notes"] == 1 and a["profile"]["topic"] == seed.PROFILE["topic"] and a["gen_mode"] == "b"


def test_english_evidence_goes_through_minicheck(world, tmp_path: Path, monkeypatch):
    import conflab.live as live

    monkeypatch.setattr(live, "english_premise", lambda text: True)  # 영어 덱이라고 치면 MiniCheck 점수로 확인
    path, info = world
    reply = {"facts": [{"text": "순서 문제", "claim_en": "Order differs.", "evidence": [{"slide_id": "talk1/s003", "quote": QUOTE_OK}]}],
             "ideas": [], "conditions": [], "follow_ups": []}
    w, _ = worker(path, tmp_path, [(200, ok_response(json.dumps(reply, ensure_ascii=False)))])
    job_id = enqueue(path, info["users"]["attendee"], "analysis", talk_id=info["talks"]["101-a1"])
    w.run_once()
    conn = open_db(path)
    a = analysis.get_analysis(conn, info["users"]["attendee"], job_row(path, job_id)["result_id"])
    conn.close()
    assert a["items"][0]["evidence_status"] == "verified" and a["items"][0]["check_note"] is None


def test_language_check():
    from conflab.live import english_premise

    assert english_premise("CacheSlide reduces TTFT by 3.11x · 캐시")
    assert not english_premise("요청마다 prefix 순서가 달라 캐시 적중에 실패")


def test_notes_are_sent_only_when_chosen(world, tmp_path: Path):
    path, info = world
    reply = {"facts": [], "ideas": [], "conditions": [], "follow_ups": []}
    w, t = worker(path, tmp_path, [(200, ok_response(json.dumps(reply)))])
    job_id = enqueue(path, info["users"]["attendee"], "analysis", talk_id=info["talks"]["101-a1"], params={"include_notes": False})
    w.run_once()
    assert "[내 노트]" not in sent_text(t) and "4K부터" not in sent_text(t)
    conn = open_db(path)
    assert analysis.get_analysis(conn, info["users"]["attendee"], job_row(path, job_id)["result_id"])["included_notes"] == 0
    conn.close()


def test_gate_refusal_fails_job_without_any_request(world, tmp_path: Path):
    path, info = world
    w, t = worker(path, tmp_path, [])
    uid = info["users"]["attendee"]
    a = enqueue(path, uid, "analysis", talk_id=info["talks"]["104-a2"])
    s = enqueue(path, uid, "summary", talk_id=info["talks"]["104-p3"])
    assert w.run_once() and w.run_once()
    assert "AI 처리를 허용하지 않음" in job_row(path, a)["error"]
    assert "올라온 자료가 없음" in job_row(path, s)["error"]
    assert t.calls == []


def test_missing_profile_and_quota_messages(world, tmp_path: Path):
    path, info = world
    uid = info["users"]["attendee"]
    w, t = worker(path, tmp_path, [(429, json.dumps({"error": {"status": "RESOURCE_EXHAUSTED", "message": "per day"}}).encode())])
    a = enqueue(path, uid, "analysis", talk_id=info["talks"]["101-a1"])
    w.run_once()
    assert "한도" in job_row(path, a)["error"]
    conn = open_db(path)
    with conn:
        _q.run(conn, "DELETE FROM research_profile WHERE user_id = ?", (uid,))
    conn.close()
    b = enqueue(path, uid, "analysis", talk_id=info["talks"]["101-a3"])
    w.run_once()
    assert "연구 프로필" in job_row(path, b)["error"] and len(t.calls) == 1


def test_summary_job_saves_checked_sentences_once_per_talk(world, tmp_path: Path):
    path, info = world
    uid, main = info["users"]["attendee"], info["talks"]["101-a1"]
    reply = {"sentences": [
        {"text": "prefix 순서 문제로 캐시 적중에 실패한다.", "evidence": [{"slide_id": "talk1/s003", "quote": QUOTE_OK}]},
        {"text": "지어낸 문장", "evidence": [{"slide_id": "talk1/s002", "quote": "not on this slide at all"}]},
    ]}
    w, t = worker(path, tmp_path, [(200, ok_response(json.dumps(reply, ensure_ascii=False)))])
    first = enqueue(path, uid, "summary", talk_id=main)
    w.run_once()
    second = enqueue(path, uid, "summary", talk_id=main)
    w.run_once()
    assert job_row(path, first)["status"] == job_row(path, second)["status"] == "done"
    assert len(t.calls) == 1  # 두 번째는 이미 있는 요약을 쓴다
    assert "skillagent" not in sent_text(t)  # 요약에는 프로필을 보내지 않는다
    conn = open_db(path)
    sm = stage3.get_summary(conn, main)
    conn.close()
    assert [(s["evidence_status"], s["pages"]) for s in sm["sentences"]] == [("verified", [3]), ("insufficient", [2])]
    assert "발언" in sm["note"]


def test_recommend_ranks_talks_and_writes_reasons_only_for_ai_allowed(world, tmp_path: Path):
    path, info = world
    uid, talks = info["users"]["attendee"], info["talks"]
    conn = open_db(path)
    with conn:
        blocked_talk = _q.one(conn, "SELECT title, subtitle FROM talk WHERE id = ?", (talks["104-a2"],))
        personal.upsert_profile(conn, uid, topic=blocked_talk["title"], problem=blocked_talk["subtitle"],
                                keywords=blocked_talk["title"].split())
        analysis.add_feedback(conn, uid, "irrelevant", recommended_talk_id=talks["101-a1"])
    conn.close()
    reply = {"reason": "KV 메모리 관리와 관련", "slide_ids": ["talk3/s002", "talk40/s001"]}
    w, t = worker(path, tmp_path, [(200, ok_response(json.dumps(reply, ensure_ascii=False)))] * 5)
    job_id = enqueue(path, uid, "recommend", conference_id=info["conference_id"])
    w.run_once()
    job = job_row(path, job_id)
    assert job["status"] == "done", job["error"]
    conn = open_db(path)
    run = stage3.latest_recommendations(conn, uid, uid, info["conference_id"])
    conn.close()
    items = run["items"]
    assert 2 <= len(items) <= 5 and [i["rank"] for i in items] == list(range(1, len(items) + 1))
    ids = [i["talk_id"] for i in items]
    assert talks["101-a1"] not in ids  # '관심 없음'으로 뺀 발표
    blocked = items[0]  # 자료를 AI에 쓸 수 없어도 초록이 가장 가까우면 맨 위에 온다
    assert blocked["talk_id"] == talks["104-a2"]
    assert blocked["reason_source"] == "none" and blocked["pages"] == []
    assert len(t.calls) == sum(1 for i in items if i["reason_source"] == "ai")
    for i in range(len(t.calls)):
        assert f"[slide_id: talk{talks['104-a2']}/" not in sent_text(t, i)
    assert run["profile"]["topic"] == blocked_talk["title"]


def test_serve_once_recovers_interrupted_jobs_and_clears_heartbeat(world, tmp_path: Path):
    path, info = world
    uid = info["users"]["attendee"]
    stuck = enqueue(path, uid, "summary", talk_id=info["talks"]["101-a3"])
    conn = open_db(path)
    with conn:
        jobs.claim_next(conn)  # 멈춘 작업자가 가져가 놓고 끝내지 못한 작업
    conn.close()
    queued = enqueue(path, uid, "analysis", talk_id=info["talks"]["104-a2"])
    w, _ = worker(path, tmp_path, [])
    assert serve(w, once=True) == 1
    assert job_row(path, stuck)["error"] == jobs.INTERRUPTED
    assert job_row(path, queued)["status"] == "failed"
    conn = open_db(path)
    assert jobs.worker_alive(conn) is False  # 끝나면 생존 기록을 지운다
    conn.close()


def test_talks_without_slides_are_ranked_by_abstract_in_place_of_slides():
    from conflab.live import fuse_talks

    deck_of = {"a/s1": "a", "b/s1": "b", "a/abstract": "a", "b/abstract": "b", "c/abstract": "c"}
    slide_run = [("a/s1", 2.0), ("b/s1", 1.0)]
    abstract_run = [("c/abstract", 3.0), ("a/abstract", 2.0), ("b/abstract", 1.0)]
    assert fuse_talks(slide_run, abstract_run, deck_of) == ["c", "a", "b"]


def _set_material(path: Path, talk_id: int, **cols) -> None:
    conn = open_db(path)
    with conn:
        for k, v in cols.items():
            _q.run(conn, f"UPDATE material SET {k} = ? WHERE talk_id = ?", (v, talk_id))
    conn.close()


def test_private_material_never_reaches_llm_or_other_users(world, tmp_path: Path):
    """AI 처리를 허용했어도 비공개 자료는 볼 수 없는 사람의 분석·추천에 쓰지 않는다 (§3, §4.1)."""
    path, info = world
    uid, talks = info["users"]["attendee"], info["talks"]
    _set_material(path, talks["102-a1"], visibility="private")
    conn = open_db(path)
    with conn:
        personal.upsert_profile(conn, uid, topic="에이전트 프롬프트 구조가 캐시 적중률에 미치는 영향", problem="캐시 적중률",
                                keywords=["프롬프트 구조", "캐시 적중률"])
    conn.close()
    reply = {"reason": "관련", "slide_ids": []}
    w, t = worker(path, tmp_path, [(200, ok_response(json.dumps(reply, ensure_ascii=False)))] * 5)
    a = enqueue(path, uid, "analysis", talk_id=talks["102-a1"])
    r = enqueue(path, uid, "recommend", conference_id=info["conference_id"])
    w.run_once()
    w.run_once()
    assert "볼 수 있는 자료" in job_row(path, a)["error"]
    assert job_row(path, r)["status"] == "done"
    for i in range(len(t.calls)):
        assert "talk11/" not in sent_text(t, i) and "에이전트 프롬프트 구조가 캐시 적중률에 미치는 영향 · " not in sent_text(t, i)
    conn = open_db(path)
    run = stage3.latest_recommendations(conn, uid, uid, info["conference_id"])
    conn.close()
    hidden = [i for i in run["items"] if i["talk_id"] == talks["102-a1"]]
    assert all(i["reason_source"] == "none" and i["pages"] == [] for i in hidden)


def test_gate_is_checked_again_right_before_sending(world, tmp_path: Path):
    """검색하는 동안 AI 처리 허용이 꺼지면 보내지 않는다 (§4.2: 게이트는 LLM 호출 직전)."""
    path, info = world
    main = info["talks"]["101-a1"]

    class TurnsOffDuringRetrieval(LexicalRetriever):
        def rank(self, query, units):
            _set_material(path, main, ai_processing="not_allowed")
            return super().rank(query, units)

    w, t = worker(path, tmp_path, [])
    w.retriever = TurnsOffDuringRetrieval()
    job_id = enqueue(path, info["users"]["attendee"], "analysis", talk_id=main)
    w.run_once()
    assert t.calls == [] and "AI 처리 허용이 꺼져" in job_row(path, job_id)["error"]


def test_replaced_material_is_not_sent(world, tmp_path: Path):
    path, info = world
    main = info["talks"]["101-a1"]

    class ReplacesDuringRetrieval(LexicalRetriever):
        def rank(self, query, units):
            _set_material(path, main, sha256="e" * 64)
            return super().rank(query, units)

    w, t = worker(path, tmp_path, [])
    w.retriever = ReplacesDuringRetrieval()
    job_id = enqueue(path, info["users"]["attendee"], "analysis", talk_id=main)  # 검색 중에 파일이 바뀐다
    w.run_once()
    assert t.calls == [] and "자료가 바뀌었거나" in job_row(path, job_id)["error"]


def test_ctrl_c_during_a_job_marks_it_failed(world, tmp_path: Path):
    path, info = world

    class Stops(LexicalRetriever):
        def rank(self, query, units):
            raise KeyboardInterrupt

    w, _ = worker(path, tmp_path, [])
    w.retriever = Stops()
    job_id = enqueue(path, info["users"]["attendee"], "analysis", talk_id=info["talks"]["101-a1"])
    with pytest.raises(KeyboardInterrupt):
        w.run_once()
    assert job_row(path, job_id)["error"] == jobs.INTERRUPTED


def test_profile_from_request_time_is_used(world, tmp_path: Path):
    path, info = world
    uid = info["users"]["attendee"]
    reply = {"facts": [], "ideas": [], "conditions": [], "follow_ups": []}
    w, t = worker(path, tmp_path, [(200, ok_response(json.dumps(reply)))])
    snap = {"topic": "요청할 때의 주제", "problem": "문제", "keywords": ["k"]}
    job_id = enqueue(path, uid, "analysis", talk_id=info["talks"]["101-a3"], params={"profile": snap})
    w.run_once()
    assert "요청할 때의 주제" in sent_text(t) and "skillagent" not in sent_text(t)
    conn = open_db(path)
    assert analysis.get_analysis(conn, uid, job_row(path, job_id)["result_id"])["profile"] == snap
    conn.close()


def test_retry_is_checked_again_before_it_is_sent(world, tmp_path: Path):
    """첫 요청이 503으로 실패한 뒤 AI 처리 허용이 꺼지면, 재시도는 보내지 않는다."""
    path, info = world
    main = info["talks"]["101-a1"]
    w, t = worker(path, tmp_path, [(503, b'{"error": {"status": "UNAVAILABLE", "message": "busy"}}')])

    def no_wait(_seconds):
        _set_material(path, main, ai_processing="not_allowed")  # 기다리는 동안 발표자가 허용을 끈다

    real_new_llm = w.new_llm

    def new_llm():
        llm = real_new_llm()
        llm.sleep = no_wait
        return llm

    w.new_llm = new_llm
    job_id = enqueue(path, info["users"]["attendee"], "analysis", talk_id=main)
    w.run_once()
    assert len(t.calls) == 1 and "AI 처리 허용이 꺼져" in job_row(path, job_id)["error"]


def test_result_is_not_saved_when_the_job_expired_meanwhile(world, tmp_path: Path):
    path, info = world
    uid = info["users"]["attendee"]
    reply = {"facts": [], "ideas": [{"text": "아이디어", "slide_ids": []}], "conditions": [], "follow_ups": []}

    class ExpiresDuringRetrieval(LexicalRetriever):
        def rank(self, query, units):
            conn = open_db(path)
            with conn:
                _q.run(conn, "UPDATE ai_job SET status = 'failed', error = 'expired' WHERE status = 'running'")
            conn.close()
            return super().rank(query, units)

    w, _ = worker(path, tmp_path, [(200, ok_response(json.dumps(reply, ensure_ascii=False)))])
    w.retriever = ExpiresDuringRetrieval()
    job_id = enqueue(path, uid, "analysis", talk_id=info["talks"]["101-a3"])
    w.run_once()
    conn = open_db(path)
    assert analysis.latest_analysis(conn, uid, info["talks"]["101-a3"]) is None  # 실패로 보인 작업의 결과는 남기지 않는다
    conn.close()
    assert job_row(path, job_id)["error"] == "expired"
