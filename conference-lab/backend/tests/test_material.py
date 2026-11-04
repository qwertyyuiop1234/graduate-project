import pytest

from conflab_db import material
from conflab_db.errors import PermissionDenied, ValidationError

SHA = "0" * 64


def add(world, talk=None, actor="org", **kw):
    return material.add_material(world.conn, world.u[actor], talk or world.ta,
                                 file_path="f.pdf", sha256=SHA, mime="application/pdf", **kw)


def ready_material(world, pages, **kw):
    """pages: list of (extraction_failed, [(source, text), ...])."""
    m = add(world, ai_processing="allowed", **kw)
    for no, (failed, parts) in enumerate(pages, start=1):
        s = material.add_slide(world.conn, m["id"], no, extraction_failed=failed)
        for source, text in parts:
            material.add_slide_part(world.conn, s["id"], source, text)
    material.set_material_status(world.conn, m["id"], "ready")
    return m


def test_speaker_uploads_with_safe_defaults(world):
    m = add(world, actor="speaker")
    assert (m["visibility"], m["ai_processing"], m["status"]) == ("attendees_only", "not_allowed", "uploaded")
    assert m["uploaded_by"] == world.u["speaker"]


@pytest.mark.parametrize("who", ["attendee", "host_b", "outsider"])
def test_others_cannot_upload(world, who):
    with pytest.raises(PermissionDenied):
        add(world, actor=who)


def test_policy_change_permissions_and_validation(world):
    m = add(world)
    out = material.set_material_policy(world.conn, world.u["host_a"], m["id"], visibility="public", ai_processing="allowed")
    assert (out["visibility"], out["ai_processing"]) == ("public", "allowed")
    with pytest.raises(PermissionDenied):
        material.set_material_policy(world.conn, world.u["host_b"], m["id"], visibility="private")
    with pytest.raises(ValidationError):
        material.set_material_policy(world.conn, world.u["org"], m["id"], ai_processing="maybe")


def test_slide_part_tier_comes_from_source(world):
    m = add(world)
    s = material.add_slide(world.conn, m["id"], 1)
    assert material.add_slide_part(world.conn, s["id"], "ocr", "글자")["tier"] == "T2"
    assert material.add_slide_part(world.conn, s["id"], "vlm", "그림 설명")["tier"] == "T3"
    with pytest.raises(ValidationError):
        material.add_slide_part(world.conn, s["id"], "magic", "x")


def test_failed_slide_cannot_get_text(world):
    m = add(world)
    s = material.add_slide(world.conn, m["id"], 1, extraction_failed=True)
    with pytest.raises(ValidationError):
        material.add_slide_part(world.conn, s["id"], "text_layer", "x")


@pytest.mark.parametrize("visibility,who,expected", [
    ("public", None, True),
    ("public", "outsider", True),
    ("attendees_only", None, False),
    ("attendees_only", "outsider", False),
    ("attendees_only", "attendee", True),
    ("attendees_only", "host_b", True),
    ("private", "attendee", False),
    ("private", "host_b", False),
    ("private", "host_a", True),
    ("private", "speaker", True),
    ("private", "org", True),
])
def test_can_view_material(world, visibility, who, expected):
    m = add(world, visibility=visibility)
    uid = world.u[who] if who else None
    assert material.can_view_material(world.conn, uid, m["id"]) is expected


def test_list_materials_and_slides_respect_visibility(world):
    m = ready_material(world, [(False, [("text_layer", "배경")])], visibility="private")
    assert material.list_materials(world.conn, world.u["attendee"], world.ta) == []
    assert [x["id"] for x in material.list_materials(world.conn, world.u["speaker"], world.ta)] == [m["id"]]
    slides = material.list_slides(world.conn, world.u["speaker"], m["id"])
    assert slides[0]["parts"] == [{"source": "text_layer", "tier": "T1", "text": "배경"}]
    with pytest.raises(PermissionDenied):
        material.list_slides(world.conn, world.u["attendee"], m["id"])


def test_ai_gate_no_material(world):
    assert material.ai_usable_slides(world.conn, world.ta) == {"slides": [], "reason": "no_material"}


def test_ai_gate_blocks_not_allowed_even_if_public(world):
    m = add(world, visibility="public")
    s = material.add_slide(world.conn, m["id"], 1)
    material.add_slide_part(world.conn, s["id"], "text_layer", "x")
    material.set_material_status(world.conn, m["id"], "ready")
    assert material.ai_usable_slides(world.conn, world.ta) == {"slides": [], "reason": "ai_not_allowed"}


def test_ai_gate_waits_for_ready(world):
    add(world, ai_processing="allowed")
    assert material.ai_usable_slides(world.conn, world.ta)["reason"] == "not_ready"


def test_ai_gate_skips_failed_slides_and_separates_t3(world):
    ready_material(world, [
        (False, [("text_layer", "배경"), ("vlm", "막대 그래프")]),
        (True, []),
        (False, [("ocr", "결과 표")]),
    ])
    out = material.ai_usable_slides(world.conn, world.ta)
    assert out["reason"] is None
    assert [s["page_no"] for s in out["slides"]] == [1, 3]
    first = out["slides"][0]
    assert first["parts"] == [{"source": "text_layer", "tier": "T1", "text": "배경"}]
    assert first["weak_parts"] == [{"source": "vlm", "tier": "T3", "text": "막대 그래프"}]


def test_ai_gate_all_slides_failed(world):
    ready_material(world, [(True, []), (True, [])])
    assert material.ai_usable_slides(world.conn, world.ta) == {"slides": [], "reason": "no_usable_slides"}
