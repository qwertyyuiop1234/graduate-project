import pytest

from conflab_db import material, personal
from conflab_db.errors import PermissionDenied, ValidationError


def slides_for(world, talk, pages):
    m = material.add_material(world.conn, world.u["org"], talk, file_path="f.pdf", sha256="0" * 64, mime="application/pdf")
    return [material.add_slide(world.conn, m["id"], n)["id"] for n in range(1, pages + 1)]


def test_profile_round_trip(world):
    me = world.u["attendee"]
    assert personal.get_profile(world.conn, me, me) is None
    personal.upsert_profile(world.conn, me, topic="kv cache reuse", problem="skill schema", keywords=["kv cache", " llm ", ""])
    p = personal.upsert_profile(world.conn, me, topic="kv cache reuse", problem="새 문제", keywords=["kv cache", "llm"])
    assert (p["problem"], p["keywords"]) == ("새 문제", ["kv cache", "llm"])


def test_profile_keywords_cleaned(world):
    me = world.u["attendee"]
    p = personal.upsert_profile(world.conn, me, topic="t", problem="p", keywords=["kv cache", " llm ", ""])
    assert p["keywords"] == ["kv cache", "llm"]


def test_profile_is_private(world):
    me = world.u["attendee"]
    personal.upsert_profile(world.conn, me, topic="t", problem="p", keywords=[])
    with pytest.raises(PermissionDenied):
        personal.get_profile(world.conn, world.u["org"], me)


def test_profile_keywords_must_be_list_of_strings(world):
    with pytest.raises(ValidationError):
        personal.upsert_profile(world.conn, world.u["attendee"], topic="t", problem="p", keywords="kv cache")


def test_schedule_conflicts_between_rooms(world):
    me = world.u["attendee"]
    for t in (world.ta, world.tb, world.tc):
        personal.save_schedule(world.conn, me, t)
    items = {i["talk_id"]: i for i in personal.my_schedule(world.conn, me, world.conf)}
    assert items[world.ta]["conflicts"] == [world.tb]
    assert items[world.tb]["conflicts"] == [world.ta]
    assert items[world.tc]["conflicts"] == []
    assert items[world.ta]["room_code"] == "101"


def test_material_only_does_not_conflict(world):
    me = world.u["attendee"]
    personal.save_schedule(world.conn, me, world.ta)
    personal.save_schedule(world.conn, me, world.tb, "material_only")
    items = {i["talk_id"]: i for i in personal.my_schedule(world.conn, me, world.conf)}
    assert items[world.ta]["conflicts"] == [] and items[world.tb]["conflicts"] == []
    assert items[world.tb]["status"] == "material_only"


def test_save_schedule_twice_updates_status_and_remove_works(world):
    me = world.u["attendee"]
    personal.save_schedule(world.conn, me, world.ta)
    personal.save_schedule(world.conn, me, world.ta, "material_only")
    assert [i["status"] for i in personal.my_schedule(world.conn, me, world.conf)] == ["material_only"]
    personal.remove_schedule(world.conn, me, world.ta)
    assert personal.my_schedule(world.conn, me, world.conf) == []
    with pytest.raises(ValidationError):
        personal.save_schedule(world.conn, me, world.ta, "maybe")


def test_slide_note_and_talk_memo(world):
    me = world.u["attendee"]
    s1, s2 = slides_for(world, world.ta, 2)
    personal.upsert_note(world.conn, me, world.ta, "슬라이드 2 메모", slide_id=s2)
    personal.upsert_note(world.conn, me, world.ta, "전체 메모")
    personal.upsert_note(world.conn, me, world.ta, "슬라이드 1 메모", slide_id=s1)
    notes = personal.list_notes(world.conn, me, me, world.ta)
    assert [(n["page_no"], n["body"]) for n in notes] == [(None, "전체 메모"), (1, "슬라이드 1 메모"), (2, "슬라이드 2 메모")]


def test_upsert_note_updates_in_place_and_empty_deletes(world):
    me = world.u["attendee"]
    (s1,) = slides_for(world, world.ta, 1)
    first = personal.upsert_note(world.conn, me, world.ta, "v1", slide_id=s1)
    second = personal.upsert_note(world.conn, me, world.ta, "v2", slide_id=s1)
    assert first["id"] == second["id"] and second["body"] == "v2"
    assert personal.upsert_note(world.conn, me, world.ta, "   ", slide_id=s1) is None
    assert personal.list_notes(world.conn, me, me, world.ta) == []


def test_note_slide_must_belong_to_talk(world):
    (other_slide,) = slides_for(world, world.tb, 1)
    with pytest.raises(ValidationError):
        personal.upsert_note(world.conn, world.u["attendee"], world.ta, "x", slide_id=other_slide)


def test_notes_are_private(world):
    me = world.u["attendee"]
    personal.upsert_note(world.conn, me, world.ta, "비밀")
    with pytest.raises(PermissionDenied):
        personal.list_notes(world.conn, world.u["org"], me, world.ta)
