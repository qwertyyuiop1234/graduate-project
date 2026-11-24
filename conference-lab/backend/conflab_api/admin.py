"""Organizer admin API and the conference list (docs/superpowers/specs/2026-11-17-admin-page-design.md).

Every /api/admin/{slug} route checks that the caller is an organizer of that conference.
A room, session, talk, or event id from another conference answers 404.
Errors use the app's mapping: 403 PermissionDenied, 404 NotFound, 409 Conflict, 422 ValidationError.
"""
import sqlite3
from collections.abc import Callable

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel

from conflab_db import auth, conference, members
from conflab_db.errors import Conflict, NotFound
from . import invite_mail


class ConferenceIn(BaseModel):
    name: str
    start_date: str
    end_date: str
    venue: str | None = None
    address: str | None = None


class ConferenceEdit(BaseModel):
    name: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    venue: str | None = None
    address: str | None = None


class JoinIn(BaseModel):
    code: str


class MemberIn(BaseModel):
    send_email: bool = False
    email: str
    name: str
    role: str


class RoleIn(BaseModel):
    role: str


class InviteIn(BaseModel):
    reset_password: bool = False


class CsvIn(BaseModel):
    send_email: bool = False
    text: str


class RoomIn(BaseModel):
    code: str | None = None
    name: str | None = None
    floor: str | None = None
    track: str | None = None
    location_note: str | None = None


class SessionIn(BaseModel):
    room_id: int | None = None
    name: str | None = None
    starts_at: str | None = None
    ends_at: str | None = None


class TalkIn(BaseModel):
    session_id: int | None = None
    title: str | None = None
    subtitle: str | None = None
    abstract: str | None = None
    speaker_name: str | None = None
    starts_at: str | None = None
    ends_at: str | None = None
    speaker_user_id: int | None = None


class EventIn(BaseModel):
    name: str | None = None
    starts_at: str | None = None
    ends_at: str | None = None
    place: str | None = None


def _given(body: BaseModel, *exclude: str) -> dict:
    """Only the fields the client actually sent (so an omitted field is left as is)."""
    return {k: getattr(body, k) for k in body.model_fields_set if k not in exclude}


def build_router(db: Callable, current_user: Callable) -> APIRouter:
    router = APIRouter()

    def organizer_conf(slug: str, conn: sqlite3.Connection, user_id: int) -> dict:
        conf = conference.get_conference_by_slug(conn, slug)
        # 멤버가 아니면 학회가 있는지도 알리지 않는다 (없는 주소와 같은 404). 멤버인데 주최자가 아니면 403
        if not auth.roles_of(conn, user_id, conf["id"]):
            raise NotFound("conference")
        auth.require_role(conn, user_id, conf["id"], "organizer")
        return conf

    def sender_of(conn: sqlite3.Connection, user_id: int) -> dict:
        return {"email": auth.get_user(conn, user_id)["email"], "invited": members.is_invited_account(conn, user_id)}

    def refuse_sender_accounts(created_emails: list[str]) -> None:
        # 운영자 발송 계정을 초대로 만들면 초대한 사람이 그 비밀번호를 안다 (호출한 쪽의 with conn이 되돌린다)
        taken = sorted(set(e.lower() for e in created_emails) & invite_mail.allowed_senders())
        if taken:
            raise Conflict(f"운영자 메일 발송 계정은 초대로 만들 수 없어요: {', '.join(taken)}")

    def owned(conn: sqlite3.Connection, conf: dict, kind: str, row_id: int) -> None:
        if conference.conference_id_of(conn, kind, row_id) != conf["id"]:
            raise NotFound(kind)

    # ------------------------------------------------------------ my conferences

    @router.get("/api/conferences")
    def my_conferences(user_id: int = Depends(current_user), conn: sqlite3.Connection = Depends(db)) -> list[dict]:
        return conference.list_conferences_of(conn, user_id)

    @router.post("/api/conferences")
    def create_conference(body: ConferenceIn, user_id: int = Depends(current_user),
                          conn: sqlite3.Connection = Depends(db)) -> dict:
        with conn:
            return conference.create_conference(conn, user_id, **body.model_dump())

    @router.post("/api/conferences/join")
    def join(body: JoinIn, user_id: int = Depends(current_user), conn: sqlite3.Connection = Depends(db)) -> dict:
        with conn:
            members.check_join_attempts(conn, user_id)
        try:
            with conn:
                conf = members.join_by_code(conn, user_id, body.code)
        except NotFound:
            with conn:
                members.record_failed_join(conn, user_id)
            raise
        return {"slug": conf["slug"], "name": conf["name"]}

    # ------------------------------------------------------------ conference info and join code

    @router.get("/api/admin/{slug}")
    def info(slug: str, user_id: int = Depends(current_user), conn: sqlite3.Connection = Depends(db)) -> dict:
        return organizer_conf(slug, conn, user_id)

    @router.put("/api/admin/{slug}")
    def edit_info(slug: str, body: ConferenceEdit, user_id: int = Depends(current_user),
                  conn: sqlite3.Connection = Depends(db)) -> dict:
        conf = organizer_conf(slug, conn, user_id)
        with conn:
            return conference.update_conference(conn, user_id, conf["id"], **_given(body))

    @router.post("/api/admin/{slug}/join-code")
    def new_code(slug: str, user_id: int = Depends(current_user), conn: sqlite3.Connection = Depends(db)) -> dict:
        conf = organizer_conf(slug, conn, user_id)
        with conn:
            return {"join_code": members.set_join_code(conn, user_id, conf["id"])}

    @router.delete("/api/admin/{slug}/join-code")
    def close_code(slug: str, user_id: int = Depends(current_user), conn: sqlite3.Connection = Depends(db)) -> dict:
        conf = organizer_conf(slug, conn, user_id)
        with conn:
            members.clear_join_code(conn, user_id, conf["id"])
        return {"join_code": None}

    # ------------------------------------------------------------ members

    @router.get("/api/admin/{slug}/members")
    def member_list(slug: str, user_id: int = Depends(current_user),
                    conn: sqlite3.Connection = Depends(db)) -> list[dict]:
        conf = organizer_conf(slug, conn, user_id)
        return members.list_members(conn, conf["id"])

    @router.post("/api/admin/{slug}/members")
    def member_add(slug: str, body: MemberIn, response: Response, user_id: int = Depends(current_user),
                   conn: sqlite3.Connection = Depends(db)) -> dict:
        conf = organizer_conf(slug, conn, user_id)
        with conn:
            result = members.add_member(conn, user_id, conf["id"], **body.model_dump(exclude={"send_email"}))
            refuse_sender_accounts([result["user"]["email"]] if result["created"] else [])
        response.headers["Cache-Control"] = "no-store"
        return invite_mail.deliver(conf, result, body.send_email, sender_of(conn, user_id))

    @router.post("/api/admin/{slug}/members/csv")
    def member_csv(slug: str, body: CsvIn, response: Response, user_id: int = Depends(current_user),
                   conn: sqlite3.Connection = Depends(db)) -> list[dict]:
        conf = organizer_conf(slug, conn, user_id)
        with conn:  # 한 행이라도 실패하면 전부 되돌린다
            results = members.import_csv(conn, user_id, conf["id"], body.text)
            refuse_sender_accounts([row["email"] for row in results if row["created"]])
        response.headers["Cache-Control"] = "no-store"
        sender = sender_of(conn, user_id)
        return [invite_mail.deliver(conf, row, body.send_email, sender) for row in results]

    @router.get("/api/admin/{slug}/mail-status")
    def mail_status(slug: str, user_id: int = Depends(current_user), conn: sqlite3.Connection = Depends(db)) -> dict:
        organizer_conf(slug, conn, user_id)
        return invite_mail.status(sender_of(conn, user_id))

    @router.post("/api/admin/{slug}/members/{member_id}/invite")
    def member_invite(slug: str, member_id: int, body: InviteIn, response: Response,
                      user_id: int = Depends(current_user), conn: sqlite3.Connection = Depends(db)) -> dict:
        conf = organizer_conf(slug, conn, user_id)
        with conn:
            result = members.prepare_invitation(conn, user_id, conf["id"], member_id, body.reset_password)
        response.headers["Cache-Control"] = "no-store"
        return invite_mail.deliver(conf, result, True, sender_of(conn, user_id))

    @router.put("/api/admin/{slug}/members/{member_id}")
    def member_role(slug: str, member_id: int, body: RoleIn, user_id: int = Depends(current_user),
                    conn: sqlite3.Connection = Depends(db)) -> dict:
        conf = organizer_conf(slug, conn, user_id)
        with conn:
            members.set_role(conn, user_id, conf["id"], member_id, body.role)
        return {"ok": True}

    @router.delete("/api/admin/{slug}/members/{member_id}")
    def member_remove(slug: str, member_id: int, user_id: int = Depends(current_user),
                      conn: sqlite3.Connection = Depends(db)) -> dict:
        conf = organizer_conf(slug, conn, user_id)
        with conn:
            members.remove_member(conn, user_id, conf["id"], member_id)
        return {"ok": True}

    # ------------------------------------------------------------ schedule

    @router.get("/api/admin/{slug}/schedule")
    def full_schedule(slug: str, user_id: int = Depends(current_user),
                      conn: sqlite3.Connection = Depends(db)) -> dict:
        conf = organizer_conf(slug, conn, user_id)
        return conference.schedule(conn, conf["id"])

    @router.post("/api/admin/{slug}/rooms")
    def room_add(slug: str, body: RoomIn, user_id: int = Depends(current_user),
                 conn: sqlite3.Connection = Depends(db)) -> dict:
        conf = organizer_conf(slug, conn, user_id)
        with conn:
            return conference.add_room(conn, user_id, conf["id"], **{"code": "", **_given(body)})

    @router.put("/api/admin/{slug}/rooms/{room_id}")
    def room_edit(slug: str, room_id: int, body: RoomIn, user_id: int = Depends(current_user),
                  conn: sqlite3.Connection = Depends(db)) -> dict:
        conf = organizer_conf(slug, conn, user_id)
        owned(conn, conf, "room", room_id)
        with conn:
            return conference.update_room(conn, user_id, room_id, **_given(body))

    @router.post("/api/admin/{slug}/sessions")
    def session_add(slug: str, body: SessionIn, user_id: int = Depends(current_user),
                    conn: sqlite3.Connection = Depends(db)) -> dict:
        conf = organizer_conf(slug, conn, user_id)
        owned(conn, conf, "room", body.room_id or 0)
        with conn:
            return conference.add_session(conn, user_id, body.room_id, name=body.name or "",
                                          starts_at=body.starts_at or "", ends_at=body.ends_at or "")

    @router.put("/api/admin/{slug}/sessions/{session_id}")
    def session_edit(slug: str, session_id: int, body: SessionIn, user_id: int = Depends(current_user),
                     conn: sqlite3.Connection = Depends(db)) -> dict:
        conf = organizer_conf(slug, conn, user_id)
        owned(conn, conf, "session", session_id)
        with conn:
            return conference.update_session(conn, user_id, session_id, **_given(body, "room_id"))

    @router.post("/api/admin/{slug}/talks")
    def talk_add(slug: str, body: TalkIn, user_id: int = Depends(current_user),
                 conn: sqlite3.Connection = Depends(db)) -> dict:
        conf = organizer_conf(slug, conn, user_id)
        owned(conn, conf, "session", body.session_id or 0)
        with conn:
            talk = conference.add_talk(conn, user_id, body.session_id, title=body.title or "",
                                       starts_at=body.starts_at or "", ends_at=body.ends_at or "",
                                       subtitle=body.subtitle, abstract=body.abstract, speaker_name=body.speaker_name)
            if body.speaker_user_id is not None:
                conference.set_talk_speaker(conn, user_id, talk["id"], body.speaker_user_id)
        return talk

    @router.put("/api/admin/{slug}/talks/{talk_id}")
    def talk_edit(slug: str, talk_id: int, body: TalkIn, user_id: int = Depends(current_user),
                  conn: sqlite3.Connection = Depends(db)) -> dict:
        conf = organizer_conf(slug, conn, user_id)
        owned(conn, conf, "talk", talk_id)
        with conn:
            talk = conference.update_talk(conn, user_id, talk_id, **_given(body, "session_id", "speaker_user_id"))
            if "speaker_user_id" in body.model_fields_set:
                conference.set_talk_speaker(conn, user_id, talk_id, body.speaker_user_id)
        return talk

    @router.post("/api/admin/{slug}/events")
    def event_add(slug: str, body: EventIn, user_id: int = Depends(current_user),
                  conn: sqlite3.Connection = Depends(db)) -> dict:
        conf = organizer_conf(slug, conn, user_id)
        with conn:
            return conference.add_common_event(conn, user_id, conf["id"], name=body.name or "",
                                               starts_at=body.starts_at or "", ends_at=body.ends_at or "",
                                               place=body.place)

    @router.put("/api/admin/{slug}/events/{event_id}")
    def event_edit(slug: str, event_id: int, body: EventIn, user_id: int = Depends(current_user),
                   conn: sqlite3.Connection = Depends(db)) -> dict:
        conf = organizer_conf(slug, conn, user_id)
        owned(conn, conf, "event", event_id)
        with conn:
            return conference.update_common_event(conn, user_id, event_id, **_given(body))

    # ------------------------------------------------------------ delete (with a preview first)

    deleters = {"rooms": ("room", conference.delete_room), "sessions": ("session", conference.delete_session),
                "talks": ("talk", conference.delete_talk), "events": ("event", conference.delete_common_event)}

    @router.get("/api/admin/{slug}/{kind}/{row_id}/delete-preview")
    def delete_preview(slug: str, kind: str, row_id: int, user_id: int = Depends(current_user),
                       conn: sqlite3.Connection = Depends(db)) -> dict:
        conf = organizer_conf(slug, conn, user_id)
        if kind not in deleters:
            raise NotFound(kind)
        owned(conn, conf, deleters[kind][0], row_id)
        return conference.delete_preview(conn, user_id, deleters[kind][0], row_id)

    @router.delete("/api/admin/{slug}/{kind}/{row_id}")
    def delete_row(slug: str, kind: str, row_id: int, user_id: int = Depends(current_user),
                   conn: sqlite3.Connection = Depends(db)) -> dict:
        conf = organizer_conf(slug, conn, user_id)
        if kind not in deleters:
            raise NotFound(kind)
        owned(conn, conf, deleters[kind][0], row_id)
        with conn:
            deleters[kind][1](conn, user_id, row_id)
        return {"ok": True}

    return router
