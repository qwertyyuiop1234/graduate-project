import pytest

from conflab_db import analysis, log, material
from conflab_db.errors import PermissionDenied, ValidationError


@pytest.fixture
def slides(world):
    """Talk A: slide 1 ok, slide 2 failed. Talk B: slide 1 ok."""
    def make(talk, failed_pages=()):
        m = material.add_material(world.conn, world.u["org"], talk, file_path="f.pdf", sha256="0" * 64,
                                  mime="application/pdf", ai_processing="allowed")
        return [material.add_slide(world.conn, m["id"], n, extraction_failed=n in failed_pages)["id"] for n in (1, 2)]
    a1, a2_failed = make(world.ta, failed_pages=(2,))
    b1, _ = make(world.tb)
    return {"a1": a1, "a2_failed": a2_failed, "b1": b1}


def fact(slide_id, quote="공유 prefix가 길수록 TTFT 감소"):
    return {"kind": "fact", "text": "TTFT가 줄어든다", "evidence_status": "verified",
            "evidence": [{"slide_id": slide_id, "quote": quote}]}


def save(world, items, user="attendee"):
    return analysis.save_analysis(world.conn, world.u[user], world.ta, gen_mode="b", model_id="gemini-test",
                                  temperature=0.0, items=items)


def count(conn, table):
    return conn.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]


def test_save_and_read_analysis(world, slides):
    aid = save(world, [
        fact(slides["a1"]),
        {"kind": "idea", "text": "schema 앞부분 고정", "evidence_status": "unverified", "slide_ids": [slides["a1"]]},
        {"kind": "follow_up", "text": "작은 실험", "evidence_status": "insufficient"},
    ])
    a = analysis.get_analysis(world.conn, world.u["attendee"], aid)
    assert [i["kind"] for i in a["items"]] == ["fact", "idea", "follow_up"]
    assert a["items"][0]["evidence"] == [{"slide_id": slides["a1"], "page_no": 1, "quote": "공유 prefix가 길수록 TTFT 감소"}]
    assert a["items"][1]["evidence"] == [{"slide_id": slides["a1"], "page_no": 1, "quote": None}]
    assert all(i["saved_to_note"] == 0 for i in a["items"])


@pytest.mark.parametrize("bad", [
    {"kind": "fact", "text": "근거 없음", "evidence": []},
    {"kind": "fact", "text": "인용 없음", "evidence": [{"slide_id": None, "quote": "x"}]},
    {"kind": "opinion", "text": "x"},
    {"kind": "idea", "text": "  "},
    {"kind": "idea", "text": "x", "evidence_status": "maybe"},
])
def test_invalid_items_rejected_and_nothing_saved(world, slides, bad):
    with pytest.raises(ValidationError):
        save(world, [fact(slides["a1"]), bad])
    assert count(world.conn, "analysis") == 0


def test_fact_quote_required(world, slides):
    with pytest.raises(ValidationError):
        save(world, [fact(slides["a1"], quote="  ")])


def test_evidence_must_come_from_this_talk(world, slides):
    with pytest.raises(ValidationError):
        save(world, [fact(slides["b1"])])


def test_failed_slide_cannot_be_evidence(world, slides):
    with pytest.raises(ValidationError):
        save(world, [fact(slides["a2_failed"])])


def test_duplicate_evidence_rejected(world, slides):
    item = fact(slides["a1"])
    item["evidence"] = item["evidence"] * 2
    with pytest.raises(ValidationError):
        save(world, [item])


def test_analysis_is_private(world, slides):
    aid = save(world, [fact(slides["a1"])])
    with pytest.raises(PermissionDenied):
        analysis.get_analysis(world.conn, world.u["org"], aid)


def test_mark_saved_to_note_owner_only(world, slides):
    aid = save(world, [fact(slides["a1"])])
    item_id = analysis.get_analysis(world.conn, world.u["attendee"], aid)["items"][0]["id"]
    with pytest.raises(PermissionDenied):
        analysis.mark_saved_to_note(world.conn, world.u["org"], item_id)
    analysis.mark_saved_to_note(world.conn, world.u["attendee"], item_id)
    assert analysis.get_analysis(world.conn, world.u["attendee"], aid)["items"][0]["saved_to_note"] == 1


def test_feedback_targets(world, slides):
    me = world.u["attendee"]
    aid = save(world, [fact(slides["a1"])])
    item_id = analysis.get_analysis(world.conn, me, aid)["items"][0]["id"]
    analysis.add_feedback(world.conn, me, "wrong_evidence", analysis_item_id=item_id)
    analysis.add_feedback(world.conn, me, "useful", recommended_talk_id=world.tb)
    assert count(world.conn, "feedback") == 2
    with pytest.raises(ValidationError):
        analysis.add_feedback(world.conn, me, "useful")
    with pytest.raises(ValidationError):
        analysis.add_feedback(world.conn, me, "useful", analysis_item_id=item_id, recommended_talk_id=world.tb)
    with pytest.raises(ValidationError):
        analysis.add_feedback(world.conn, me, "love", recommended_talk_id=world.tb)
    with pytest.raises(PermissionDenied):
        analysis.add_feedback(world.conn, world.u["org"], "useful", analysis_item_id=item_id)


def test_log_event_stores_json(world):
    eid = log.log_event(world.conn, world.u["attendee"], "schedule_saved", {"talk_id": world.ta, "elapsed_ms": 1200})
    row = world.conn.execute("SELECT event, payload FROM event_log WHERE id = ?", (eid,)).fetchone()
    assert row == {"event": "schedule_saved", "payload": f'{{"talk_id": {world.ta}, "elapsed_ms": 1200}}'}


@pytest.mark.parametrize("payload", [{"body": "노트"}, {"meta": {"text": "x"}}, {"items": [{"note": "x"}]}])
def test_log_event_rejects_note_content(world, payload):
    with pytest.raises(ValidationError):
        log.log_event(world.conn, world.u["attendee"], "note_saved", payload)
