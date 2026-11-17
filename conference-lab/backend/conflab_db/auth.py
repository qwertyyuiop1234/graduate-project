"""Users, passwords, conference roles, and permission checks.

Permission checks live here so every caller (scripts now, an API later) gets the
same answer. Hiding a button in the UI is not a permission check (AGENTS.md §3).
"""
import hashlib
import hmac
import secrets
import sqlite3

from . import _q
from .errors import AuthError, PermissionDenied, ValidationError

ROLES = ("organizer", "host", "speaker", "attendee")
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**14, 8, 1
MIN_PASSWORD_LENGTH = 8
_LOGIN_FAILED = "invalid email or password"
_dummy_hash: str | None = None


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=32)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt_hex, digest_hex = stored.split("$")
        if algo != "scrypt":
            return False
        expected = bytes.fromhex(digest_hex)
        got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex),
                             n=int(n), r=int(r), p=int(p), dklen=len(expected))
    except ValueError:
        return False
    return hmac.compare_digest(got, expected)


def _dummy() -> str:
    """A hash to verify against when the email is unknown, so timing does not leak it."""
    global _dummy_hash
    if _dummy_hash is None:
        _dummy_hash = hash_password(secrets.token_hex(8))
    return _dummy_hash


def register(conn: sqlite3.Connection, email: str, name: str, password: str) -> dict:
    email, name = email.strip(), name.strip()
    if "@" not in email or email.startswith("@") or email.endswith("@"):
        raise ValidationError("invalid email")
    if not name:
        raise ValidationError("name is required")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValidationError(f"password must be at least {MIN_PASSWORD_LENGTH} characters")
    user_id = _q.insert(conn, "INSERT INTO user(email, name, password_hash) VALUES (?, ?, ?)",
                        (email, name, hash_password(password)))
    return get_user(conn, user_id)


def get_user(conn: sqlite3.Connection, user_id: int) -> dict:
    return _q.get(conn, "SELECT id, email, name, created_at FROM user WHERE id = ?", (user_id,), "user")


def login(conn: sqlite3.Connection, email: str, password: str) -> dict:
    row = _q.one(conn, "SELECT id, password_hash FROM user WHERE email = ?", (email.strip(),))
    if row is None:
        verify_password(password, _dummy())
        raise AuthError(_LOGIN_FAILED)
    if not verify_password(password, row["password_hash"]):
        raise AuthError(_LOGIN_FAILED)
    return get_user(conn, row["id"])


def roles_of(conn: sqlite3.Connection, user_id: int | None, conference_id: int) -> set[str]:
    if user_id is None:
        return set()
    rows = _q.many(conn, "SELECT role FROM conference_member WHERE conference_id = ? AND user_id = ?",
                   (conference_id, user_id))
    return {r["role"] for r in rows}


def require_role(conn: sqlite3.Connection, user_id: int | None, conference_id: int, *roles: str) -> None:
    if not roles_of(conn, user_id, conference_id) & set(roles):
        raise PermissionDenied(f"requires one of {roles} in conference {conference_id}")


def add_member(conn: sqlite3.Connection, actor_id: int, conference_id: int, user_id: int, role: str) -> None:
    if role not in ROLES:
        raise ValidationError(f"role must be one of {ROLES}: {role!r}")
    _q.get(conn, "SELECT id FROM conference WHERE id = ?", (conference_id,), "conference")
    get_user(conn, user_id)
    if not (actor_id == user_id and role == "attendee"):
        require_role(conn, actor_id, conference_id, "organizer")
    _q.run(conn, "INSERT INTO conference_member(conference_id, user_id, role) VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
           (conference_id, user_id, role))


def can_manage_session(conn: sqlite3.Connection, user_id: int | None, session_id: int) -> bool:
    row = _q.get(conn, "SELECT r.conference_id FROM session s JOIN room r ON r.id = s.room_id WHERE s.id = ?",
                 (session_id,), "session")
    if "organizer" in roles_of(conn, user_id, row["conference_id"]):
        return True
    return _q.one(conn, "SELECT 1 AS ok FROM session_host WHERE session_id = ? AND user_id = ?",
                  (session_id, user_id)) is not None


def can_edit_talk(conn: sqlite3.Connection, user_id: int | None, talk_id: int) -> bool:
    talk = _q.get(conn, "SELECT session_id FROM talk WHERE id = ?", (talk_id,), "talk")
    if can_manage_session(conn, user_id, talk["session_id"]):
        return True
    return _q.one(conn, "SELECT 1 AS ok FROM talk_speaker WHERE talk_id = ? AND user_id = ?",
                  (talk_id, user_id)) is not None
