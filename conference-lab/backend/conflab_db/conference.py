"""Conference structure: conference → room → session → talk, plus common events and timetables."""
import re
import secrets
import sqlite3
from datetime import date, datetime

from . import _q, auth
from .errors import PermissionDenied, ValidationError

TALK_FIELDS = ("title", "subtitle", "abstract", "speaker_name", "starts_at", "ends_at")
CONFERENCE_FIELDS = ("name", "start_date", "end_date", "venue", "address")
ROOM_FIELDS = ("code", "name", "floor", "track", "location_note")
SESSION_FIELDS = ("name", "starts_at", "ends_at")
EVENT_FIELDS = ("name", "starts_at", "ends_at", "place")
SLUG_RE = re.compile(r"^[1-9][0-9]{11}$")  # 학회 주소: 서버가 발급하는 12자리 숫자 (#/c/<slug>/)
DEMO_SLUG = "224479240295"  # 가상 학회(seed) 주소. 시연 링크·테스트가 같은 주소를 쓰도록 고정
SLUG_RETRY = 20
_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$")


def _check_dates(start_date: str, end_date: str) -> None:
    try:
        start, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
    except (TypeError, ValueError):
        raise ValidationError("날짜는 YYYY-MM-DD 형식으로 입력") from None
    if len(start_date) != 10 or len(end_date) != 10:
        raise ValidationError("날짜는 YYYY-MM-DD 형식으로 입력")
    if start > end:
        raise ValidationError("종료일이 시작일보다 빠름")


def _check_period(conf: dict, starts_at: str, ends_at: str) -> None:
    """Times are 'YYYY-MM-DDTHH:MM', start < end, and both days fall inside the conference."""
    for ts in (starts_at, ends_at):
        if not isinstance(ts, str) or not _TS_RE.match(ts):
            raise ValidationError("시각 형식이 맞지 않음 (YYYY-MM-DDTHH:MM)")
        try:
            datetime.fromisoformat(ts)
        except ValueError:
            raise ValidationError(f"없는 시각: {ts}") from None
    if starts_at >= ends_at:
        raise ValidationError("끝 시각이 시작 시각보다 늦어야 함")
    if not (conf["start_date"] <= starts_at[:10] and ends_at[:10] <= conf["end_date"]):
        raise ValidationError(f"학회 기간({conf['start_date']}–{conf['end_date']}) 안의 시각이어야 함")


def _only(fields: dict, allowed: tuple[str, ...], what: str) -> None:
    unknown = set(fields) - set(allowed)
    if unknown:
        raise ValidationError("수정할 수 없는 항목이 포함되어 있습니다.")


def _set(conn: sqlite3.Connection, table: str, row_id: int, fields: dict) -> None:
    if fields:
        assignments = ", ".join(f"{k} = ?" for k in fields)
        _q.run(conn, f"UPDATE {table} SET {assignments} WHERE id = ?", (*fields.values(), row_id))


def new_slug(conn: sqlite3.Connection) -> str:
    """Random 12-digit conference address that no conference uses yet."""
    for _ in range(SLUG_RETRY):
        slug = str(10**11 + secrets.randbelow(9 * 10**11))
        if _q.one(conn, "SELECT 1 AS taken FROM conference WHERE slug = ?", (slug,)) is None:
            return slug
    raise RuntimeError("could not find a free conference address")


def create_conference(conn: sqlite3.Connection, actor_id: int, *, name: str, start_date: str,
                      end_date: str, venue: str | None = None, address: str | None = None,
                      timezone: str = "Asia/Seoul", is_fictional: bool = False, slug: str | None = None) -> dict:
    """slug is normally issued here; only the seed passes its fixed DEMO_SLUG."""
    auth.get_user(conn, actor_id)
    slug = slug or new_slug(conn)
    if not SLUG_RE.match(slug):
        raise ValidationError("학회 주소는 12자리 숫자")
    if not (name or "").strip():
        raise ValidationError("이름을 입력")
    _check_dates(start_date, end_date)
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
    if not (code or "").strip():
        raise ValidationError("호실 코드를 입력")
    room_id = _q.insert(
        conn, "INSERT INTO room(conference_id, code, name, floor, track, location_note) VALUES (?, ?, ?, ?, ?, ?)",
        (conference_id, code, name, floor, track, location_note))
    return _q.get(conn, "SELECT * FROM room WHERE id = ?", (room_id,), "room")


def add_session(conn: sqlite3.Connection, actor_id: int, room_id: int, *, name: str,
                starts_at: str, ends_at: str) -> dict:
    room = _q.get(conn, "SELECT * FROM room WHERE id = ?", (room_id,), "room")
    auth.require_role(conn, actor_id, room["conference_id"], "organizer")
    _check_period(get_conference(conn, room["conference_id"]), starts_at, ends_at)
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
    conf = get_conference(conn, conference_id)
    auth.require_role(conn, actor_id, conference_id, "organizer")
    _check_period(conf, starts_at, ends_at)
    event_id = _q.insert(
        conn, "INSERT INTO common_event(conference_id, name, starts_at, ends_at, place) VALUES (?, ?, ?, ?, ?)",
        (conference_id, name, starts_at, ends_at, place))
    return _q.get(conn, "SELECT * FROM common_event WHERE id = ?", (event_id,), "common_event")


def _hm(ts: str) -> str:
    return ts[11:16]


def _check_inside(session: dict, starts_at: str, ends_at: str) -> None:
    if ends_at <= starts_at:
        raise ValidationError(
            f"종료 시간({_hm(ends_at)})은 시작 시간({_hm(starts_at)})보다 늦어야 합니다. 종료 시간을 확인해 주세요.")
    if not (session["starts_at"] <= starts_at < ends_at <= session["ends_at"]):
        raise ValidationError(
            f"발표 시간({_hm(starts_at)}–{_hm(ends_at)})은 세션 시간({_hm(session['starts_at'])}–{_hm(session['ends_at'])}) 안에 있어야 합니다. 시작 시간과 종료 시간을 확인해 주세요.")


def add_talk(conn: sqlite3.Connection, actor_id: int, session_id: int, *, title: str, starts_at: str,
             ends_at: str, subtitle: str | None = None, abstract: str | None = None,
             speaker_name: str | None = None) -> dict:
    session = get_session(conn, session_id)
    if not auth.can_manage_session(conn, actor_id, session_id):
        raise PermissionDenied("주최자나 이 세션 호스트만 발표를 추가할 수 있음")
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
        raise ValidationError("수정할 수 없는 발표 항목이 포함되어 있습니다.")
    talk = get_talk(conn, talk_id)
    if not auth.can_edit_talk(conn, actor_id, talk_id):
        raise PermissionDenied("주최자·세션 호스트·발표자만 이 발표를 고칠 수 있음")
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
        raise PermissionDenied("주최자나 이 세션 호스트만 발표자를 추가할 수 있음")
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


# ---------------------------------------------------------------- organizer management (admin screen)

def list_conferences_of(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    """Conferences the user belongs to, newest start first, each with the user's roles."""
    rows = _q.many(
        conn,
        "SELECT c.*, group_concat(m.role) AS role_csv FROM conference c"
        " JOIN conference_member m ON m.conference_id = c.id WHERE m.user_id = ?"
        " GROUP BY c.id ORDER BY c.start_date DESC, c.id DESC",
        (user_id,))
    for r in rows:
        r["roles"] = sorted(r.pop("role_csv").split(","))
        r.pop("join_code", None)
    return rows


def update_conference(conn: sqlite3.Connection, actor_id: int, conference_id: int, **fields) -> dict:
    _only(fields, CONFERENCE_FIELDS, "conference")
    conf = get_conference(conn, conference_id)
    auth.require_role(conn, actor_id, conference_id, "organizer")
    merged = {**conf, **fields}
    if not (merged["name"] or "").strip():
        raise ValidationError("이름을 입력")
    _check_dates(merged["start_date"], merged["end_date"])
    _set(conn, "conference", conference_id, fields)
    return get_conference(conn, conference_id)


def _room(conn: sqlite3.Connection, room_id: int) -> dict:
    return _q.get(conn, "SELECT * FROM room WHERE id = ?", (room_id,), "room")


def _event(conn: sqlite3.Connection, event_id: int) -> dict:
    return _q.get(conn, "SELECT * FROM common_event WHERE id = ?", (event_id,), "common_event")


def update_room(conn: sqlite3.Connection, actor_id: int, room_id: int, **fields) -> dict:
    _only(fields, ROOM_FIELDS, "room")
    room = _room(conn, room_id)
    auth.require_role(conn, actor_id, room["conference_id"], "organizer")
    if "code" in fields and not (fields["code"] or "").strip():
        raise ValidationError("호실 코드를 입력")
    _set(conn, "room", room_id, fields)
    return _room(conn, room_id)


def update_session(conn: sqlite3.Connection, actor_id: int, session_id: int, **fields) -> dict:
    """Organizer only. Changing the time may not leave any of the session's talks outside it."""
    _only(fields, SESSION_FIELDS, "session")
    session = get_session(conn, session_id)
    auth.require_role(conn, actor_id, session["conference_id"], "organizer")
    merged = {**session, **fields}
    _check_period(get_conference(conn, session["conference_id"]), merged["starts_at"], merged["ends_at"])
    outside = _q.one(conn, "SELECT title FROM talk WHERE session_id = ? AND (starts_at < ? OR ends_at > ?) LIMIT 1",
                     (session_id, merged["starts_at"], merged["ends_at"]))
    if outside:
        raise ValidationError(f"발표 '{outside['title']}'이(가) 세션 시간 밖으로 나가게 됨")
    _set(conn, "session", session_id, fields)
    return get_session(conn, session_id)


def update_common_event(conn: sqlite3.Connection, actor_id: int, event_id: int, **fields) -> dict:
    _only(fields, EVENT_FIELDS, "common event")
    event = _event(conn, event_id)
    auth.require_role(conn, actor_id, event["conference_id"], "organizer")
    merged = {**event, **fields}
    _check_period(get_conference(conn, event["conference_id"]), merged["starts_at"], merged["ends_at"])
    _set(conn, "common_event", event_id, fields)
    return _event(conn, event_id)


def set_talk_speaker(conn: sqlite3.Connection, actor_id: int, talk_id: int, user_id: int | None) -> None:
    """Link one speaker account to the talk (or none). The account must have the speaker role here."""
    talk = get_talk(conn, talk_id)
    auth.require_role(conn, actor_id, talk["conference_id"], "organizer")
    if user_id is not None and "speaker" not in auth.roles_of(conn, user_id, talk["conference_id"]):
        raise ValidationError("발표자 계정은 이 학회에서 발표자 역할인 멤버여야 함")
    _q.run(conn, "DELETE FROM talk_speaker WHERE talk_id = ?", (talk_id,))
    if user_id is not None:
        _q.run(conn, "INSERT INTO talk_speaker(talk_id, user_id) VALUES (?, ?)", (talk_id, user_id))


def _target(conn: sqlite3.Connection, kind: str, row_id: int) -> tuple[dict, list[int]]:
    """The row to delete and the ids of every talk that goes with it."""
    if kind == "room":
        row = _room(conn, row_id)
        talks = _q.many(conn, "SELECT t.id FROM talk t JOIN session s ON s.id = t.session_id WHERE s.room_id = ?",
                        (row_id,))
    elif kind == "session":
        row = get_session(conn, row_id)
        talks = _q.many(conn, "SELECT id FROM talk WHERE session_id = ?", (row_id,))
    elif kind == "talk":
        row = get_talk(conn, row_id)
        talks = [{"id": row_id}]
    elif kind == "event":
        row = _event(conn, row_id)
        talks = []
    else:
        raise ValidationError("지원하지 않는 일정 유형입니다.")
    return row, [t["id"] for t in talks]


def delete_preview(conn: sqlite3.Connection, actor_id: int, kind: str, row_id: int) -> dict:
    """How many rows go with this delete (ON DELETE CASCADE), so the screen can warn first."""
    row, talk_ids = _target(conn, kind, row_id)
    auth.require_role(conn, actor_id, row["conference_id"], "organizer")
    marks = ",".join("?" * len(talk_ids)) or "NULL"

    def count(sql: str) -> int:
        return _q.one(conn, sql.format(marks=marks), talk_ids)["n"]

    sessions = {"room": lambda: _q.one(conn, "SELECT count(*) AS n FROM session WHERE room_id = ?", (row_id,))["n"],
                "session": lambda: 1}.get(kind, lambda: 0)()
    return {
        "sessions": sessions,
        "talks": len(talk_ids),
        "materials": count("SELECT count(*) AS n FROM material WHERE talk_id IN ({marks})"),
        "schedule_items": count("SELECT count(*) AS n FROM schedule_item WHERE talk_id IN ({marks})"),
        "notes": count("SELECT count(*) AS n FROM note WHERE talk_id IN ({marks})"),
        "analyses": count("SELECT count(*) AS n FROM analysis WHERE talk_id IN ({marks})"),
    }


def _delete(conn: sqlite3.Connection, actor_id: int, kind: str, table: str, row_id: int) -> None:
    row, _ = _target(conn, kind, row_id)
    auth.require_role(conn, actor_id, row["conference_id"], "organizer")
    _q.run(conn, f"DELETE FROM {table} WHERE id = ?", (row_id,))


def delete_room(conn: sqlite3.Connection, actor_id: int, room_id: int) -> None:
    _delete(conn, actor_id, "room", "room", room_id)


def delete_session(conn: sqlite3.Connection, actor_id: int, session_id: int) -> None:
    _delete(conn, actor_id, "session", "session", session_id)


def delete_talk(conn: sqlite3.Connection, actor_id: int, talk_id: int) -> None:
    _delete(conn, actor_id, "talk", "talk", talk_id)


def delete_common_event(conn: sqlite3.Connection, actor_id: int, event_id: int) -> None:
    _delete(conn, actor_id, "event", "common_event", event_id)


def schedule(conn: sqlite3.Connection, conference_id: int) -> dict:
    """Every day's rooms → sessions → talks (with the linked speaker account) and common events."""
    conf = get_conference(conn, conference_id)
    rooms = _q.many(conn, "SELECT * FROM room WHERE conference_id = ? ORDER BY code", (conference_id,))
    for r in rooms:
        r["sessions"] = _q.many(conn, "SELECT * FROM session WHERE room_id = ? ORDER BY starts_at", (r["id"],))
        for s in r["sessions"]:
            s["talks"] = _q.many(
                conn,
                "SELECT t.*, ts.user_id AS speaker_user_id, u.name AS speaker_user_name FROM talk t"
                " LEFT JOIN talk_speaker ts ON ts.talk_id = t.id LEFT JOIN user u ON u.id = ts.user_id"
                " WHERE t.session_id = ? GROUP BY t.id ORDER BY t.starts_at",
                (s["id"],))
    events = _q.many(conn, "SELECT * FROM common_event WHERE conference_id = ? ORDER BY starts_at", (conference_id,))
    return {"conference": conf, "rooms": rooms, "common_events": events}


def conference_id_of(conn: sqlite3.Connection, kind: str, row_id: int) -> int:
    """Which conference a room, session, talk, or common event belongs to."""
    row, _ = _target(conn, kind, row_id)
    return row["conference_id"]
