import pytest

from conflab_db import _q, auth
from conflab_db.errors import AuthError, Conflict, NotFound, PermissionDenied, ValidationError


def make_conference(conn, organizer_id):
    cid = _q.insert(conn, "INSERT INTO conference(slug, name, start_date, end_date) VALUES ('c', 'C', '2026-10-15', '2026-10-16')")
    _q.run(conn, "INSERT INTO conference_member VALUES (?, ?, 'organizer')", (cid, organizer_id))
    return cid


def test_register_returns_public_fields_only(conn):
    u = auth.register(conn, "kim@example.com", "김수형", "password123")
    assert set(u) == {"id", "email", "name", "created_at"}
    assert u["email"] == "kim@example.com"


def test_password_is_stored_as_scrypt_hash(conn):
    u = auth.register(conn, "kim@example.com", "김", "password123")
    stored = _q.one(conn, "SELECT password_hash FROM user WHERE id = ?", (u["id"],))["password_hash"]
    assert stored.startswith("scrypt$")
    assert "password123" not in stored


@pytest.mark.parametrize("email,name,password", [
    ("kim@example.com", "김", "short"),
    ("not-an-email", "김", "password123"),
    ("kim@example.com", "  ", "password123"),
])
def test_register_validates_input(conn, email, name, password):
    with pytest.raises(ValidationError):
        auth.register(conn, email, name, password)


def test_duplicate_email_is_conflict(conn):
    auth.register(conn, "Kim@Example.com", "김", "password123")
    with pytest.raises(Conflict):
        auth.register(conn, "kim@example.com", "김2", "password123")


def test_login_ignores_email_case(conn):
    u = auth.register(conn, "kim@example.com", "김", "password123")
    assert auth.login(conn, "KIM@example.com", "password123") == u


def test_login_failure_message_does_not_reveal_which_part_was_wrong(conn):
    auth.register(conn, "kim@example.com", "김", "password123")
    with pytest.raises(AuthError) as wrong_pw:
        auth.login(conn, "kim@example.com", "wrong-password")
    with pytest.raises(AuthError) as no_user:
        auth.login(conn, "nobody@example.com", "password123")
    assert str(wrong_pw.value) == str(no_user.value)


def test_verify_password_reads_cost_from_hash(monkeypatch):
    stored = auth.hash_password("pw-123456")
    monkeypatch.setattr(auth, "SCRYPT_N", 2**5)
    assert auth.verify_password("pw-123456", stored)
    assert not auth.verify_password("pw-654321", stored)


def test_verify_password_rejects_malformed_hash():
    assert not auth.verify_password("x", "not-a-hash")
    assert not auth.verify_password("x", "bcrypt$1$2$3$aa$bb")


def test_get_user_missing(conn):
    with pytest.raises(NotFound):
        auth.get_user(conn, 999)


def test_attendee_can_join_by_themselves(conn):
    org = auth.register(conn, "org@example.com", "org", "password123")["id"]
    me = auth.register(conn, "me@example.com", "me", "password123")["id"]
    cid = make_conference(conn, org)
    auth.add_member(conn, me, cid, me, "attendee")
    assert auth.roles_of(conn, me, cid) == {"attendee"}


def test_only_organizer_adds_other_members(conn):
    org = auth.register(conn, "org@example.com", "org", "password123")["id"]
    a = auth.register(conn, "a@example.com", "a", "password123")["id"]
    b = auth.register(conn, "b@example.com", "b", "password123")["id"]
    cid = make_conference(conn, org)
    with pytest.raises(PermissionDenied):
        auth.add_member(conn, a, cid, b, "attendee")
    with pytest.raises(PermissionDenied):
        auth.add_member(conn, a, cid, a, "host")
    auth.add_member(conn, org, cid, b, "host")
    assert auth.roles_of(conn, b, cid) == {"host"}


def test_add_member_twice_is_a_no_op(conn):
    org = auth.register(conn, "org@example.com", "org", "password123")["id"]
    cid = make_conference(conn, org)
    auth.add_member(conn, org, cid, org, "attendee")
    auth.add_member(conn, org, cid, org, "attendee")
    assert auth.roles_of(conn, org, cid) == {"organizer", "attendee"}


def test_add_member_rejects_unknown_role_and_conference(conn):
    org = auth.register(conn, "org@example.com", "org", "password123")["id"]
    cid = make_conference(conn, org)
    with pytest.raises(ValidationError):
        auth.add_member(conn, org, cid, org, "admin")
    with pytest.raises(NotFound):
        auth.add_member(conn, org, 999, org, "attendee")


def test_require_role(conn):
    org = auth.register(conn, "org@example.com", "org", "password123")["id"]
    cid = make_conference(conn, org)
    auth.require_role(conn, org, cid, "organizer")
    with pytest.raises(PermissionDenied):
        auth.require_role(conn, org, cid, "host")


def test_anonymous_has_no_roles(conn):
    org = auth.register(conn, "org@example.com", "org", "password123")["id"]
    cid = make_conference(conn, org)
    assert auth.roles_of(conn, None, cid) == set()
