"""Read-side queries the web screen needs: latest result, saved items, feedback state, dismissed recommendations."""
import pytest

from conflab_db import analysis, material
from conflab_db.errors import PermissionDenied


@pytest.fixture
def slide(world):
    m = material.add_material(world.conn, world.u["org"], world.ta, file_path="f.pdf", sha256="0" * 64,
                              mime="application/pdf", ai_processing="allowed")
    return material.add_slide(world.conn, m["id"], 1)["id"]


def run(world, slide, text="첫 결과"):
    return analysis.save_analysis(world.conn, world.u["attendee"], world.ta, gen_mode="a", model_id="mock", items=[
        {"kind": "fact", "text": text, "evidence_status": "verified",
         "evidence": [{"slide_id": slide, "quote": "인용"}]},
        {"kind": "idea", "text": "아이디어", "slide_ids": [slide]},
    ])


def test_latest_analysis_returns_newest_or_none(world, slide):
    assert analysis.latest_analysis(world.conn, world.u["attendee"], world.ta) is None
    run(world, slide, "첫 결과")
    second = run(world, slide, "두 번째 결과")
    latest = analysis.latest_analysis(world.conn, world.u["attendee"], world.ta)
    assert latest["id"] == second
    assert latest["items"][0]["text"] == "두 번째 결과"
    assert latest["items"][0]["evidence"][0]["page_no"] == 1


def test_latest_analysis_is_per_user(world, slide):
    run(world, slide)
    assert analysis.latest_analysis(world.conn, world.u["outsider"], world.ta) is None


def test_saved_items_and_unmark(world, slide):
    aid = run(world, slide)
    fact_id, idea_id = [i["id"] for i in analysis.get_analysis(world.conn, world.u["attendee"], aid)["items"]]
    analysis.mark_saved_to_note(world.conn, world.u["attendee"], idea_id)
    saved = analysis.saved_items(world.conn, world.u["attendee"], world.ta)
    assert [i["id"] for i in saved] == [idea_id]
    assert saved[0]["evidence"][0]["page_no"] == 1
    analysis.unmark_saved_to_note(world.conn, world.u["attendee"], idea_id)
    assert analysis.saved_items(world.conn, world.u["attendee"], world.ta) == []
    with pytest.raises(PermissionDenied):
        analysis.unmark_saved_to_note(world.conn, world.u["outsider"], fact_id)


def test_saved_items_are_private(world, slide):
    aid = run(world, slide)
    item = analysis.get_analysis(world.conn, world.u["attendee"], aid)["items"][0]["id"]
    analysis.mark_saved_to_note(world.conn, world.u["attendee"], item)
    assert analysis.saved_items(world.conn, world.u["outsider"], world.ta) == []


def test_item_feedback_keeps_latest_label(world, slide):
    aid = run(world, slide)
    item = analysis.get_analysis(world.conn, world.u["attendee"], aid)["items"][0]["id"]
    assert analysis.item_feedback(world.conn, world.u["attendee"], aid) == {}
    analysis.add_feedback(world.conn, world.u["attendee"], "useful", analysis_item_id=item)
    analysis.add_feedback(world.conn, world.u["attendee"], "wrong_evidence", analysis_item_id=item)
    assert analysis.item_feedback(world.conn, world.u["attendee"], aid) == {item: "wrong_evidence"}


def test_dismissed_talks(world):
    assert analysis.dismissed_talks(world.conn, world.u["attendee"], world.conf) == []
    analysis.add_feedback(world.conn, world.u["attendee"], "irrelevant", recommended_talk_id=world.tb)
    analysis.add_feedback(world.conn, world.u["attendee"], "useful", recommended_talk_id=world.tc)
    assert analysis.dismissed_talks(world.conn, world.u["attendee"], world.conf) == [world.tb]
    assert analysis.dismissed_talks(world.conn, world.u["outsider"], world.conf) == []
