"""Research-connection analysis results, evidence, and feedback.

Rules enforced here (AGENTS.md §4.4, §4.5, §4.7):
- every fact has at least one evidence with a non-empty quote
- evidence slides belong to the analysed talk and did not fail extraction
- results are never saved to notes automatically (saved_to_note starts at 0)
Whether a quote really appears in the slide is judged by the verifier (sub-project ⑤);
its verdict arrives as evidence_status and is stored as given.
"""
import sqlite3

from . import _q
from .conference import get_talk
from .errors import PermissionDenied, ValidationError

KINDS = ("fact", "idea", "condition", "follow_up")
EVIDENCE_STATUS = ("verified", "insufficient", "unverified")
LABELS = ("useful", "wrong_evidence", "irrelevant")
GEN_MODES = ("a", "b")


def _normalize(item: dict, talk_slides: dict[int, int]) -> tuple[dict, list[tuple[int, str | None]]]:
    kind = item.get("kind")
    if kind not in KINDS:
        raise ValidationError(f"kind must be one of {KINDS}: {kind!r}")
    text = (item.get("text") or "").strip()
    if not text:
        raise ValidationError("item text is required")
    status = item.get("evidence_status", "unverified")
    if status not in EVIDENCE_STATUS:
        raise ValidationError(f"evidence_status must be one of {EVIDENCE_STATUS}: {status!r}")
    if kind == "fact":
        evidence = item.get("evidence") or []
        if not evidence:
            raise ValidationError("a fact needs at least one evidence slide")
        pairs = []
        for ev in evidence:
            quote = (ev.get("quote") or "").strip()
            if not quote:
                raise ValidationError("fact evidence needs a quote")
            pairs.append((ev.get("slide_id"), quote))
    else:
        pairs = [(sid, None) for sid in item.get("slide_ids", [])]
    for slide_id, _ in pairs:
        if slide_id not in talk_slides:
            raise ValidationError(f"slide {slide_id} is not part of this talk")
        if talk_slides[slide_id]:
            raise ValidationError(f"slide {slide_id} failed extraction and cannot be evidence")
    if len(set(pairs)) != len(pairs):
        raise ValidationError("duplicate evidence in one item")
    return {"kind": kind, "text": text, "evidence_status": status}, pairs


def save_analysis(conn: sqlite3.Connection, user_id: int, talk_id: int, *, gen_mode: str, model_id: str,
                  items: list[dict], temperature: float | None = None, included_notes: bool = False) -> int:
    get_talk(conn, talk_id)
    if gen_mode not in GEN_MODES:
        raise ValidationError(f"gen_mode must be one of {GEN_MODES}: {gen_mode!r}")
    talk_slides = {
        r["id"]: r["extraction_failed"]
        for r in _q.many(conn, "SELECT sl.id, sl.extraction_failed FROM slide sl"
                               " JOIN material m ON m.id = sl.material_id WHERE m.talk_id = ?", (talk_id,))
    }
    normalized = [_normalize(item, talk_slides) for item in items]
    analysis_id = _q.insert(
        conn,
        "INSERT INTO analysis(user_id, talk_id, gen_mode, model_id, temperature, included_notes) VALUES (?, ?, ?, ?, ?, ?)",
        (user_id, talk_id, gen_mode, model_id, temperature, int(included_notes)))
    for position, (item, pairs) in enumerate(normalized):
        item_id = _q.insert(
            conn,
            "INSERT INTO analysis_item(analysis_id, position, kind, text, evidence_status) VALUES (?, ?, ?, ?, ?)",
            (analysis_id, position, item["kind"], item["text"], item["evidence_status"]))
        for slide_id, quote in pairs:
            _q.insert(conn, "INSERT INTO analysis_evidence(item_id, slide_id, quote) VALUES (?, ?, ?)",
                      (item_id, slide_id, quote))
    return analysis_id


def get_analysis(conn: sqlite3.Connection, actor_id: int, analysis_id: int) -> dict:
    a = _q.get(conn, "SELECT * FROM analysis WHERE id = ?", (analysis_id,), "analysis")
    if a["user_id"] != actor_id:
        raise PermissionDenied("analysis results are visible only to their owner")
    items = _q.many(conn, "SELECT * FROM analysis_item WHERE analysis_id = ? ORDER BY position", (analysis_id,))
    for it in items:
        it["evidence"] = _q.many(
            conn,
            "SELECT e.slide_id, sl.page_no, e.quote FROM analysis_evidence e JOIN slide sl ON sl.id = e.slide_id"
            " WHERE e.item_id = ? ORDER BY e.id",
            (it["id"],))
    a["items"] = items
    return a


def _item_owner(conn: sqlite3.Connection, item_id: int) -> int:
    return _q.get(conn, "SELECT a.user_id FROM analysis_item i JOIN analysis a ON a.id = i.analysis_id WHERE i.id = ?",
                  (item_id,), "analysis_item")["user_id"]


def mark_saved_to_note(conn: sqlite3.Connection, actor_id: int, item_id: int) -> None:
    """Record that the user chose to keep this item after checking its evidence."""
    if _item_owner(conn, item_id) != actor_id:
        raise PermissionDenied("only the owner can save analysis items")
    _q.run(conn, "UPDATE analysis_item SET saved_to_note = 1 WHERE id = ?", (item_id,))


def add_feedback(conn: sqlite3.Connection, user_id: int, label: str, *, analysis_item_id: int | None = None,
                 recommended_talk_id: int | None = None) -> int:
    if label not in LABELS:
        raise ValidationError(f"label must be one of {LABELS}: {label!r}")
    if (analysis_item_id is None) == (recommended_talk_id is None):
        raise ValidationError("give exactly one of analysis_item_id or recommended_talk_id")
    if analysis_item_id is not None and _item_owner(conn, analysis_item_id) != user_id:
        raise PermissionDenied("feedback on an analysis item is limited to its owner")
    if recommended_talk_id is not None:
        get_talk(conn, recommended_talk_id)
    return _q.insert(
        conn, "INSERT INTO feedback(user_id, analysis_item_id, recommended_talk_id, label) VALUES (?, ?, ?, ?)",
        (user_id, analysis_item_id, recommended_talk_id, label))
