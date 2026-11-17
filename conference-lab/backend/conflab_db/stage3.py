"""Stored results of the two stage-3 features (AGENTS.md §1 flow steps 1 and 3, §4.8, §5).

- talk summary: one per talk, built only from the slides and the abstract, so it does not
  depend on who asked. Sentences carry evidence pages and a quote-check status.
- recommendation run: per user and conference. Keeps the profile it was made from, so the
  screen can say when the profile changed since.
"""
import json
import sqlite3

from . import _q
from .errors import ValidationError
from .personal import _own

SUMMARY_STATUS = ("verified", "insufficient")


def save_summary(conn: sqlite3.Connection, talk_id: int, *, model_id: str, payload: dict) -> None:
    """payload["material_id"]: the material the summary was made from (must belong to the talk, not private)."""
    sentences = payload.get("sentences")
    if not isinstance(sentences, list) or not sentences:
        raise ValidationError("a summary needs at least one sentence")
    m = _q.one(conn, "SELECT * FROM material WHERE id = ? AND talk_id = ?", (payload.get("material_id"), talk_id))
    if m is None:
        raise ValidationError("a summary must name the material of this talk it was made from")
    if m["visibility"] == "private":
        raise ValidationError("a summary every member sees cannot come from a private material")
    pages = {r["page_no"] for r in _q.many(conn, "SELECT page_no FROM slide WHERE material_id = ? AND extraction_failed = 0",
                                           (m["id"],))}
    for s in sentences:
        if not (s.get("text") or "").strip():
            raise ValidationError("summary sentence text is required")
        if s.get("evidence_status") not in SUMMARY_STATUS:
            raise ValidationError(f"evidence_status must be one of {SUMMARY_STATUS}")
        if any(p not in pages for p in s.get("pages", [])):
            raise ValidationError("summary evidence must be a usable slide of that material")
    payload = {**payload, "material_sha256": m["sha256"]}
    _q.run(conn, "INSERT INTO talk_summary(talk_id, model_id, payload) VALUES (?, ?, ?)"
                 " ON CONFLICT(talk_id) DO UPDATE SET model_id = excluded.model_id, payload = excluded.payload,"
                 " created_at = strftime('%Y-%m-%dT%H:%M:%S', 'now')",
           (talk_id, model_id, json.dumps(payload, ensure_ascii=False)))


def get_summary(conn: sqlite3.Connection, talk_id: int, material: dict | None = None) -> dict | None:
    """The stored summary. With material: only if it was made from that exact material (same id and file hash),
    so a replaced deck or a summary of another material never shows up."""
    row = _q.one(conn, "SELECT * FROM talk_summary WHERE talk_id = ?", (talk_id,))
    if row is None:
        return None
    payload = json.loads(row["payload"])
    if material is not None and (payload.get("material_id") != material["id"]
                                 or payload.get("material_sha256") != material["sha256"]):
        return None
    return {**payload, "model_id": row["model_id"]}


def save_recommendations(conn: sqlite3.Connection, user_id: int, conference_id: int, *, model_id: str,
                         profile: dict, payload: dict) -> int:
    talks = {r["id"] for r in _q.many(conn, "SELECT t.id FROM talk t JOIN session s ON s.id = t.session_id"
                                            " JOIN room r ON r.id = s.room_id WHERE r.conference_id = ?", (conference_id,))}
    for it in payload.get("items", []):
        if it.get("talk_id") not in talks:
            raise ValidationError(f"talk {it.get('talk_id')} is not part of this conference")
    return _q.insert(conn, "INSERT INTO recommendation_run(user_id, conference_id, model_id, profile, payload)"
                           " VALUES (?, ?, ?, ?, ?)",
                     (user_id, conference_id, model_id, json.dumps(profile, ensure_ascii=False),
                      json.dumps(payload, ensure_ascii=False)))


def latest_recommendations(conn: sqlite3.Connection, actor_id: int, user_id: int, conference_id: int) -> dict | None:
    _own(actor_id, user_id, "recommendations")
    row = _q.one(conn, "SELECT * FROM recommendation_run WHERE user_id = ? AND conference_id = ? ORDER BY id DESC LIMIT 1",
                 (user_id, conference_id))
    if row is None:
        return None
    return {"id": row["id"], "model_id": row["model_id"], "created_at": row["created_at"],
            "profile": json.loads(row["profile"]), **json.loads(row["payload"])}
