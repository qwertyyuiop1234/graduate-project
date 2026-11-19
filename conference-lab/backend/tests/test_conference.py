import pytest

from conflab_db import auth, conference
from conflab_db.errors import Conflict, NotFound, PermissionDenied, ValidationError


def test_creator_becomes_organizer(world):
    assert "organizer" in auth.roles_of(world.conn, world.u["org"], world.conf)
    c = conference.get_conference(world.conn, world.conf)
    assert c["is_fictional"] == 1 and c["created_by"] == world.u["org"]


def test_only_organizer_builds_structure(world):
    c, u = world.conn, world.u
    with pytest.raises(PermissionDenied):
        conference.add_room(c, u["host_a"], world.conf, code="103")
    with pytest.raises(PermissionDenied):
        conference.add_session(c, u["host_a"], world.room, name="x", starts_at="2026-10-15T14:00", ends_at="2026-10-15T15:00")
    with pytest.raises(PermissionDenied):
        conference.add_common_event(c, u["attendee"], world.conf, name="점심", starts_at="2026-10-15T12:00", ends_at="2026-10-15T13:00")
    with pytest.raises(PermissionDenied):
        conference.assign_host(c, u["host_a"], world.sb, u["host_a"])


def test_duplicate_room_code_is_conflict(world):
    with pytest.raises(Conflict):
        conference.add_room(world.conn, world.u["org"], world.conf, code="101")


def test_assign_host_grants_host_role(world):
    assert auth.roles_of(world.conn, world.u["host_a"], world.conf) == {"host"}


def test_add_speaker_grants_speaker_role(world):
    assert auth.roles_of(world.conn, world.u["speaker"], world.conf) == {"speaker"}


def test_host_cannot_add_talk_to_other_session(world):
    with pytest.raises(PermissionDenied):
        conference.add_talk(world.conn, world.u["host_b"], world.sa, title="x",
                            starts_at="2026-10-15T10:40", ends_at="2026-10-15T11:00")


def test_talk_must_fit_inside_session(world):
    with pytest.raises(ValidationError, match="세션 시간.*안에 있어야 합니다"):
        conference.add_talk(world.conn, world.u["host_a"], world.sa, title="x",
                            starts_at="2026-10-15T11:30", ends_at="2026-10-15T11:50")


@pytest.mark.parametrize("start,end", [("13:00", "10:20"), ("10:00", "10:00")])
def test_talk_end_must_be_after_start_in_korean(world, start, end):
    message = f"종료 시간({end})은 시작 시간({start})보다 늦어야 합니다. 종료 시간을 확인해 주세요."
    with pytest.raises(ValidationError) as exc:
        conference.add_talk(world.conn, world.u["host_a"], world.sa, title="x",
                            starts_at=f"2026-10-15T{start}", ends_at=f"2026-10-15T{end}")
    assert str(exc.value) == message
    with pytest.raises(ValidationError) as exc:
        conference.update_talk(world.conn, world.u["host_a"], world.ta,
                               starts_at=f"2026-10-15T{start}", ends_at=f"2026-10-15T{end}")
    assert str(exc.value) == message


@pytest.mark.parametrize("who,manage_sa,edit_ta", [
    ("org", True, True),
    ("host_a", True, True),
    ("host_b", False, False),
    ("speaker", False, True),
    ("attendee", False, False),
    ("outsider", False, False),
])
def test_permission_matrix(world, who, manage_sa, edit_ta):
    uid = world.u[who]
    assert auth.can_manage_session(world.conn, uid, world.sa) is manage_sa
    assert auth.can_edit_talk(world.conn, uid, world.ta) is edit_ta


def test_speaker_updates_own_talk(world):
    t = conference.update_talk(world.conn, world.u["speaker"], world.ta, title="새 제목", abstract="초록")
    assert (t["title"], t["abstract"]) == ("새 제목", "초록")


def test_attendee_cannot_update_talk(world):
    with pytest.raises(PermissionDenied):
        conference.update_talk(world.conn, world.u["attendee"], world.ta, title="x")


def test_update_talk_rejects_unknown_field_and_bad_time(world):
    with pytest.raises(ValidationError):
        conference.update_talk(world.conn, world.u["org"], world.ta, session_id=1)
    with pytest.raises(ValidationError):
        conference.update_talk(world.conn, world.u["org"], world.ta, ends_at="2026-10-15T12:00")


def test_get_talk_includes_location(world):
    t = conference.get_talk(world.conn, world.ta)
    assert t["room_code"] == "101" and t["conference_id"] == world.conf and t["session_name"] == "오전"
    with pytest.raises(NotFound):
        conference.get_talk(world.conn, 999)


def test_timetable_lists_common_events_and_all_rooms(world):
    c, org = world.conn, world.u["org"]
    conference.add_common_event(c, org, world.conf, name="개회", starts_at="2026-10-15T09:30", ends_at="2026-10-15T10:00", place="그랜드볼룸")
    conference.add_common_event(c, org, world.conf, name="다음날 개회", starts_at="2026-10-16T09:30", ends_at="2026-10-16T10:00")
    tt = conference.timetable(c, world.conf, "2026-10-15")
    assert [e["name"] for e in tt["common_events"]] == ["개회"]
    assert [r["code"] for r in tt["rooms"]] == ["101", "102"]
    assert [t["title"] for t in tt["rooms"][0]["sessions"][0]["talks"]] == ["발표 A", "발표 C"]


def test_room_timetable_includes_common_events(world):
    c = world.conn
    conference.add_common_event(c, world.u["org"], world.conf, name="점심", starts_at="2026-10-15T12:00", ends_at="2026-10-15T13:00")
    rt = conference.room_timetable(c, world.room2, "2026-10-15")
    assert rt["room"]["code"] == "102"
    assert [e["name"] for e in rt["common_events"]] == ["점심"]
    assert [t["title"] for s in rt["sessions"] for t in s["talks"]] == ["발표 B"]
