"""FastAPI server for the DB-connected mockup (mockups/index-v3.html).

Run:  uv run uvicorn conflab_api.app:app --reload
DB:   CONFLAB_DB env var, default data.nosync/conflab.db (create it with python -m conflab_db.seed)

Login sessions live in memory, so restarting the server logs everyone out.
Every permission check happens here or in conflab_db, never only in the screen (AGENTS.md §3).
"""
import os
import secrets
import sqlite3
from collections.abc import Iterator
from pathlib import Path

from fastapi import Cookie, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from conflab_db import analysis, auth, conference, log, material, open_db, personal
from conflab_db.errors import AuthError, Conflict, NotFound, PermissionDenied, ValidationError

from . import mock_analysis

DB_PATH = os.environ.get("CONFLAB_DB", "data.nosync/conflab.db")
PAGE = Path(__file__).resolve().parents[2] / "mockups" / "index-v3.html"
COOKIE = "cl_session"

app = FastAPI(title="Conference Lab API (prototype)")
_sessions: dict[str, int] = {}  # token -> user id

_STATUS = {NotFound: 404, PermissionDenied: 403, Conflict: 409, ValidationError: 422, AuthError: 401}
for _err, _code in _STATUS.items():
    app.add_exception_handler(
        _err, lambda _req, exc, code=_code: JSONResponse({"detail": str(exc)}, status_code=code))


# ---------------------------------------------------------------- plumbing

def db() -> Iterator[sqlite3.Connection]:
    # FastAPI may open this in one worker thread and run the endpoint in another.
    # The connection still serves one request at a time.
    conn = open_db(DB_PATH, check_same_thread=False)
    try:
        yield conn
    finally:
        conn.close()


def current_user(cl_session: str | None = Cookie(default=None)) -> int:
    user_id = _sessions.get(cl_session or "")
    if user_id is None:
        raise HTTPException(401, "login required")
    return user_id


def _member(conn: sqlite3.Connection, user_id: int, conference_id: int) -> None:
    if not auth.roles_of(conn, user_id, conference_id):
        raise PermissionDenied("you are not a member of this conference")


def _talk(conn: sqlite3.Connection, user_id: int, talk_id: int) -> dict:
    t = conference.get_talk(conn, talk_id)
    _member(conn, user_id, t["conference_id"])
    return t


# ---------------------------------------------------------------- page

@app.get("/", include_in_schema=False)
def page() -> FileResponse:
    # no-store: the browser must not show an old cached page (e.g. a static server's index.html on the same port)
    return FileResponse(PAGE, headers={"Cache-Control": "no-store"})


# ---------------------------------------------------------------- auth

class LoginIn(BaseModel):
    email: str
    password: str


@app.post("/api/login")
def login(body: LoginIn, response: Response, conn: sqlite3.Connection = Depends(db)) -> dict:
    user = auth.login(conn, body.email, body.password)
    token = secrets.token_urlsafe(32)
    _sessions[token] = user["id"]
    response.set_cookie(COOKIE, token, httponly=True, samesite="lax")
    return user


@app.post("/api/logout")
def logout(response: Response, cl_session: str | None = Cookie(default=None)) -> dict:
    _sessions.pop(cl_session or "", None)
    response.delete_cookie(COOKIE)
    return {"ok": True}


@app.get("/api/me")
def me(user_id: int = Depends(current_user), conn: sqlite3.Connection = Depends(db)) -> dict:
    return auth.get_user(conn, user_id)


# ---------------------------------------------------------------- conference

@app.get("/api/conferences/{slug}")
def conference_view(slug: str, user_id: int = Depends(current_user), conn: sqlite3.Connection = Depends(db)) -> dict:
    """Conference, first-day timetable, and per-talk material flags."""
    conf = conference.get_conference_by_slug(conn, slug)
    roles = auth.roles_of(conn, user_id, conf["id"])
    if not roles:
        raise PermissionDenied("you are not a member of this conference")
    tt = conference.timetable(conn, conf["id"], conf["start_date"])
    for r in tt["rooms"]:
        for s in r["sessions"]:
            for t in s["talks"]:
                reason = material.ai_usable_slides(conn, t["id"])["reason"]
                t["no_material"] = reason == "no_material"
                t["ai_allowed"] = reason != "ai_not_allowed"
    return {"conference": conf, "roles": sorted(roles), "timetable": tt}


@app.get("/api/conferences/{slug}/mine")
def my_state(slug: str, user_id: int = Depends(current_user), conn: sqlite3.Connection = Depends(db)) -> dict:
    """Everything private to the user in this conference: profile, schedule, dismissed recommendations."""
    conf = conference.get_conference_by_slug(conn, slug)
    _member(conn, user_id, conf["id"])
    return {
        "profile": personal.get_profile(conn, user_id, user_id),
        "schedule": [{"talk_id": s["talk_id"], "status": s["status"]}
                     for s in personal.my_schedule(conn, user_id, conf["id"])],
        "dismissed": analysis.dismissed_talks(conn, user_id, conf["id"]),
    }


class ProfileIn(BaseModel):
    topic: str
    problem: str
    keywords: list[str]


@app.put("/api/profile")
def save_profile(body: ProfileIn, user_id: int = Depends(current_user), conn: sqlite3.Connection = Depends(db)) -> dict:
    with conn:
        return personal.upsert_profile(conn, user_id, topic=body.topic, problem=body.problem, keywords=body.keywords)


class ScheduleIn(BaseModel):
    status: str = "attend"


@app.put("/api/schedule/{talk_id}")
def save_schedule(talk_id: int, body: ScheduleIn, user_id: int = Depends(current_user),
                  conn: sqlite3.Connection = Depends(db)) -> dict:
    _talk(conn, user_id, talk_id)
    with conn:
        personal.save_schedule(conn, user_id, talk_id, body.status)
        log.log_event(conn, user_id, "schedule_save", {"talk_id": talk_id, "status": body.status})
    return {"ok": True}


@app.delete("/api/schedule/{talk_id}")
def remove_schedule(talk_id: int, user_id: int = Depends(current_user), conn: sqlite3.Connection = Depends(db)) -> dict:
    with conn:
        personal.remove_schedule(conn, user_id, talk_id)
        log.log_event(conn, user_id, "schedule_remove", {"talk_id": talk_id})
    return {"ok": True}


@app.post("/api/recommendations/{talk_id}/dismiss")
def dismiss(talk_id: int, user_id: int = Depends(current_user), conn: sqlite3.Connection = Depends(db)) -> dict:
    _talk(conn, user_id, talk_id)
    with conn:
        analysis.add_feedback(conn, user_id, "irrelevant", recommended_talk_id=talk_id)
    return {"ok": True}


# ---------------------------------------------------------------- talk detail

def _analysis_view(conn: sqlite3.Connection, user_id: int, a: dict | None) -> dict | None:
    if a is None:
        return None
    fb = analysis.item_feedback(conn, user_id, a["id"])
    return {
        "id": a["id"], "created_at": a["created_at"], "included_notes": bool(a["included_notes"]),
        "model_id": a["model_id"],
        "items": [{"id": i["id"], "kind": i["kind"], "text": i["text"], "evidence_status": i["evidence_status"],
                   "pages": [e["page_no"] for e in i["evidence"]], "saved": bool(i["saved_to_note"]),
                   "feedback": fb.get(i["id"])} for i in a["items"]],
    }


@app.get("/api/talks/{talk_id}")
def talk_detail(talk_id: int, user_id: int = Depends(current_user), conn: sqlite3.Connection = Depends(db)) -> dict:
    """Slides the user may view, the user's notes, latest analysis, and saved analysis items."""
    t = _talk(conn, user_id, talk_id)
    gate_reason = material.ai_usable_slides(conn, talk_id)["reason"]
    mats = material.list_materials(conn, user_id, talk_id)
    slides = []
    if mats:
        for s in material.list_slides(conn, user_id, mats[0]["id"]):
            slides.append({"id": s["id"], "page_no": s["page_no"], "failed": bool(s["extraction_failed"]),
                           "text": " · ".join(p["text"] for p in s["parts"] if p["tier"] != "T3")})
    access = "ok" if mats else "no_material" if gate_reason == "no_material" else "denied"
    notes = personal.list_notes(conn, user_id, user_id, talk_id)
    return {
        "talk": {"id": t["id"], "title": t["title"]},
        "access": access,
        "slides": slides,
        "notes": {str(n["page_no"]): n["body"] for n in notes if n["slide_id"] is not None},
        "memo": next((n["body"] for n in notes if n["slide_id"] is None), ""),
        "analysis": _analysis_view(conn, user_id, analysis.latest_analysis(conn, user_id, talk_id)),
        "saved_items": [{"id": i["id"], "kind": i["kind"], "text": i["text"],
                         "pages": [e["page_no"] for e in i["evidence"]]}
                        for i in analysis.saved_items(conn, user_id, talk_id)],
    }


class NoteIn(BaseModel):
    slide_id: int | None = None
    body: str


@app.put("/api/talks/{talk_id}/notes")
def save_note(talk_id: int, body: NoteIn, user_id: int = Depends(current_user),
              conn: sqlite3.Connection = Depends(db)) -> dict:
    _talk(conn, user_id, talk_id)
    with conn:
        personal.upsert_note(conn, user_id, talk_id, body.body, slide_id=body.slide_id)
    return {"ok": True}


class AnalysisIn(BaseModel):
    include_notes: bool = False


@app.post("/api/talks/{talk_id}/analysis")
def run_analysis(talk_id: int, body: AnalysisIn, user_id: int = Depends(current_user),
                 conn: sqlite3.Connection = Depends(db)) -> dict:
    t = _talk(conn, user_id, talk_id)
    with conn:
        analysis_id = mock_analysis.run(conn, user_id, t, include_notes=body.include_notes)
        if analysis_id is None:
            raise HTTPException(409, "근거 자료 없음: 이 발표 자료는 분석에 쓸 수 없음")
        log.log_event(conn, user_id, "analysis_run",
                      {"talk_id": talk_id, "analysis_id": analysis_id, "included_notes": body.include_notes})
    return _analysis_view(conn, user_id, analysis.get_analysis(conn, user_id, analysis_id))


@app.post("/api/analysis-items/{item_id}/save")
def save_item(item_id: int, user_id: int = Depends(current_user), conn: sqlite3.Connection = Depends(db)) -> dict:
    with conn:
        analysis.mark_saved_to_note(conn, user_id, item_id)
        log.log_event(conn, user_id, "analysis_item_saved", {"item_id": item_id})
    return {"ok": True}


@app.delete("/api/analysis-items/{item_id}/save")
def unsave_item(item_id: int, user_id: int = Depends(current_user), conn: sqlite3.Connection = Depends(db)) -> dict:
    with conn:
        analysis.unmark_saved_to_note(conn, user_id, item_id)
    return {"ok": True}


class FeedbackIn(BaseModel):
    label: str


@app.post("/api/analysis-items/{item_id}/feedback")
def item_feedback(item_id: int, body: FeedbackIn, user_id: int = Depends(current_user),
                  conn: sqlite3.Connection = Depends(db)) -> dict:
    with conn:
        analysis.add_feedback(conn, user_id, body.label, analysis_item_id=item_id)
    return {"ok": True}


@app.exception_handler(sqlite3.OperationalError)
def _db_error(_req: Request, exc: sqlite3.OperationalError) -> JSONResponse:
    return JSONResponse({"detail": f"database error: {exc}"}, status_code=500)
