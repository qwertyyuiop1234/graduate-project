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

from conflab_db import analysis, auth, conference, demo, log, material, open_db, personal
from conflab_db.errors import AuthError, Conflict, NotFound, PermissionDenied, ValidationError

from . import admin, mock_analysis, real_analysis

DB_PATH = os.environ.get("CONFLAB_DB", "data.nosync/conflab.db")
PAGE = Path(__file__).resolve().parents[2] / "mockups" / "index-v3.html"
# 슬라이드 이미지는 이 폴더 아래 파일만 내보낸다 (실제 데모 덱의 PNG: prototype/data.nosync/extracted)
IMAGE_ROOT = Path(os.environ.get("CONFLAB_IMAGE_ROOT",
                                  Path(__file__).resolve().parents[2] / "prototype" / "data.nosync" / "extracted")).resolve()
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


# 내 학회 목록·새 학회·참가 코드, 주최자 관리 API (admin.py)
app.include_router(admin.build_router(db, current_user))


# ---------------------------------------------------------------- page

@app.get("/", include_in_schema=False)
def page() -> FileResponse:
    # no-store: the browser must not show an old cached page (e.g. a static server's index.html on the same port)
    return FileResponse(PAGE, headers={"Cache-Control": "no-store"})


# React 참가자 화면 (frontend/, `npm run build` 결과). 빌드가 없으면 목업(/)만 쓴다
FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if FRONTEND_DIST.is_dir():
    from fastapi.staticfiles import StaticFiles

    app.mount("/app", StaticFiles(directory=FRONTEND_DIST, html=True), name="app")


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
                t["ai_reason"] = reason  # None이면 분석 가능. not_ready·no_usable_slides도 구분해 보여 준다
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

def _image_file(image_path: str | None) -> Path | None:
    """IMAGE_ROOT 아래에 실제로 있는 이미지 파일만 (다른 컴퓨터에서 만든 경로·밖의 경로는 None)."""
    if not image_path:
        return None
    path = Path(image_path).resolve()
    return path if IMAGE_ROOT in path.parents and path.is_file() else None


def _analysis_view(conn: sqlite3.Connection, user_id: int, a: dict | None) -> dict | None:
    if a is None:
        return None
    fb = analysis.item_feedback(conn, user_id, a["id"])
    return {
        "id": a["id"], "created_at": a["created_at"], "included_notes": bool(a["included_notes"]),
        "model_id": a["model_id"],
        "notice": real_analysis.profile_notice(conn, user_id, a["talk_id"]),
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
                           "text": " · ".join(p["text"] for p in s["parts"] if p["tier"] != "T3"),
                           "image_url": f"/api/slides/{s['id']}/image" if _image_file(s.get("image_path")) else None})
    access = "ok" if mats else "no_material" if gate_reason == "no_material" else "denied"
    notes = personal.list_notes(conn, user_id, user_id, talk_id)
    prep = demo.prepared(conn, talk_id)
    # 미리 만든 자료 기반 요약 (실제 데모 발표만). AI 처리가 허용되고 열람할 수 있을 때만 보여 준다
    summary = prep.get("summary") if prep and gate_reason is None and access == "ok" else None
    return {
        "talk": {"id": t["id"], "title": t["title"], "demo_label": t.get("demo_label")},
        "access": access,
        "slides": slides,
        "notes": {str(n["page_no"]): n["body"] for n in notes if n["slide_id"] is not None},
        "memo": next((n["body"] for n in notes if n["slide_id"] is None), ""),
        "analysis": _analysis_view(conn, user_id, analysis.latest_analysis(conn, user_id, talk_id)),
        "summary": summary,
        "saved_items": [{"id": i["id"], "kind": i["kind"], "text": i["text"], "evidence_status": i["evidence_status"],
                         "pages": [e["page_no"] for e in i["evidence"]]}
                        for i in analysis.saved_items(conn, user_id, talk_id)],
    }


class NoteIn(BaseModel):
    slide_id: int | None = None
    body: str
    # 화면이 알고 있는 사용자. 다른 탭에서 계정이 바뀌었으면 그 계정으로 저장하지 않는다
    expect_user_id: int | None = None
    # 나중에 보내는 노트(로그인이 끊겨 브라우저에 보관했던 것)를 쓴 시각 (UTC ISO). 서버에 더 새 노트가 있으면 덮지 않는다
    written_at: str | None = None


@app.put("/api/talks/{talk_id}/notes")
def save_note(talk_id: int, body: NoteIn, user_id: int = Depends(current_user),
              conn: sqlite3.Connection = Depends(db)) -> dict:
    if body.expect_user_id is not None and body.expect_user_id != user_id:
        raise HTTPException(409, "다른 계정으로 로그인되어 있음: 이 노트를 저장하지 않음")
    _talk(conn, user_id, talk_id)
    if body.written_at:
        newer = personal.note_updated_at(conn, user_id, talk_id, body.slide_id)
        if newer is not None and newer > body.written_at[:19]:
            raise HTTPException(409, "서버에 더 새 노트가 있음: 보관했던 노트로 덮지 않음")
    with conn:
        personal.upsert_note(conn, user_id, talk_id, body.body, slide_id=body.slide_id)
    return {"ok": True}


# AI 게이트가 분석을 막은 이유별 안내 (material.ai_usable_slides의 reason)
GATE_MESSAGES = {
    "no_material": "근거 자료 없음: 이 발표에는 올라온 자료가 없음",
    "ai_not_allowed": "근거 자료 없음: 발표자가 이 자료의 AI 처리를 허용하지 않음",
    "not_ready": "근거 자료 없음: 자료 처리가 아직 끝나지 않음",
    "no_usable_slides": "근거 자료 없음: 텍스트를 추출한 슬라이드가 없음",
    None: "근거 자료 없음: 이 발표 자료는 분석에 쓸 수 없음",
}


class AnalysisIn(BaseModel):
    include_notes: bool = False


@app.post("/api/talks/{talk_id}/analysis")
def run_analysis(talk_id: int, body: AnalysisIn, user_id: int = Depends(current_user),
                 conn: sqlite3.Connection = Depends(db)) -> dict:
    t = _talk(conn, user_id, talk_id)
    with conn:
        # 실제 데모 발표는 오프라인 파이프라인 결과, 나머지(가상 발표)는 목업 예시
        analysis_id = real_analysis.run(conn, user_id, t, include_notes=body.include_notes)
        if analysis_id is NotImplemented:
            analysis_id = mock_analysis.run(conn, user_id, t, include_notes=body.include_notes)
        if analysis_id is None:
            reason = material.ai_usable_slides(conn, talk_id)["reason"]
            raise HTTPException(409, GATE_MESSAGES.get(reason, GATE_MESSAGES[None]))
        saved = analysis.get_analysis(conn, user_id, analysis_id)
        # 실제로 저장된 값을 남긴다 (미리 만든 결과는 노트를 쓰지 않아 요청과 다를 수 있다)
        log.log_event(conn, user_id, "analysis_run",
                      {"talk_id": talk_id, "analysis_id": analysis_id, "included_notes": bool(saved["included_notes"])})
    return _analysis_view(conn, user_id, analysis.get_analysis(conn, user_id, analysis_id))


@app.get("/api/slides/{slide_id}/image", include_in_schema=False)
def slide_image(slide_id: int, user_id: int = Depends(current_user), conn: sqlite3.Connection = Depends(db)) -> FileResponse:
    s = demo.slide_image(conn, slide_id)
    if not material.can_view_material(conn, user_id, s["material_id"]):
        raise PermissionDenied("you cannot view this material")
    path = _image_file(s["image_path"])
    if path is None:
        raise NotFound("image not available")
    return FileResponse(path, media_type="image/png")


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
