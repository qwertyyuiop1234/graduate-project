"""Conference members for the organizer's admin screen: add, role, remove, CSV import, join codes.

Every function that changes members requires the organizer role (AGENTS.md §3).
Removing a member only removes their roles here. The account and their notes stay.
"""
import csv
import io
import secrets
import sqlite3

from . import _q, auth
from .conference import get_conference
from .errors import Conflict, NotFound, ValidationError

ASSIGNABLE_ROLES = ("organizer", "speaker", "attendee")
ROLE_ORDER = ("organizer", "host", "speaker", "attendee")  # 화면에 보여 줄 대표 역할의 우선순위
CSV_HEADER = ["email", "name", "role"]
TEMP_PASSWORD_LENGTH = 12
JOIN_CODE_LENGTH = 8
MAX_CODE_TRIES = 20
_PASSWORD_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789"
_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _random(alphabet: str, length: int) -> str:
    return "".join(secrets.choice(alphabet) for _ in range(length))


def _main_role(roles: list[str]) -> str:
    return next(r for r in ROLE_ORDER if r in roles)


def _check_role(role: str) -> None:
    if role not in ASSIGNABLE_ROLES:
        raise ValidationError(f"role must be one of {ASSIGNABLE_ROLES}: {role!r}")


def _roles(conn: sqlite3.Connection, conference_id: int, user_id: int) -> set[str]:
    return auth.roles_of(conn, user_id, conference_id)


def _organizer_count(conn: sqlite3.Connection, conference_id: int) -> int:
    return _q.one(conn, "SELECT count(*) AS n FROM conference_member WHERE conference_id = ? AND role = 'organizer'",
                  (conference_id,))["n"]


def _guard_last_organizer(conn: sqlite3.Connection, conference_id: int, user_id: int) -> None:
    if "organizer" in _roles(conn, conference_id, user_id) and _organizer_count(conn, conference_id) == 1:
        raise Conflict("the conference needs at least one organizer")


def _clear_links(conn: sqlite3.Connection, conference_id: int, user_id: int, *, keep_speaker: bool) -> None:
    _q.run(conn, "DELETE FROM session_host WHERE user_id = ? AND session_id IN"
                 " (SELECT s.id FROM session s JOIN room r ON r.id = s.room_id WHERE r.conference_id = ?)",
           (user_id, conference_id))
    if not keep_speaker:
        _q.run(conn, "DELETE FROM talk_speaker WHERE user_id = ? AND talk_id IN"
                     " (SELECT t.id FROM talk t JOIN session s ON s.id = t.session_id"
                     "  JOIN room r ON r.id = s.room_id WHERE r.conference_id = ?)",
               (user_id, conference_id))


def list_members(conn: sqlite3.Connection, conference_id: int) -> list[dict]:
    """Members with their main role and the talks they are linked to as speaker. Caller checks the organizer role."""
    rows = _q.many(
        conn,
        "SELECT u.id, u.email, u.name, group_concat(m.role) AS role_csv FROM conference_member m"
        " JOIN user u ON u.id = m.user_id WHERE m.conference_id = ? GROUP BY u.id ORDER BY u.name, u.email",
        (conference_id,))
    for r in rows:
        r["roles"] = sorted(r.pop("role_csv").split(","))
        r["role"] = _main_role(r["roles"])
        r["talk_ids"] = [t["talk_id"] for t in _q.many(
            conn,
            "SELECT ts.talk_id FROM talk_speaker ts JOIN talk t ON t.id = ts.talk_id"
            " JOIN session s ON s.id = t.session_id JOIN room r ON r.id = s.room_id"
            " WHERE ts.user_id = ? AND r.conference_id = ? ORDER BY ts.talk_id",
            (r["id"], conference_id))]
    return rows


def add_member(conn: sqlite3.Connection, actor_id: int, conference_id: int, *, email: str, name: str,
               role: str) -> dict:
    """Link an existing account by email, or create one with a temporary password shown once."""
    get_conference(conn, conference_id)
    auth.require_role(conn, actor_id, conference_id, "organizer")
    _check_role(role)
    email = email.strip().lower()
    user = _q.one(conn, "SELECT id FROM user WHERE email = ?", (email,))
    temp_password = None
    if user is None:
        temp_password = _random(_PASSWORD_ALPHABET, TEMP_PASSWORD_LENGTH)
        user_id = auth.register(conn, email, name, temp_password)["id"]
    else:
        user_id = user["id"]
        if _roles(conn, conference_id, user_id):
            raise Conflict(f"{email} is already a member")
    _q.run(conn, "INSERT INTO conference_member(conference_id, user_id, role) VALUES (?, ?, ?)",
           (conference_id, user_id, role))
    return {"user": auth.get_user(conn, user_id), "role": role, "created": user is None,
            "temp_password": temp_password}


def set_role(conn: sqlite3.Connection, actor_id: int, conference_id: int, user_id: int, role: str) -> None:
    """Replace the member's roles here with one role. Leaving the speaker role unlinks their talks."""
    auth.require_role(conn, actor_id, conference_id, "organizer")
    _check_role(role)
    current = _roles(conn, conference_id, user_id)
    if not current:
        raise NotFound("member")
    if role != "organizer":
        _guard_last_organizer(conn, conference_id, user_id)
    _q.run(conn, "DELETE FROM conference_member WHERE conference_id = ? AND user_id = ?", (conference_id, user_id))
    _q.run(conn, "INSERT INTO conference_member(conference_id, user_id, role) VALUES (?, ?, ?)",
           (conference_id, user_id, role))
    _clear_links(conn, conference_id, user_id, keep_speaker=role == "speaker")


def remove_member(conn: sqlite3.Connection, actor_id: int, conference_id: int, user_id: int) -> None:
    auth.require_role(conn, actor_id, conference_id, "organizer")
    if not _roles(conn, conference_id, user_id):
        raise NotFound("member")
    _guard_last_organizer(conn, conference_id, user_id)
    _q.run(conn, "DELETE FROM conference_member WHERE conference_id = ? AND user_id = ?", (conference_id, user_id))
    _clear_links(conn, conference_id, user_id, keep_speaker=False)


def _csv_rows(text: str) -> list[dict]:
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    header = [h.strip().lower() for h in (reader.fieldnames or [])]
    if header != CSV_HEADER:
        raise ValidationError(f"CSV header must be {','.join(CSV_HEADER)}")
    reader.fieldnames = header
    return [{k: (v or "").strip() for k, v in row.items() if k in CSV_HEADER} for row in reader]


def import_csv(conn: sqlite3.Connection, actor_id: int, conference_id: int, text: str) -> list[dict]:
    """Check every row first. If any row is wrong, add nobody (ValidationError lists the rows)."""
    get_conference(conn, conference_id)
    auth.require_role(conn, actor_id, conference_id, "organizer")
    rows = _csv_rows(text)
    if not rows:
        raise ValidationError("CSV has no rows")
    errors, seen = [], set()
    for line, row in enumerate(rows, start=2):  # 1행은 헤더
        email = row["email"].lower()
        problems = []
        if "@" not in email or email.startswith("@") or email.endswith("@"):
            problems.append("이메일 형식")
        if not row["name"]:
            problems.append("이름 없음")
        if row["role"] not in ASSIGNABLE_ROLES:
            problems.append(f"역할은 {'/'.join(ASSIGNABLE_ROLES)} 중 하나")
        if email in seen:
            problems.append("파일 안에서 중복")
        existing = _q.one(conn, "SELECT id FROM user WHERE email = ?", (email,))
        if existing and _roles(conn, conference_id, existing["id"]):
            problems.append("이미 멤버")
        seen.add(email)
        if problems:
            errors.append(f"{line}행 {row['email'] or '(빈 이메일)'}: {', '.join(problems)}")
    if errors:
        raise ValidationError("\n".join(errors))
    results = []
    for row in rows:
        out = add_member(conn, actor_id, conference_id, email=row["email"], name=row["name"], role=row["role"])
        results.append({"email": out["user"]["email"], "name": out["user"]["name"], "role": out["role"],
                        "created": out["created"], "temp_password": out["temp_password"]})
    return results


def get_join_code(conn: sqlite3.Connection, conference_id: int) -> str | None:
    return get_conference(conn, conference_id)["join_code"]


def set_join_code(conn: sqlite3.Connection, actor_id: int, conference_id: int) -> str:
    """Make a new join code (the old one stops working)."""
    get_conference(conn, conference_id)
    auth.require_role(conn, actor_id, conference_id, "organizer")
    for _ in range(MAX_CODE_TRIES):
        code = _random(_CODE_ALPHABET, JOIN_CODE_LENGTH)
        if _q.one(conn, "SELECT 1 AS ok FROM conference WHERE join_code = ?", (code,)) is None:
            _q.run(conn, "UPDATE conference SET join_code = ? WHERE id = ?", (code, conference_id))
            return code
    raise RuntimeError("could not make a unique join code")


def clear_join_code(conn: sqlite3.Connection, actor_id: int, conference_id: int) -> None:
    get_conference(conn, conference_id)
    auth.require_role(conn, actor_id, conference_id, "organizer")
    _q.run(conn, "UPDATE conference SET join_code = NULL WHERE id = ?", (conference_id,))


def join_by_code(conn: sqlite3.Connection, user_id: int, code: str) -> dict:
    """Join as an attendee. Existing members keep their roles."""
    conf = _q.one(conn, "SELECT id FROM conference WHERE join_code = ?", ((code or "").strip().upper(),))
    if conf is None:
        raise NotFound("join code")
    if not _roles(conn, conf["id"], user_id):
        _q.run(conn, "INSERT INTO conference_member(conference_id, user_id, role) VALUES (?, ?, 'attendee')",
               (conf["id"], user_id))
    return get_conference(conn, conf["id"])
