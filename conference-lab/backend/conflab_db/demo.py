"""Real public talks for the midterm demo (AGENTS.md §8, §11).

A "pack" is made by `python -m conflab export-demo` in prototype/. It holds one real
public deck (slide text by source, page images), optionally with a verified
offline pipeline result. import_pack() adds it to an existing conference as
its own room/session/talk; replace_talk() turns an existing (fictional) talk into it
in place (the real program, conflab_api.real_demo --program). Either way the talk is
marked with talk.demo_label so the UI never shows it as fictional. Packs live in
data.nosync/ (not committed: they contain deck text).
"""
import json
import sqlite3

from . import _q, conference, material
from .errors import NotFound, ValidationError

DEMO_ROOM = "105"
DEMO_SESSION = "실제 자료 데모"
REQUIRED = ("label", "talk", "slides")


def ai_processing(pack: dict) -> str:
    # Old packs contain a prepared result and predate this field.
    return pack.get("ai_processing", "allowed" if pack.get("analysis") else "not_allowed")


def _validate(pack: dict) -> None:
    missing = [k for k in REQUIRED if k not in pack]
    if missing:
        raise ValidationError(f"demo pack is missing {missing}")
    if not pack["slides"]:
        raise ValidationError("demo pack has no slides")
    pages = [s["page_no"] for s in pack["slides"]]
    if pages != list(range(1, len(pages) + 1)):
        raise ValidationError("demo pack slides must be pages 1..N in order")
    if ai_processing(pack) not in ("allowed", "not_allowed"):
        raise ValidationError("ai_processing must be allowed or not_allowed")
    if "analysis" in pack and pack["analysis"].get("gen_mode") not in ("a", "b"):
        raise ValidationError("analysis.gen_mode must be 'a' or 'b'")


def import_pack(conn: sqlite3.Connection, actor_id: int, conference_id: int, pack: dict, *,
                starts_at: str, ends_at: str) -> int:
    """Add (or replace) the demo talk. Call inside `with conn:`. Returns the talk id."""
    _validate(pack)
    t = pack["talk"]
    room = _q.one(conn, "SELECT * FROM room WHERE conference_id = ? AND code = ?", (conference_id, DEMO_ROOM))
    if room is None:
        room = conference.add_room(conn, actor_id, conference_id, code=DEMO_ROOM, name=f"{DEMO_ROOM}호", floor="1층",
                                   track="실제 공개 발표자료")
    if room["track"] != "실제 공개 발표자료":
        raise ValidationError(f"{DEMO_ROOM}호는 발표 프로그램에 사용 중입니다.")
    session = _q.one(conn, "SELECT * FROM session WHERE room_id = ? AND starts_at = ? AND name = ?",
                     (room["id"], starts_at, DEMO_SESSION))
    if session is None:
        session = conference.add_session(conn, actor_id, room["id"], name=DEMO_SESSION, starts_at=starts_at, ends_at=ends_at)
    old = _q.one(conn, "SELECT id FROM talk WHERE session_id = ? AND title = ? AND demo_label IS NOT NULL",
                 (session["id"], t["title"]))
    if old is not None:
        replace_talk(conn, actor_id, old["id"], pack)
        return old["id"]
    talk = conference.add_talk(conn, actor_id, session["id"], title=t["title"], subtitle=t.get("subtitle", ""),
                               abstract=t.get("abstract", ""), speaker_name=t.get("speaker_name", ""),
                               starts_at=starts_at, ends_at=ends_at)
    _q.run(conn, "UPDATE talk SET demo_label = ? WHERE id = ?", (pack["label"], talk["id"]))
    _attach(conn, actor_id, talk["id"], pack)
    return talk["id"]


# 가상 발표를 실제 발표로 바꿀 때 지우는 것: 가상 슬라이드에 달린 것 (자료·슬라이드·노트·분석·요약·작업·추천 피드백)과
# 초록 임베딩 (talk을 지우지 않으므로 트리거가 지우지 않는다). 시각·방·세션과 내 일정은 그대로 둔다.
_OLD_TALK_ROWS = (
    "DELETE FROM material WHERE talk_id = ?",
    "DELETE FROM note WHERE talk_id = ?",
    "DELETE FROM analysis WHERE talk_id = ?",
    "DELETE FROM prepared_analysis WHERE talk_id = ?",
    "DELETE FROM talk_summary WHERE talk_id = ?",
    "DELETE FROM ai_job WHERE talk_id = ?",
    "DELETE FROM feedback WHERE recommended_talk_id = ?",
    "DELETE FROM embedding WHERE target_type = 'abstract' AND target_id = ?",
)


def replace_talk(conn: sqlite3.Connection, actor_id: int, talk_id: int, pack: dict) -> None:
    """Turn an existing talk into the pack's real public talk, in place (same id, time and room).

    Call inside `with conn:`. Schedule entries stay, so a talk someone planned to attend is still in their
    schedule; everything tied to the old slides is removed. Running it again with the same pack gives the same result.
    """
    _validate(pack)
    if _q.one(conn, "SELECT id FROM talk WHERE id = ?", (talk_id,)) is None:
        raise NotFound(f"talk {talk_id} not found")
    for sql in _OLD_TALK_ROWS:
        _q.run(conn, sql, (talk_id,))
    t = pack["talk"]
    _q.run(conn, "UPDATE talk SET title = ?, subtitle = ?, abstract = ?, speaker_name = ?, demo_label = ? WHERE id = ?",
           (t["title"], t.get("subtitle", ""), t.get("abstract", ""), t.get("speaker_name", ""), pack["label"], talk_id))
    _attach(conn, actor_id, talk_id, pack)


def _attach(conn: sqlite3.Connection, actor_id: int, talk_id: int, pack: dict) -> None:
    """Material, slides and the prepared result of a pack, for a talk that has none."""
    t = pack["talk"]
    m = material.add_material(conn, actor_id, talk_id, file_path=t.get("source_url", ""), sha256=t.get("sha256", "0" * 64),
                              mime="application/pdf", visibility="attendees_only", ai_processing=ai_processing(pack))
    for s in pack["slides"]:
        slide = material.add_slide(conn, m["id"], s["page_no"], image_path=s.get("image_path"),
                                   extraction_failed=bool(s.get("extraction_failed")))
        if not s.get("extraction_failed"):
            for part in s.get("parts", []):
                if part.get("text", "").strip():
                    material.add_slide_part(conn, slide["id"], part["source"], part["text"])
    material.set_material_status(conn, m["id"], "ready")
    a = pack.get("analysis")
    if a is not None and ai_processing(pack) == "allowed":
        _q.run(conn, "INSERT INTO prepared_analysis(talk_id, model_id, gen_mode, payload) VALUES (?, ?, ?, ?)",
               (talk_id, a["model_id"], a["gen_mode"], json.dumps(a, ensure_ascii=False)))


def prepared(conn: sqlite3.Connection, talk_id: int) -> dict | None:
    row = _q.one(conn, "SELECT * FROM prepared_analysis WHERE talk_id = ?", (talk_id,))
    if row is None:
        return None
    return {"model_id": row["model_id"], "gen_mode": row["gen_mode"], **json.loads(row["payload"])}


def slide_image(conn: sqlite3.Connection, slide_id: int) -> dict:
    row = _q.one(conn, "SELECT id, material_id, image_path FROM slide WHERE id = ?", (slide_id,))
    if row is None:
        raise NotFound(f"slide {slide_id} not found")
    return row
