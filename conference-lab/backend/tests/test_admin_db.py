"""Organizer management in conflab_db: conferences, members, roles, join codes, schedule edits, deletes."""
import re

import pytest

from conflab_db import analysis, auth, conference, material, members, personal
from conflab_db.errors import Conflict, NotFound, PermissionDenied, ValidationError


def roles(world, user, conf=None):
    return auth.roles_of(world.conn, world.u[user], conf or world.conf)


# ---------------------------------------------------------------- conferences

def test_create_conference_validates_and_lists_mine(world):
    c = conference.create_conference(world.conn, world.u["outsider"], name="세미나",
                                     start_date="2026-12-01", end_date="2026-12-01")
    assert re.fullmatch(r"[1-9][0-9]{11}", c["slug"])  # 서버가 발급한 12자리 주소
    assert auth.roles_of(world.conn, world.u["outsider"], c["id"]) == {"organizer"}
    mine = conference.list_conferences_of(world.conn, world.u["outsider"])
    assert [(x["slug"], x["roles"]) for x in mine] == [(c["slug"], ["organizer"])]
    for bad in (dict(slug="seminar-1"), dict(slug="012345678901"), dict(start_date="2026-12-02", end_date="2026-12-01"),
                dict(start_date="20261201"), dict(name=" ")):
        args = dict(name="n", start_date="2026-12-01", end_date="2026-12-01") | bad
        with pytest.raises(ValidationError):
            conference.create_conference(world.conn, world.u["outsider"], **args)
    with pytest.raises(Conflict):
        conference.create_conference(world.conn, world.u["outsider"], slug=c["slug"], name="n",
                                     start_date="2026-12-01", end_date="2026-12-01")


def test_update_conference_is_organizer_only(world):
    c = conference.update_conference(world.conn, world.u["org"], world.conf, name="새 이름", venue="B홀")
    assert (c["name"], c["venue"]) == ("새 이름", "B홀")
    with pytest.raises(PermissionDenied):
        conference.update_conference(world.conn, world.u["attendee"], world.conf, name="x")
    with pytest.raises(ValidationError):
        conference.update_conference(world.conn, world.u["org"], world.conf, end_date="2026-10-01")
    with pytest.raises(ValidationError):
        conference.update_conference(world.conn, world.u["org"], world.conf, slug="changed")


# ---------------------------------------------------------------- members

def test_list_members_shows_main_role(world):
    rows = {m["email"]: m for m in members.list_members(world.conn, world.conf)}
    assert rows["org@example.com"]["role"] == "organizer"
    assert rows["host_a@example.com"]["role"] == "host"
    assert rows["speaker@example.com"]["role"] == "speaker"
    assert rows["speaker@example.com"]["talk_ids"] == [world.ta]
    assert rows["attendee@example.com"]["role"] == "attendee"
    assert "outsider@example.com" not in rows


def test_add_member_creates_account_or_links_existing(world):
    new = members.add_member(world.conn, world.u["org"], world.conf, email="New@Example.com ", name="새 사람",
                             role="speaker")
    assert new["created"] and len(new["temp_password"]) == 12
    assert auth.login(world.conn, "new@example.com", new["temp_password"])["id"] == new["user"]["id"]
    assert auth.roles_of(world.conn, new["user"]["id"], world.conf) == {"speaker"}
    old = members.add_member(world.conn, world.u["org"], world.conf, email="outsider@example.com", name="무시됨",
                             role="attendee")
    assert not old["created"] and old["temp_password"] is None
    assert roles(world, "outsider") == {"attendee"}
    with pytest.raises(Conflict):
        members.add_member(world.conn, world.u["org"], world.conf, email="attendee@example.com", name="a",
                           role="attendee")
    with pytest.raises(ValidationError):
        members.add_member(world.conn, world.u["org"], world.conf, email="x@example.com", name="x", role="host")
    with pytest.raises(PermissionDenied):
        members.add_member(world.conn, world.u["attendee"], world.conf, email="y@example.com", name="y",
                           role="attendee")


def test_set_role_replaces_roles_and_clears_links(world):
    members.set_role(world.conn, world.u["org"], world.conf, world.u["speaker"], "attendee")
    assert roles(world, "speaker") == {"attendee"}
    assert world.conn.execute("SELECT count(*) AS n FROM talk_speaker").fetchone()["n"] == 0
    members.set_role(world.conn, world.u["org"], world.conf, world.u["host_a"], "organizer")
    assert roles(world, "host_a") == {"organizer"}
    assert world.conn.execute("SELECT count(*) AS n FROM session_host WHERE user_id = ?",
                              (world.u["host_a"],)).fetchone()["n"] == 0
    with pytest.raises(NotFound):
        members.set_role(world.conn, world.u["org"], world.conf, world.u["outsider"], "attendee")


def test_last_organizer_is_protected(world):
    with pytest.raises(Conflict):
        members.set_role(world.conn, world.u["org"], world.conf, world.u["org"], "attendee")
    with pytest.raises(Conflict):
        members.remove_member(world.conn, world.u["org"], world.conf, world.u["org"])
    members.set_role(world.conn, world.u["org"], world.conf, world.u["attendee"], "organizer")
    members.remove_member(world.conn, world.u["attendee"], world.conf, world.u["org"])
    assert roles(world, "org") == set()


def test_remove_member_keeps_account_and_notes(world):
    personal.upsert_note(world.conn, world.u["speaker"], world.ta, "메모")
    members.remove_member(world.conn, world.u["org"], world.conf, world.u["speaker"])
    assert roles(world, "speaker") == set()
    assert auth.get_user(world.conn, world.u["speaker"])["email"] == "speaker@example.com"
    assert world.conn.execute("SELECT count(*) AS n FROM note").fetchone()["n"] == 1
    assert world.conn.execute("SELECT count(*) AS n FROM talk_speaker").fetchone()["n"] == 0


def test_import_csv_all_or_nothing(world):
    good = "email,name,role\na1@example.com,가,attendee\nouttsider2@example.com,나,speaker\noutsider@example.com,외부,organizer\n"
    out = members.import_csv(world.conn, world.u["org"], world.conf, good)
    assert [(r["email"], r["created"]) for r in out] == [
        ("a1@example.com", True), ("outtsider2@example.com", True), ("outsider@example.com", False)]
    assert roles(world, "outsider") == {"organizer"}

    before = world.conn.execute("SELECT count(*) AS n FROM user").fetchone()["n"]
    bad = "email,name,role\nb1@example.com,가,attendee\nnot-an-email,나,attendee\nb1@example.com,다,speaker\nb2@example.com,,host\n"
    with pytest.raises(ValidationError) as e:
        members.import_csv(world.conn, world.u["org"], world.conf, bad)
    msg = str(e.value)
    assert "3행" in msg and "4행" in msg and "5행" in msg and "2행" not in msg
    assert world.conn.execute("SELECT count(*) AS n FROM user").fetchone()["n"] == before
    with pytest.raises(ValidationError):
        members.import_csv(world.conn, world.u["org"], world.conf, "mail,name\nx@example.com,x\n")
    with pytest.raises(ValidationError):
        members.import_csv(world.conn, world.u["org"], world.conf, "email,name,role\nattendee@example.com,a,attendee\n")


def test_join_code_flow(world):
    code = members.set_join_code(world.conn, world.u["org"], world.conf)
    assert len(code) == 8 and code.isalnum() and code == code.upper()
    c = members.join_by_code(world.conn, world.u["outsider"], code.lower())
    assert c["id"] == world.conf and roles(world, "outsider") == {"attendee"}
    members.join_by_code(world.conn, world.u["org"], code)  # 이미 멤버면 역할을 바꾸지 않는다
    assert roles(world, "org") == {"organizer"}
    new_code = members.set_join_code(world.conn, world.u["org"], world.conf)
    assert new_code != code
    with pytest.raises(NotFound):
        members.join_by_code(world.conn, world.u["outsider"], code)
    members.clear_join_code(world.conn, world.u["org"], world.conf)
    with pytest.raises(NotFound):
        members.join_by_code(world.conn, world.u["outsider"], new_code)
    with pytest.raises(PermissionDenied):
        members.set_join_code(world.conn, world.u["attendee"], world.conf)


# ---------------------------------------------------------------- schedule edits

def test_room_session_event_updates_check_time(world):
    r = conference.update_room(world.conn, world.u["org"], world.room, name="큰 방", track="새 트랙")
    assert (r["name"], r["track"]) == ("큰 방", "새 트랙")
    s = conference.update_session(world.conn, world.u["org"], world.sa, name="오전 1", ends_at="2026-10-15T12:00")
    assert (s["name"], s["ends_at"]) == ("오전 1", "2026-10-15T12:00")
    with pytest.raises(ValidationError):  # 발표(10:00–10:40)가 세션 밖으로 나간다
        conference.update_session(world.conn, world.u["org"], world.sa, starts_at="2026-10-15T10:30")
    with pytest.raises(ValidationError):  # 학회 기간 밖
        conference.add_session(world.conn, world.u["org"], world.room, name="x",
                               starts_at="2026-11-01T10:00", ends_at="2026-11-01T11:00")
    with pytest.raises(ValidationError):
        conference.add_common_event(world.conn, world.u["org"], world.conf, name="x",
                                    starts_at="2026-10-15 12:00", ends_at="2026-10-15T13:00")
    e = conference.add_common_event(world.conn, world.u["org"], world.conf, name="점심",
                                    starts_at="2026-10-15T12:00", ends_at="2026-10-15T13:00")
    e = conference.update_common_event(world.conn, world.u["org"], e["id"], place="2층")
    assert e["place"] == "2층"
    with pytest.raises(PermissionDenied):
        conference.update_session(world.conn, world.u["host_a"], world.sa, name="호스트는 못 함")


def test_set_talk_speaker_requires_speaker_member(world):
    conference.set_talk_speaker(world.conn, world.u["org"], world.tc, world.u["speaker"])
    sched = conference.schedule(world.conn, world.conf)
    talks = {t["id"]: t for r in sched["rooms"] for s in r["sessions"] for t in s["talks"]}
    assert talks[world.tc]["speaker_user_id"] == world.u["speaker"]
    with pytest.raises(ValidationError):
        conference.set_talk_speaker(world.conn, world.u["org"], world.tc, world.u["attendee"])
    conference.set_talk_speaker(world.conn, world.u["org"], world.tc, None)
    sched = conference.schedule(world.conn, world.conf)
    talks = {t["id"]: t for r in sched["rooms"] for s in r["sessions"] for t in s["talks"]}
    assert talks[world.tc]["speaker_user_id"] is None


def test_delete_preview_and_delete(world):
    m = material.add_material(world.conn, world.u["org"], world.ta, file_path="f.pdf", sha256="0" * 64,
                              mime="application/pdf", ai_processing="allowed")
    slide = material.add_slide(world.conn, m["id"], 1)["id"]
    personal.save_schedule(world.conn, world.u["attendee"], world.ta)
    personal.upsert_note(world.conn, world.u["attendee"], world.ta, "노트", slide_id=slide)
    analysis.save_analysis(world.conn, world.u["attendee"], world.ta, gen_mode="a", model_id="m", items=[])

    p = conference.delete_preview(world.conn, world.u["org"], "room", world.room)
    assert p == {"sessions": 1, "talks": 2, "materials": 1, "schedule_items": 1, "notes": 1, "analyses": 1}
    assert conference.delete_preview(world.conn, world.u["org"], "talk", world.tc)["notes"] == 0
    with pytest.raises(PermissionDenied):
        conference.delete_preview(world.conn, world.u["attendee"], "talk", world.ta)
    with pytest.raises(ValidationError):
        conference.delete_preview(world.conn, world.u["org"], "user", 1)

    conference.delete_talk(world.conn, world.u["org"], world.ta)
    assert world.conn.execute("SELECT count(*) AS n FROM note").fetchone()["n"] == 0
    conference.delete_session(world.conn, world.u["org"], world.sb)
    conference.delete_room(world.conn, world.u["org"], world.room)
    assert world.conn.execute("SELECT count(*) AS n FROM talk").fetchone()["n"] == 0
    e = conference.add_common_event(world.conn, world.u["org"], world.conf, name="점심",
                                    starts_at="2026-10-15T12:00", ends_at="2026-10-15T13:00")
    conference.delete_common_event(world.conn, world.u["org"], e["id"])
    with pytest.raises(NotFound):
        conference.delete_talk(world.conn, world.u["org"], world.ta)
    with pytest.raises(PermissionDenied):
        conference.delete_room(world.conn, world.u["attendee"], world.room2)


def test_schedule_covers_all_days(world):
    conference.add_session(world.conn, world.u["org"], world.room, name="둘째 날",
                           starts_at="2026-10-16T10:00", ends_at="2026-10-16T11:00")
    sched = conference.schedule(world.conn, world.conf)
    names = [s["name"] for r in sched["rooms"] for s in r["sessions"]]
    assert "둘째 날" in names and sched["conference"]["id"] == world.conf


@pytest.mark.parametrize("header", ["", "\ufeffemail,name,role\n"])
def test_csv_optional_header_and_default_roles(world, header):
    text = header + 'a@example.com,가\nb@example.com,나,\nc@example.com,다, null \nd@example.com,"이름, 쉼표",speaker\n'
    result = members.import_csv(world.conn, world.u['org'], world.conf, text)
    assert [r['role'] for r in result] == ['attendee', 'attendee', 'attendee', 'speaker']
    assert result[-1]['name'] == '이름, 쉼표'


def test_headerless_csv_error_line_and_atomic_validation(world):
    with pytest.raises(ValidationError, match='3행'):
        members.import_csv(world.conn, world.u['org'], world.conf,
                           '\na@example.com,가\nb@example.com,나,invalid\n')
    assert world.conn.execute("SELECT id FROM user WHERE email='a@example.com'").fetchone() is None
    with pytest.raises(ValidationError, match='1행'):
        members.import_csv(world.conn, world.u['org'], world.conf, 'a@example.com,가,speaker,extra')
