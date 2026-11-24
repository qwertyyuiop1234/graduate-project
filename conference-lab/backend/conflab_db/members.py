"""Conference members for the organizer's admin screen: add, role, remove, CSV import, join codes.

Every function that changes members requires the organizer role (AGENTS.md §3).
Removing a member only removes their roles here. The account and their notes stay.
"""
import csv
import io
import re
import secrets
import sqlite3

from . import _q, auth
from .conference import get_conference
from .errors import Conflict, NotFound, RateLimited, ValidationError

ASSIGNABLE_ROLES = ("organizer", "speaker", "attendee")
ROLE_ORDER = ("organizer", "host", "speaker", "attendee")  # 화면에 보여 줄 대표 역할의 우선순위
CSV_HEADER = ["email", "name", "role"]
TEMP_PASSWORD_LENGTH = 12
JOIN_CODE_LENGTH = 8
MAX_CODE_TRIES = 20
_PASSWORD_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789"
_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
# 주소 하나만 (RFC 5322 dot-atom). 쉼표·세미콜론·꺾쇠·공백·따옴표가 없어야
# 초대 메일의 To에 수신자가 여러 명 들어가지 않는다.
_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
_EMAIL_RE = re.compile(r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*"
                       rf"@{_LABEL}(?:\.{_LABEL})+")
EMAIL_ERROR = "이메일 주소 하나를 정확히 입력하세요 (예: name@example.com)."


def valid_email(email: str) -> bool:
    """True only for one plain address such as name@example.com."""
    return len(email) <= 254 and _EMAIL_RE.fullmatch(email) is not None


def _random(alphabet: str, length: int) -> str:
    return "".join(secrets.choice(alphabet) for _ in range(length))


def _main_role(roles: list[str]) -> str:
    return next(r for r in ROLE_ORDER if r in roles)


def _check_role(role: str) -> None:
    if role not in ASSIGNABLE_ROLES:
        raise ValidationError(f"역할은 organizer·speaker·attendee 중 하나: {role!r}")


def _roles(conn: sqlite3.Connection, conference_id: int, user_id: int) -> set[str]:
    return auth.roles_of(conn, user_id, conference_id)


def _organizer_count(conn: sqlite3.Connection, conference_id: int) -> int:
    return _q.one(conn, "SELECT count(*) AS n FROM conference_member WHERE conference_id = ? AND role = 'organizer'",
                  (conference_id,))["n"]


def _guard_last_organizer(conn: sqlite3.Connection, conference_id: int, user_id: int) -> None:
    if "organizer" in _roles(conn, conference_id, user_id) and _organizer_count(conn, conference_id) == 1:
        raise Conflict("주최자가 한 명뿐이라 바꿀 수 없음")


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
        r["can_reissue_password"] = can_reissue_password(conn, conference_id, r["id"])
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
        if not valid_email(email):  # 새 계정만 검사한다. 예전 형식 주소의 기존 계정은 연결할 수 있고, 메일은 발송 직전에 다시 막는다
            raise ValidationError(EMAIL_ERROR)
        temp_password = _random(_PASSWORD_ALPHABET, TEMP_PASSWORD_LENGTH)
        user_id = auth.register(conn, email, name, temp_password)["id"]
        _q.run(conn, "INSERT INTO invited_account(user_id, conference_id) VALUES (?, ?)", (user_id, conference_id))
    else:
        user_id = user["id"]
        if _roles(conn, conference_id, user_id):
            raise Conflict(f"{email}은(는) 이미 이 학회 멤버")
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
    reader = csv.reader(io.StringIO(text.lstrip("\ufeff")), strict=True)
    rows = []
    first = True
    try:
        while True:
            line = reader.line_num + 1
            try:
                cells = next(reader)
            except StopIteration:
                break
            if not cells or (len(cells) == 1 and not cells[0].strip()):
                continue
            cells = [cell.strip() for cell in cells]
            if first and [cell.lower() for cell in cells] == CSV_HEADER:
                first = False
                continue
            first = False
            if len(cells) not in (2, 3):
                raise ValidationError(f"{line}행: 이메일, 이름, role 순서로 2~3개 값을 입력하세요.")
            role = cells[2] if len(cells) == 3 else ""
            if not role or role.lower() == "null":
                role = "attendee"
            rows.append({"email": cells[0], "name": cells[1], "role": role, "line": line})
    except csv.Error:
        raise ValidationError(f"{reader.line_num}행: CSV 따옴표 형식을 확인하세요.") from None
    return rows


def import_csv(conn: sqlite3.Connection, actor_id: int, conference_id: int, text: str) -> list[dict]:
    """Check every row first. If any row is wrong, add nobody (ValidationError lists the rows)."""
    get_conference(conn, conference_id)
    auth.require_role(conn, actor_id, conference_id, "organizer")
    rows = _csv_rows(text)
    if not rows:
        raise ValidationError("CSV에 등록할 행이 없음")
    errors, seen = [], set()
    for row in rows:
        line = row["line"]
        email = row["email"].lower()
        problems = []
        existing = _q.one(conn, "SELECT id FROM user WHERE email = ?", (email,))
        if not existing and not valid_email(email):
            problems.append("이메일 형식 (주소 하나만)")
        if not row["name"]:
            problems.append("이름 없음")
        if row["role"] not in ASSIGNABLE_ROLES:
            problems.append(f"역할은 {'/'.join(ASSIGNABLE_ROLES)} 중 하나")
        if email in seen:
            problems.append("파일 안에서 중복")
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


JOIN_FAIL_LIMIT = 10  # 한 시간에 틀린 참가 코드 허용 횟수 (사용자별)


def check_join_attempts(conn: sqlite3.Connection, user_id: int) -> None:
    n = _q.one(conn, "SELECT count(*) AS n FROM join_attempt WHERE user_id = ?"
                     " AND created_at >= strftime('%Y-%m-%dT%H:%M:%S', 'now', '-1 hour')", (user_id,))["n"]
    if n >= JOIN_FAIL_LIMIT:
        raise RateLimited("참가 코드를 너무 많이 틀림 · 한 시간 뒤 다시 시도")


def record_failed_join(conn: sqlite3.Connection, user_id: int) -> None:
    _q.run(conn, "INSERT INTO join_attempt(user_id) VALUES (?)", (user_id,))


def join_by_code(conn: sqlite3.Connection, user_id: int, code: str) -> dict:
    """Join as an attendee. Existing members keep their roles."""
    conf = _q.one(conn, "SELECT id FROM conference WHERE join_code = ?", ((code or "").strip().upper(),))
    if conf is None:
        raise NotFound("join code")
    if not _roles(conn, conf["id"], user_id):
        _q.run(conn, "INSERT INTO conference_member(conference_id, user_id, role) VALUES (?, ?, 'attendee')",
               (conf["id"], user_id))
    return get_conference(conn, conf["id"])


def is_invited_account(conn: sqlite3.Connection, user_id: int) -> bool:
    """Created by an invitation, so the organizer who invited it saw (or can reset) its password."""
    return _q.one(conn, "SELECT 1 AS ok FROM invited_account WHERE user_id = ?", (user_id,)) is not None


def can_reissue_password(conn: sqlite3.Connection, conference_id: int, user_id: int) -> bool:
    """Never reset a pre-existing account or one used by another conference."""
    return bool(_q.one(conn, "SELECT 1 AS ok FROM invited_account WHERE user_id = ? AND conference_id = ?",
                       (user_id, conference_id))) and not _q.one(
        conn, "SELECT 1 AS blocked FROM conference_member WHERE user_id = ?"
              " AND (conference_id != ? OR role IN ('organizer', 'host'))", (user_id, conference_id))


def prepare_invitation(conn: sqlite3.Connection, actor_id: int, conference_id: int, user_id: int,
                       reset_password: bool = False) -> dict:
    auth.require_role(conn, actor_id, conference_id, "organizer")
    roles = _roles(conn, conference_id, user_id)
    if not roles:
        raise NotFound("member")
    password = None
    if reset_password:
        if actor_id == user_id or not can_reissue_password(conn, conference_id, user_id):
            raise Conflict("이 계정은 비밀번호를 재발급할 수 없어요. 기존 비밀번호로 안내 메일만 보낼 수 있어요.")
        password = _random(_PASSWORD_ALPHABET, TEMP_PASSWORD_LENGTH)
        _q.run(conn, "UPDATE user SET password_hash = ? WHERE id = ?", (auth.hash_password(password), user_id))
    return {"user": auth.get_user(conn, user_id), "role": _main_role(list(roles)), "temp_password": password}
