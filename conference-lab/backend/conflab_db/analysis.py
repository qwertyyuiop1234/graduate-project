"""Research-connection analysis results, evidence, and feedback.

Rules enforced here (AGENTS.md §4.4, §4.5, §4.7):
- every fact has at least one evidence with a non-empty quote
- evidence slides belong to the analysed talk and did not fail extraction
- results are never saved to notes automatically (saved_to_note starts at 0)
Whether a quote really appears in the slide is judged by the verifier (sub-project ⑤);
its verdict arrives as evidence_status and is stored as given.
"""
import json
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
    note = (item.get("check_note") or "").strip()[:200] or None
    return {"kind": kind, "text": text, "evidence_status": status, "check_note": note}, pairs


def save_analysis(conn: sqlite3.Connection, user_id: int, talk_id: int, *, gen_mode: str, model_id: str,
                  items: list[dict], temperature: float | None = None, included_notes: bool = False,
                  profile: dict | None = None) -> int:
    """profile: the research profile the result was generated from (live results). None for prepared ones."""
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
        "INSERT INTO analysis(user_id, talk_id, gen_mode, model_id, temperature, included_notes, profile)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (user_id, talk_id, gen_mode, model_id, temperature, int(included_notes),
         None if profile is None else json.dumps(profile, ensure_ascii=False)))
    for position, (item, pairs) in enumerate(normalized):
        item_id = _q.insert(
            conn,
            "INSERT INTO analysis_item(analysis_id, position, kind, text, evidence_status, check_note)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (analysis_id, position, item["kind"], item["text"], item["evidence_status"], item["check_note"]))
        for slide_id, quote in pairs:
            _q.insert(conn, "INSERT INTO analysis_evidence(item_id, slide_id, quote) VALUES (?, ?, ?)",
                      (item_id, slide_id, quote))
    return analysis_id


def get_analysis(conn: sqlite3.Connection, actor_id: int, analysis_id: int) -> dict:
    a = _q.get(conn, "SELECT * FROM analysis WHERE id = ?", (analysis_id,), "analysis")
    if a["user_id"] != actor_id:
        raise PermissionDenied("analysis results are visible only to their owner")
    a["profile"] = None if a.get("profile") is None else json.loads(a["profile"])
    items = _q.many(conn, "SELECT * FROM analysis_item WHERE analysis_id = ? ORDER BY position", (analysis_id,))
    a["items"] = _with_evidence(conn, items)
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


def unmark_saved_to_note(conn: sqlite3.Connection, actor_id: int, item_id: int) -> None:
    """Undo mark_saved_to_note (the user removed the item from their notes)."""
    if _item_owner(conn, item_id) != actor_id:
        raise PermissionDenied("only the owner can change saved analysis items")
    _q.run(conn, "UPDATE analysis_item SET saved_to_note = 0 WHERE id = ?", (item_id,))


def latest_analysis(conn: sqlite3.Connection, user_id: int, talk_id: int) -> dict | None:
    """The user's most recent analysis of this talk, with items and evidence, or None."""
    row = _q.one(conn, "SELECT id FROM analysis WHERE user_id = ? AND talk_id = ? ORDER BY id DESC LIMIT 1",
                 (user_id, talk_id))
    return None if row is None else get_analysis(conn, user_id, row["id"])


def _with_evidence(conn: sqlite3.Connection, items: list[dict]) -> list[dict]:
    for it in items:
        it["evidence"] = _q.many(
            conn,
            "SELECT e.slide_id, sl.page_no, e.quote FROM analysis_evidence e JOIN slide sl ON sl.id = e.slide_id"
            " WHERE e.item_id = ? ORDER BY e.id",
            (it["id"],))
    return items


def saved_items(conn: sqlite3.Connection, user_id: int, talk_id: int) -> list[dict]:
    """Items the user kept (saved_to_note) from any of their analyses of this talk."""
    items = _q.many(
        conn,
        "SELECT i.* FROM analysis_item i JOIN analysis a ON a.id = i.analysis_id"
        " WHERE a.user_id = ? AND a.talk_id = ? AND i.saved_to_note = 1 ORDER BY a.id, i.position",
        (user_id, talk_id))
    return _with_evidence(conn, items)


def item_feedback(conn: sqlite3.Connection, user_id: int, analysis_id: int) -> dict[int, str]:
    """Latest feedback label per item of one analysis: {item_id: label}."""
    rows = _q.many(
        conn,
        "SELECT f.analysis_item_id AS item_id, f.label FROM feedback f"
        " JOIN analysis_item i ON i.id = f.analysis_item_id"
        " WHERE f.user_id = ? AND i.analysis_id = ? ORDER BY f.id",
        (user_id, analysis_id))
    return {r["item_id"]: r["label"] for r in rows}


def dismissed_talks(conn: sqlite3.Connection, user_id: int, conference_id: int) -> list[int]:
    """Talks the user marked as an irrelevant recommendation in this conference."""
    rows = _q.many(
        conn,
        "SELECT DISTINCT f.recommended_talk_id AS talk_id FROM feedback f"
        " JOIN talk t ON t.id = f.recommended_talk_id JOIN session s ON s.id = t.session_id"
        " JOIN room r ON r.id = s.room_id"
        " WHERE f.user_id = ? AND r.conference_id = ? AND f.label = 'irrelevant' ORDER BY f.recommended_talk_id",
        (user_id, conference_id))
    return [r["talk_id"] for r in rows]


_IN_CONFERENCE = (" JOIN talk t ON t.id = a.talk_id JOIN session s ON s.id = t.session_id"
                  " JOIN room r ON r.id = s.room_id")


def saved_items_in_conference(conn: sqlite3.Connection, user_id: int, conference_id: int) -> list[dict]:
    """내 연구 화면: 이 사용자가 이 학회 발표들에서 고른(saved_to_note) 항목. 발표 시작 순, 같은 발표는 결과·위치 순.
    다른 사람의 결과는 user_id 조건으로 처음부터 빠진다 (AGENTS.md §4.3)."""
    items = _q.many(
        conn,
        "SELECT i.*, a.talk_id, a.created_at AS analysis_created_at FROM analysis_item i"
        " JOIN analysis a ON a.id = i.analysis_id" + _IN_CONFERENCE +
        " WHERE a.user_id = ? AND r.conference_id = ? AND i.saved_to_note = 1"
        " ORDER BY t.starts_at, r.code, t.id, a.id, i.position",
        (user_id, conference_id))
    return _with_evidence(conn, items)


def latest_counts_in_conference(conn: sqlite3.Connection, user_id: int, conference_id: int) -> list[dict]:
    """발표마다 이 사용자의 가장 최근 분석 결과의 개수 (내 일정의 '결과 있음 · 사실 3 · AI 제안 5').
    facts = 사실 전체, verified/insufficient = 그중 인용 확인됨/근거 부족, suggestions = 사실이 아닌 항목(AI 제안)."""
    return _q.many(
        conn,
        "SELECT a.id, a.talk_id, a.created_at, a.model_id, a.profile,"
        " count(i.id) AS items,"
        " coalesce(sum(i.kind = 'fact'), 0) AS facts,"
        " coalesce(sum(i.kind = 'fact' AND i.evidence_status = 'verified'), 0) AS verified,"
        " coalesce(sum(i.kind = 'fact' AND i.evidence_status != 'verified'), 0) AS insufficient,"
        " coalesce(sum(i.kind != 'fact'), 0) AS suggestions"
        " FROM analysis a" + _IN_CONFERENCE +
        " LEFT JOIN analysis_item i ON i.analysis_id = a.id"
        " WHERE a.user_id = ? AND r.conference_id = ?"
        " AND a.id = (SELECT max(a2.id) FROM analysis a2 WHERE a2.user_id = a.user_id AND a2.talk_id = a.talk_id)"
        " GROUP BY a.id ORDER BY t.starts_at, r.code, t.id",
        (user_id, conference_id))
