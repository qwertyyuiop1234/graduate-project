from types import SimpleNamespace

import pytest

from conflab_db import open_db


@pytest.fixture
def conn():
    c = open_db(":memory:")
    yield c
    c.close()


@pytest.fixture(autouse=True)
def fast_scrypt(monkeypatch):
    """Real scrypt cost (n=2**14) makes each hash ~50ms. Tests use a tiny cost."""
    from conflab_db import auth
    monkeypatch.setattr(auth, "SCRYPT_N", 2**4)


@pytest.fixture
def world(conn):
    """A small fictional conference used by permission tests."""
    from conflab_db import auth, conference

    u = {n: auth.register(conn, f"{n}@example.com", n, "password123")["id"]
         for n in ("org", "host_a", "host_b", "speaker", "attendee", "outsider")}
    conf = conference.create_conference(
        conn, u["org"], slug="test-conf", name="테스트 학회 (가상)",
        start_date="2026-10-15", end_date="2026-10-16", is_fictional=True)["id"]
    room = conference.add_room(conn, u["org"], conf, code="101", floor="1층", track="효율적 추론")["id"]
    room2 = conference.add_room(conn, u["org"], conf, code="102", floor="1층", track="LLM 에이전트")["id"]
    sa = conference.add_session(conn, u["org"], room, name="오전", starts_at="2026-10-15T10:00", ends_at="2026-10-15T11:40")["id"]
    sb = conference.add_session(conn, u["org"], room2, name="오전", starts_at="2026-10-15T10:00", ends_at="2026-10-15T11:40")["id"]
    conference.assign_host(conn, u["org"], sa, u["host_a"])
    conference.assign_host(conn, u["org"], sb, u["host_b"])
    ta = conference.add_talk(conn, u["host_a"], sa, title="발표 A", starts_at="2026-10-15T10:00", ends_at="2026-10-15T10:20")["id"]
    tb = conference.add_talk(conn, u["host_b"], sb, title="발표 B", starts_at="2026-10-15T10:00", ends_at="2026-10-15T10:20")["id"]
    tc = conference.add_talk(conn, u["host_a"], sa, title="발표 C", starts_at="2026-10-15T10:20", ends_at="2026-10-15T10:40")["id"]
    conference.add_speaker(conn, u["host_a"], ta, u["speaker"])
    auth.add_member(conn, u["attendee"], conf, u["attendee"], "attendee")
    return SimpleNamespace(conn=conn, u=u, conf=conf, room=room, room2=room2, sa=sa, sb=sb, ta=ta, tb=tb, tc=tc)
