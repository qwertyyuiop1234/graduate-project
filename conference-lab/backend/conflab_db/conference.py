"""Conference structure: conference → room → session → talk, plus common events and timetables."""
import sqlite3

from . import _q, auth
from .errors import PermissionDenied, ValidationError

TALK_FIELDS = ("title", "subtitle", "abstract", "speaker_name", "starts_at", "ends_at")


def create_conference(conn: sqlite3.Connection, actor_id: int, *, slug: str, name: str, start_date: str,
                      end_date: str, venue: str | None = None, address: str | None = None,
                      timezone: str = "Asia/Seoul", is_fictional: bool = False) -> dict:
    auth.get_user(conn, actor_id)
    conference_id = _q.insert(
        conn,
        "INSERT INTO conference(slug, name, start_date, end_date, timezone, venue, address, is_fictional, created_by)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (slug, name, start_date, end_date, timezone, venue, address, int(is_fictional), actor_id))
    _q.run(conn, "INSERT INTO conference_member(conference_id, user_id, role) VALUES (?, ?, 'organizer')",
           (conference_id, actor_id))
    return get_conference(conn, conference_id)


def get_conference(conn: sqlite3.Connection, conference_id: int) -> dict:
    return _q.get(conn, "SELECT * FROM conference WHERE id = ?", (conference_id,), "conference")


def get_conference_by_slug(conn: sqlite3.Connection, slug: str) -> dict:
    return _q.get(conn, "SELECT * FROM conference WHERE slug = ?", (slug,), "conference")


def add_room(conn: sqlite3.Connection, actor_id: int, conference_id: int, *, code: str, name: str | None = None,
             floor: str | None = None, track: str | None = None, location_note: str | None = None) -> dict:
    get_conference(conn, conference_id)
    auth.require_role(conn, actor_id, conference_id, "organizer")
    room_id = _q.insert(
        conn, "INSERT INTO room(conference_id, code, name, floor, track, location_note) VALUES (?, ?, ?, ?, ?, ?)",
        (conference_id, code, name, floor, track, location_note))
    return _q.get(conn, "SELECT * FROM room WHERE id = ?", (room_id,), "room")


def add_session(conn: sqlite3.Connection, actor_id: int, room_id: int, *, name: str,
                starts_at: str, ends_at: str) -> dict:
    room = _q.get(conn, "SELECT * FROM room WHERE id = ?", (room_id,), "room")
    auth.require_role(conn, actor_id, room["conference_id"], "organizer")
    session_id = _q.insert(conn, "INSERT INTO session(room_id, name, starts_at, ends_at) VALUES (?, ?, ?, ?)",
                           (room_id, name, starts_at, ends_at))
    return get_session(conn, session_id)


def get_session(conn: sqlite3.Connection, session_id: int) -> dict:
    return _q.get(
        conn,
        "SELECT s.*, r.conference_id, r.code AS room_code FROM session s JOIN room r ON r.id = s.room_id WHERE s.id = ?",
        (session_id,), "session")


def assign_host(conn: sqlite3.Connection, actor_id: int, session_id: int, user_id: int) -> None:
    session = get_session(conn, session_id)
    auth.require_role(conn, actor_id, session["conference_id"], "organizer")
    auth.get_user(conn, user_id)
    _q.run(conn, "INSERT INTO session_host(session_id, user_id) VALUES (?, ?) ON CONFLICT DO NOTHING",
           (session_id, user_id))
    _q.run(conn, "INSERT INTO conference_member(conference_id, user_id, role) VALUES (?, ?, 'host') ON CONFLICT DO NOTHING",
           (session["conference_id"], user_id))


def add_common_event(conn: sqlite3.Connection, actor_id: int, conference_id: int, *, name: str,
                     starts_at: str, ends_at: str, place: str | None = None) -> dict:
    get_conference(conn, conference_id)
    auth.require_role(conn, actor_id, conference_id, "organizer")
    event_id = _q.insert(
        conn, "INSERT INTO common_event(conference_id, name, starts_at, ends_at, place) VALUES (?, ?, ?, ?, ?)",
        (conference_id, name, starts_at, ends_at, place))
    return _q.get(conn, "SELECT * FROM common_event WHERE id = ?", (event_id,), "common_event")


def _check_inside(session: dict, starts_at: str, ends_at: str) -> None:
    if not (session["starts_at"] <= starts_at < ends_at <= session["ends_at"]):
        raise ValidationError(
            f"talk {starts_at}–{ends_at} must be inside session {session['starts_at']}–{session['ends_at']}")


def add_talk(conn: sqlite3.Connection, actor_id: int, session_id: int, *, title: str, starts_at: str,
             ends_at: str, subtitle: str | None = None, abstract: str | None = None,
             speaker_name: str | None = None) -> dict:
    session = get_session(conn, session_id)
    if not auth.can_manage_session(conn, actor_id, session_id):
        raise PermissionDenied("only the organizer or this session's host can add talks")
    _check_inside(session, starts_at, ends_at)
    talk_id = _q.insert(
        conn,
        "INSERT INTO talk(session_id, title, subtitle, abstract, speaker_name, starts_at, ends_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (session_id, title, subtitle, abstract, speaker_name, starts_at, ends_at))
    return get_talk(conn, talk_id)


def update_talk(conn: sqlite3.Connection, actor_id: int, talk_id: int, **fields) -> dict:
    unknown = set(fields) - set(TALK_FIELDS)
    if unknown:
        raise ValidationError(f"unknown talk fields: {sorted(unknown)}")
    talk = get_talk(conn, talk_id)
    if not auth.can_edit_talk(conn, actor_id, talk_id):
        raise PermissionDenied("only the organizer, the session host, or the speaker can edit this talk")
    if not fields:
        return talk
    merged = {**talk, **fields}
    _check_inside(get_session(conn, talk["session_id"]), merged["starts_at"], merged["ends_at"])
    assignments = ", ".join(f"{k} = ?" for k in fields)
    _q.run(conn, f"UPDATE talk SET {assignments} WHERE id = ?", (*fields.values(), talk_id))
    return get_talk(conn, talk_id)


def add_speaker(conn: sqlite3.Connection, actor_id: int, talk_id: int, user_id: int) -> None:
    talk = get_talk(conn, talk_id)
    if not auth.can_manage_session(conn, actor_id, talk["session_id"]):
        raise PermissionDenied("only the organizer or this session's host can add speakers")
    auth.get_user(conn, user_id)
    _q.run(conn, "INSERT INTO talk_speaker(talk_id, user_id) VALUES (?, ?) ON CONFLICT DO NOTHING", (talk_id, user_id))
    _q.run(conn, "INSERT INTO conference_member(conference_id, user_id, role) VALUES (?, ?, 'speaker') ON CONFLICT DO NOTHING",
           (talk["conference_id"], user_id))


def get_talk(conn: sqlite3.Connection, talk_id: int) -> dict:
    return _q.get(
        conn,
        "SELECT t.*, s.name AS session_name, r.id AS room_id, r.code AS room_code, r.conference_id"
        " FROM talk t JOIN session s ON s.id = t.session_id JOIN room r ON r.id = s.room_id WHERE t.id = ?",
        (talk_id,), "talk")


def list_talks(conn: sqlite3.Connection, conference_id: int) -> list[dict]:
    """All talks of the conference, every day, in time order."""
    return _q.many(conn, "SELECT t.* FROM talk t JOIN session s ON s.id = t.session_id JOIN room r ON r.id = s.room_id"
                         " WHERE r.conference_id = ? ORDER BY t.starts_at, r.code, t.id", (conference_id,))


def _common_events(conn: sqlite3.Connection, conference_id: int, date: str) -> list[dict]:
    return _q.many(conn, "SELECT * FROM common_event WHERE conference_id = ? AND substr(starts_at, 1, 10) = ?"
                         " ORDER BY starts_at", (conference_id, date))


def _sessions_with_talks(conn: sqlite3.Connection, room_id: int, date: str) -> list[dict]:
    sessions = _q.many(conn, "SELECT * FROM session WHERE room_id = ? AND substr(starts_at, 1, 10) = ?"
                             " ORDER BY starts_at", (room_id, date))
    for s in sessions:
        s["talks"] = _q.many(conn, "SELECT * FROM talk WHERE session_id = ? ORDER BY starts_at", (s["id"],))
    return sessions


def timetable(conn: sqlite3.Connection, conference_id: int, date: str) -> dict:
    get_conference(conn, conference_id)
    rooms = _q.many(conn, "SELECT * FROM room WHERE conference_id = ? ORDER BY code", (conference_id,))
    for r in rooms:
        r["sessions"] = _sessions_with_talks(conn, r["id"], date)
    return {"date": date, "common_events": _common_events(conn, conference_id, date), "rooms": rooms}


def room_timetable(conn: sqlite3.Connection, room_id: int, date: str) -> dict:
    room = _q.get(conn, "SELECT * FROM room WHERE id = ?", (room_id,), "room")
    return {
        "date": date,
        "room": room,
        "common_events": _common_events(conn, room["conference_id"], date),
        "sessions": _sessions_with_talks(conn, room_id, date),
    }
