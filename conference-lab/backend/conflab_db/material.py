"""Presentation materials, slides, viewing rules, and the AI gate.

ai_usable_slides is the only function that hands slide text to AI code
(AGENTS.md §4.1, §4.2). LLM callers must go through it.
"""
import sqlite3

from . import _q, auth
from .conference import get_talk
from .errors import PermissionDenied, ValidationError

VISIBILITY = ("public", "attendees_only", "private")
AI_PROCESSING = ("allowed", "not_allowed")
STATUS = ("uploaded", "extracting", "ready", "failed")
TIER_OF_SOURCE = {"text_layer": "T1", "pptx": "T1", "notes": "T1", "ocr": "T2", "vlm": "T3"}

# 게이트가 AI 처리를 막은 이유별 안내 (ai_usable_slides의 reason). API와 작업자가 같은 문구를 쓴다
GATE_MESSAGES = {
    "no_material": "근거 자료 없음: 이 발표에는 올라온 자료가 없음",
    "ai_not_allowed": "근거 자료 없음: 발표자가 이 자료의 AI 처리를 허용하지 않음",
    "not_ready": "근거 자료 없음: 자료 처리가 아직 끝나지 않음",
    "no_usable_slides": "근거 자료 없음: 텍스트를 추출한 슬라이드가 없음",
    "not_viewable": "근거 자료 없음: 볼 수 있는 자료 중 AI 처리를 허용한 자료가 없음",
    "private_only": "근거 자료 없음: 참가자 모두가 볼 수 있는 자료 중 AI 처리를 허용한 자료가 없음",
    None: "근거 자료 없음: 이 발표 자료는 분석에 쓸 수 없음",
}


def _choice(value: str, allowed: tuple[str, ...], what: str) -> None:
    if value not in allowed:
        raise ValidationError(f"{what} must be one of {allowed}: {value!r}")


def add_material(conn: sqlite3.Connection, actor_id: int, talk_id: int, *, file_path: str, sha256: str, mime: str,
                 visibility: str = "attendees_only", ai_processing: str = "not_allowed") -> dict:
    get_talk(conn, talk_id)
    if not auth.can_edit_talk(conn, actor_id, talk_id):
        raise PermissionDenied("only the organizer, the session host, or the speaker can upload materials")
    _choice(visibility, VISIBILITY, "visibility")
    _choice(ai_processing, AI_PROCESSING, "ai_processing")
    material_id = _q.insert(
        conn,
        "INSERT INTO material(talk_id, file_path, sha256, mime, visibility, ai_processing, uploaded_by)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (talk_id, file_path, sha256, mime, visibility, ai_processing, actor_id))
    return get_material(conn, material_id)


def get_material(conn: sqlite3.Connection, material_id: int) -> dict:
    return _q.get(conn, "SELECT * FROM material WHERE id = ?", (material_id,), "material")


def set_material_policy(conn: sqlite3.Connection, actor_id: int, material_id: int, *,
                        visibility: str | None = None, ai_processing: str | None = None) -> dict:
    m = get_material(conn, material_id)
    if not auth.can_edit_talk(conn, actor_id, m["talk_id"]):
        raise PermissionDenied("only the organizer, the session host, or the speaker can change material settings")
    if visibility is not None:
        _choice(visibility, VISIBILITY, "visibility")
        _q.run(conn, "UPDATE material SET visibility = ? WHERE id = ?", (visibility, material_id))
    if ai_processing is not None:
        _choice(ai_processing, AI_PROCESSING, "ai_processing")
        _q.run(conn, "UPDATE material SET ai_processing = ? WHERE id = ?", (ai_processing, material_id))
    return get_material(conn, material_id)


def set_material_status(conn: sqlite3.Connection, material_id: int, status: str) -> None:
    """Called by the extraction job (sub-project ②). No actor check: background work."""
    get_material(conn, material_id)
    _choice(status, STATUS, "status")
    _q.run(conn, "UPDATE material SET status = ? WHERE id = ?", (status, material_id))


def add_slide(conn: sqlite3.Connection, material_id: int, page_no: int, *,
              image_path: str | None = None, extraction_failed: bool = False) -> dict:
    get_material(conn, material_id)
    slide_id = _q.insert(conn, "INSERT INTO slide(material_id, page_no, image_path, extraction_failed) VALUES (?, ?, ?, ?)",
                         (material_id, page_no, image_path, int(extraction_failed)))
    return _q.get(conn, "SELECT * FROM slide WHERE id = ?", (slide_id,), "slide")


def add_slide_part(conn: sqlite3.Connection, slide_id: int, source: str, text: str) -> dict:
    tier = TIER_OF_SOURCE.get(source)
    if tier is None:
        raise ValidationError(f"source must be one of {tuple(TIER_OF_SOURCE)}: {source!r}")
    slide = _q.get(conn, "SELECT * FROM slide WHERE id = ?", (slide_id,), "slide")
    if slide["extraction_failed"]:
        raise ValidationError("cannot add text to a slide marked extraction_failed")
    part_id = _q.insert(conn, "INSERT INTO slide_part(slide_id, source, tier, text) VALUES (?, ?, ?, ?)",
                        (slide_id, source, tier, text))
    return _q.get(conn, "SELECT * FROM slide_part WHERE id = ?", (part_id,), "slide_part")


def can_view_material(conn: sqlite3.Connection, user_id: int | None, material_id: int) -> bool:
    m = _q.get(
        conn,
        "SELECT m.visibility, m.talk_id, r.conference_id FROM material m"
        " JOIN talk t ON t.id = m.talk_id JOIN session s ON s.id = t.session_id JOIN room r ON r.id = s.room_id"
        " WHERE m.id = ?",
        (material_id,), "material")
    if m["visibility"] == "public":
        return True
    if user_id is None:
        return False
    if m["visibility"] == "attendees_only":
        return bool(auth.roles_of(conn, user_id, m["conference_id"]))
    return auth.can_edit_talk(conn, user_id, m["talk_id"])


def list_materials(conn: sqlite3.Connection, user_id: int | None, talk_id: int) -> list[dict]:
    get_talk(conn, talk_id)
    rows = _q.many(conn, "SELECT * FROM material WHERE talk_id = ? ORDER BY id", (talk_id,))
    return [m for m in rows if can_view_material(conn, user_id, m["id"])]


def _parts(conn: sqlite3.Connection, slide_id: int) -> list[dict]:
    return _q.many(conn, "SELECT source, tier, text FROM slide_part WHERE slide_id = ? ORDER BY id", (slide_id,))


def list_slides(conn: sqlite3.Connection, user_id: int | None, material_id: int) -> list[dict]:
    """Slides for the viewer. Not for AI use: use ai_usable_slides for that."""
    if not can_view_material(conn, user_id, material_id):
        raise PermissionDenied("you cannot view this material")
    slides = _q.many(conn, "SELECT * FROM slide WHERE material_id = ? ORDER BY page_no", (material_id,))
    for s in slides:
        s["parts"] = _parts(conn, s["id"])
    return slides


def ai_usable_slides(conn: sqlite3.Connection, talk_id: int) -> dict:
    """Slide text that AI code may use for this talk.

    Only materials with ai_processing='allowed' and status='ready', only slides
    that did not fail extraction. T1/T2 text goes in parts (usable as fact
    evidence); T3 VLM descriptions go in weak_parts (hints only).
    """
    get_talk(conn, talk_id)
    materials = _q.many(conn, "SELECT id, ai_processing, status FROM material WHERE talk_id = ? ORDER BY id", (talk_id,))
    if not materials:
        return {"slides": [], "reason": "no_material"}
    allowed = [m for m in materials if m["ai_processing"] == "allowed"]
    if not allowed:
        return {"slides": [], "reason": "ai_not_allowed"}
    ready = [m for m in allowed if m["status"] == "ready"]
    if not ready:
        return {"slides": [], "reason": "not_ready"}
    slides = []
    for m in ready:
        rows = _q.many(conn, "SELECT id, page_no FROM slide WHERE material_id = ? AND extraction_failed = 0"
                             " ORDER BY page_no", (m["id"],))
        for s in rows:
            parts = _parts(conn, s["id"])
            slides.append({
                "slide_id": s["id"],
                "material_id": m["id"],
                "page_no": s["page_no"],
                "parts": [p for p in parts if p["tier"] != "T3"],
                "weak_parts": [p for p in parts if p["tier"] == "T3"],
            })
    if not slides:
        return {"slides": [], "reason": "no_usable_slides"}
    return {"slides": slides, "reason": None}


def ai_usable_material(conn: sqlite3.Connection, talk_id: int, *, viewer_id: int | None = None,
                       shared: bool = False) -> dict:
    """The one material AI work for this request may use, with its usable slides.

    AI results quote slide text back to people, so on top of the AI gate (ai_usable_slides):
    - viewer_id: only materials that user may view (their own analysis, recommendations)
    - shared: only materials every member may view, never 'private' (a summary all members see)
    Order: non-private materials first (lowest id), then private ones, so every viewer of a non-private
    material gets the same one (and the shared summary); the talk page shows the same one first.
    Returns {"material", "slides", "reason"}; reason None means usable.
    """
    gate = ai_usable_slides(conn, talk_id)
    if gate["reason"] is not None:
        return {"material": None, "slides": [], "reason": gate["reason"]}
    by_material: dict[int, list[dict]] = {}
    for s in gate["slides"]:
        by_material.setdefault(s["material_id"], []).append(s)
    candidates = sorted((get_material(conn, mid) for mid in by_material), key=lambda m: (m["visibility"] == "private", m["id"]))
    for m in candidates:
        material_id = m["id"]
        if shared and m["visibility"] == "private":
            continue
        if viewer_id is not None and not can_view_material(conn, viewer_id, material_id):
            continue
        return {"material": m, "slides": by_material[material_id], "reason": None}
    return {"material": None, "slides": [], "reason": "private_only" if shared else "not_viewable"}
