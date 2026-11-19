"""Personal records: research profile, my schedule, notes. Private to the owner (AGENTS.md §4.3)."""
import json
import sqlite3

from . import _q
from .conference import get_talk
from .errors import PermissionDenied, ValidationError

SCHEDULE_STATUS = ("attend", "material_only")
_NOW = "strftime('%Y-%m-%dT%H:%M:%S', 'now')"


def _own(actor_id: int, user_id: int, what: str) -> None:
    if actor_id != user_id:
        raise PermissionDenied(f"{what} is visible only to its owner")


def upsert_profile(conn: sqlite3.Connection, user_id: int, *, topic: str, problem: str, keywords: list[str]) -> dict:
    if not isinstance(keywords, list) or not all(isinstance(k, str) for k in keywords):
        raise ValidationError("keywords must be a list of strings")
    cleaned = [k.strip() for k in keywords if k.strip()]
    _q.run(
        conn,
        "INSERT INTO research_profile(user_id, topic, problem, keywords) VALUES (?, ?, ?, ?)"
        " ON CONFLICT(user_id) DO UPDATE SET topic = excluded.topic, problem = excluded.problem,"
        f" keywords = excluded.keywords, updated_at = {_NOW}",
        (user_id, topic.strip(), problem.strip(), json.dumps(cleaned, ensure_ascii=False)))
    return get_profile(conn, user_id, user_id)


def get_profile(conn: sqlite3.Connection, actor_id: int, user_id: int) -> dict | None:
    _own(actor_id, user_id, "research profile")
    row = _q.one(conn, "SELECT * FROM research_profile WHERE user_id = ?", (user_id,))
    if row is not None:
        row["keywords"] = json.loads(row["keywords"])
    return row


def profile_snapshot(profile: dict | None) -> dict | None:
    """The parts of a profile that AI results depend on (stored with each result)."""
    if not profile:
        return None
    return {"topic": (profile.get("topic") or "").strip(), "problem": (profile.get("problem") or "").strip(),
            "keywords": [k.strip() for k in profile.get("keywords") or [] if k.strip()]}


def same_profile(a: dict | None, b: dict | None) -> bool:
    return profile_snapshot(a) == profile_snapshot(b)


def save_schedule(conn: sqlite3.Connection, user_id: int, talk_id: int, status: str = "attend") -> None:
    if status not in SCHEDULE_STATUS:
        raise ValidationError(f"status must be one of {SCHEDULE_STATUS}: {status!r}")
    get_talk(conn, talk_id)
    _q.run(conn, "INSERT INTO schedule_item(user_id, talk_id, status) VALUES (?, ?, ?)"
                 " ON CONFLICT(user_id, talk_id) DO UPDATE SET status = excluded.status",
           (user_id, talk_id, status))


def remove_schedule(conn: sqlite3.Connection, user_id: int, talk_id: int) -> None:
    _q.run(conn, "DELETE FROM schedule_item WHERE user_id = ? AND talk_id = ?", (user_id, talk_id))


def my_schedule(conn: sqlite3.Connection, user_id: int, conference_id: int) -> list[dict]:
    """The user's saved talks in time order. Two 'attend' talks that overlap conflict."""
    rows = _q.many(
        conn,
        "SELECT t.id AS talk_id, t.title, t.starts_at, t.ends_at, r.code AS room_code, si.status"
        " FROM schedule_item si JOIN talk t ON t.id = si.talk_id"
        " JOIN session s ON s.id = t.session_id JOIN room r ON r.id = s.room_id"
        " WHERE si.user_id = ? AND r.conference_id = ? ORDER BY t.starts_at, r.code",
        (user_id, conference_id))
    attending = [r for r in rows if r["status"] == "attend"]
    for r in rows:
        r["conflicts"] = [] if r["status"] != "attend" else [
            o["talk_id"] for o in attending
            if o["talk_id"] != r["talk_id"] and o["starts_at"] < r["ends_at"] and r["starts_at"] < o["ends_at"]
        ]
    return rows


def upsert_note(conn: sqlite3.Connection, user_id: int, talk_id: int, body: str,
                slide_id: int | None = None) -> dict | None:
    """Save a slide note (slide_id given) or the whole-talk memo. Empty body deletes the note."""
    get_talk(conn, talk_id)
    if slide_id is not None:
        belongs = _q.one(conn, "SELECT 1 AS ok FROM slide sl JOIN material m ON m.id = sl.material_id"
                               " WHERE sl.id = ? AND m.talk_id = ?", (slide_id, talk_id))
        if belongs is None:
            raise ValidationError(f"slide {slide_id} does not belong to talk {talk_id}")
    existing = _q.one(conn, "SELECT id FROM note WHERE user_id = ? AND talk_id = ? AND slide_id IS ?",
                      (user_id, talk_id, slide_id))
    if not body.strip():
        if existing:
            _q.run(conn, "DELETE FROM note WHERE id = ?", (existing["id"],))
        return None
    if existing:
        note_id = existing["id"]
        _q.run(conn, f"UPDATE note SET body = ?, updated_at = {_NOW} WHERE id = ?", (body, note_id))
    else:
        note_id = _q.insert(conn, "INSERT INTO note(user_id, talk_id, slide_id, body) VALUES (?, ?, ?, ?)",
                            (user_id, talk_id, slide_id, body))
    return _q.get(conn, "SELECT * FROM note WHERE id = ?", (note_id,), "note")


def note_updated_at(conn: sqlite3.Connection, user_id: int, talk_id: int, slide_id: int | None) -> str | None:
    """이 노트가 서버에서 마지막으로 바뀐 시각 (UTC, 'YYYY-MM-DDTHH:MM:SS'). 없으면 None."""
    row = _q.one(conn, "SELECT updated_at FROM note WHERE user_id = ? AND talk_id = ? AND slide_id IS ?",
                 (user_id, talk_id, slide_id))
    return row["updated_at"] if row else None


def list_notes(conn: sqlite3.Connection, actor_id: int, user_id: int, talk_id: int) -> list[dict]:
    _own(actor_id, user_id, "notes")
    return _q.many(
        conn,
        "SELECT n.*, sl.page_no FROM note n LEFT JOIN slide sl ON sl.id = n.slide_id"
        " WHERE n.user_id = ? AND n.talk_id = ? ORDER BY n.slide_id IS NOT NULL, sl.page_no",
        (user_id, talk_id))


def note_counts(conn: sqlite3.Connection, actor_id: int, user_id: int, conference_id: int) -> list[dict]:
    """노트가 있는 발표와 개수 (본문은 주지 않는다): [{talk_id, slide_notes, memo}]. 발표 시작 순."""
    _own(actor_id, user_id, "notes")
    return _q.many(
        conn,
        "SELECT n.talk_id, coalesce(sum(n.slide_id IS NOT NULL), 0) AS slide_notes,"
        " coalesce(sum(n.slide_id IS NULL), 0) AS memo"
        " FROM note n JOIN talk t ON t.id = n.talk_id JOIN session s ON s.id = t.session_id"
        " JOIN room r ON r.id = s.room_id"
        " WHERE n.user_id = ? AND r.conference_id = ? AND trim(n.body) != ''"
        " GROUP BY n.talk_id ORDER BY min(t.starts_at), min(r.code), n.talk_id",
        (user_id, conference_id))
