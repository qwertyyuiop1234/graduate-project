"""FastAPI server for the DB-connected mockup (mockups/index-v3.html).

Run:  uv run uvicorn conflab_api.app:app --reload
DB:   CONFLAB_DB env var, default data.nosync/conflab.db (create it with python -m conflab_db.seed)

Login sessions live in memory, so restarting the server logs everyone out.
Every permission check happens here or in conflab_db, never only in the screen (AGENTS.md §3).
"""
import os
import secrets
import sqlite3
import unicodedata
from collections.abc import Iterator
from pathlib import Path

from fastapi import Cookie, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel

from conflab_db import analysis, auth, conference, demo, jobs, log, material, open_db, personal, stage3
from conflab_db.errors import AuthError, Conflict, NotFound, PermissionDenied, RateLimited, ValidationError

from . import admin, mock_analysis, real_analysis, speaker

DB_PATH = os.environ.get("CONFLAB_DB", "data.nosync/conflab.db")
PAGE = Path(__file__).resolve().parents[2] / "mockups" / "index-v3.html"
# 슬라이드 이미지는 이 폴더 아래 파일만 내보낸다 (실제 데모 덱의 PNG: prototype/data.nosync/extracted)
IMAGE_ROOT = Path(os.environ.get("CONFLAB_IMAGE_ROOT",
                                  Path(__file__).resolve().parents[2] / "prototype" / "data.nosync" / "extracted")).resolve()
COOKIE = "cl_session"


def upload_root() -> Path:
    """발표자가 올린 PDF와 쪽 그림 폴더. 기본은 DB 옆 uploads/ (data.nosync 아래라 git에 안 들어감)."""
    return Path(os.environ.get("CONFLAB_UPLOAD_ROOT") or Path(DB_PATH).resolve().parent / "uploads").resolve()

app = FastAPI(title="Conference Lab API (prototype)")
_sessions: dict[str, int] = {}  # token -> user id

_STATUS = {NotFound: 404, PermissionDenied: 403, Conflict: 409, ValidationError: 422, AuthError: 401, RateLimited: 429}
for _err, _code in _STATUS.items():
    app.add_exception_handler(
        _err, lambda _req, exc, code=_code: JSONResponse(
            {"detail": "없거나 접근할 수 없는 항목입니다." if code == 404 else str(exc)}, status_code=code))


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
        raise HTTPException(401, "로그인이 필요합니다. 다시 로그인해 주세요.")
    return user_id


def _member(conn: sqlite3.Connection, user_id: int, conference_id: int, what: str = "conference") -> None:
    """Non-members get the same 404 as a missing address: a guessed address or talk id reveals nothing."""
    if not auth.roles_of(conn, user_id, conference_id):
        raise NotFound(what)


def _talk(conn: sqlite3.Connection, user_id: int, talk_id: int) -> dict:
    t = conference.get_talk(conn, talk_id)
    _member(conn, user_id, t["conference_id"], "talk")
    return t


# 내 학회 목록·새 학회·참가 코드, 주최자 관리 API (admin.py)
app.include_router(admin.build_router(db, current_user))
# 발표자: 내 발표 · PDF 자료 올리기 (speaker.py)
app.include_router(speaker.build_router(db, current_user, lambda: DB_PATH, upload_root))


# ---------------------------------------------------------------- page

@app.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    # 실제 앱은 /app/ (React 빌드). 루트로 들어와도 앱으로 보낸다
    return RedirectResponse("/app/", status_code=307)


@app.get("/mockup", include_in_schema=False)
def page() -> FileResponse:
    # 예전 v3 목업 (참고용). no-store: the browser must not show an old cached page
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
        raise NotFound("conference")
    tt = conference.timetable(conn, conf["id"], conf["start_date"])
    for r in tt["rooms"]:
        for s in r["sessions"]:
            for t in s["talks"]:
                reason = material.ai_usable_material(conn, t["id"], viewer_id=user_id)["reason"]
                t["no_material"] = reason == "no_material"
                t["ai_allowed"] = reason != "ai_not_allowed"
                t["ai_reason"] = reason  # None이면 분석 가능. not_ready·no_usable_slides도 구분해 보여 준다
    return {"conference": conf, "roles": sorted(roles), "timetable": tt}


@app.get("/api/conferences/{slug}/mine")
def my_state(slug: str, user_id: int = Depends(current_user), conn: sqlite3.Connection = Depends(db)) -> dict:
    """Everything private to the user in this conference: profile, schedule, dismissed recommendations."""
    conf = conference.get_conference_by_slug(conn, slug)
    _member(conn, user_id, conf["id"])
    live = _expire_jobs(conn)
    profile = personal.get_profile(conn, user_id, user_id)
    dismissed = analysis.dismissed_talks(conn, user_id, conf["id"])
    return {
        "profile": profile,
        "schedule": [{"talk_id": s["talk_id"], "status": s["status"]}
                     for s in personal.my_schedule(conn, user_id, conf["id"])],
        "dismissed": dismissed,
        "recommendations": _recommendations_view(conn, user_id, conf["id"], profile, dismissed),
        "jobs": {"recommend": jobs.view(jobs.pending(conn, user_id, "recommend", conference_id=conf["id"]))},
        "live_ai": live,
    }


@app.get("/api/conferences/{slug}/research")
def my_research(slug: str, user_id: int = Depends(current_user), conn: sqlite3.Connection = Depends(db)) -> dict:
    """내 연구·내 일정 화면용, 이 사용자 것만 (읽기 전용): 저장한 분석 항목, 노트 개수, 발표마다 최근 분석 개수, 진행 중 분석.
    노트 본문·프로필은 주지 않는다. 다른 사람의 결과·노트는 user_id 조건으로 처음부터 빠진다 (AGENTS.md §4.3)."""
    conf = conference.get_conference_by_slug(conn, slug)
    _member(conn, user_id, conf["id"])
    out = {
        "saved_items": [{"id": i["id"], "talk_id": i["talk_id"], "kind": i["kind"], "text": i["text"],
                         "evidence_status": i["evidence_status"], "check_note": i.get("check_note"),
                         "pages": [e["page_no"] for e in i["evidence"]], "evidence": _evidence(i),
                         "analysis_id": i["analysis_id"],
                         "created_at": i["analysis_created_at"]}
                        for i in analysis.saved_items_in_conference(conn, user_id, conf["id"])],
        "notes": personal.note_counts(conn, user_id, user_id, conf["id"]),
        "analyses": [{"id": a["id"], "talk_id": a["talk_id"], "created_at": a["created_at"],
                      "source": real_analysis.source_of(a),
                      "facts": a["facts"], "verified": a["verified"], "insufficient": a["insufficient"],
                      "suggestions": a["suggestions"]}
                     for a in analysis.latest_counts_in_conference(conn, user_id, conf["id"])],
        "jobs": [jobs.view(j) for j in jobs.pending_talk_jobs(conn, user_id, "analysis", conf["id"])],
    }
    # 위 목록에 나온 발표의 공개 정보 (시간표는 첫날만 불러오므로 다른 날 발표의 제목도 보여 줄 수 있게)
    ids = {x["talk_id"] for key in ("saved_items", "notes", "analyses", "jobs") for x in out[key]}
    out["talks"] = {str(t["id"]): {"id": t["id"], "title": t["title"], "demo_label": t.get("demo_label"),
                                   "starts_at": t["starts_at"], "ends_at": t["ends_at"], "room": t["room_code"]}
                    for t in (conference.get_talk(conn, i) for i in sorted(ids))}
    return out


def _expire_jobs(conn: sqlite3.Connection) -> bool:
    """작업자가 없으면 기다리는 작업을 실패로 정리한다 (화면이 끝나지 않을 작업을 기다리지 않게). 작업자가 살아 있는지 돌려준다."""
    alive = jobs.worker_alive(conn)
    try:
        with conn:
            jobs.expire(conn, worker_alive=alive)
    except sqlite3.OperationalError:  # 다른 쓰기가 잠금을 오래 쥐고 있다: 정리는 다음 요청에서 (읽기는 막지 않는다)
        pass
    return alive


def _recommendations_view(conn: sqlite3.Connection, user_id: int, conference_id: int, profile: dict | None,
                          dismissed: list[int]) -> dict | None:
    """가장 최근 추천. '관심 없음'으로 뺀 발표는 보여 주지 않고, 추천 뒤 프로필이 바뀌었으면 stale."""
    run = stage3.latest_recommendations(conn, user_id, user_id, conference_id)
    if run is None:
        return None
    gone = set(dismissed)
    return {"id": run["id"], "created_at": run["created_at"], "model_id": run["model_id"],
            "stale": not personal.same_profile(profile, run["profile"]),
            "items": [{"talk_id": it["talk_id"], "rank": it["rank"], "reason": it["reason"],
                       "reason_source": it.get("reason_source", "ai"), "pages": it.get("pages", [])}
                      for it in run.get("items", []) if it["talk_id"] not in gone]}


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


class DismissIn(BaseModel):
    # 화면이 알고 있는 사용자. '관심 없음'은 되돌리기 시간이 지난 뒤 보내므로, 그 사이 계정이 바뀌었으면 기록하지 않는다
    expect_user_id: int | None = None


@app.post("/api/recommendations/{talk_id}/dismiss")
def dismiss(talk_id: int, body: DismissIn | None = None, user_id: int = Depends(current_user),
            conn: sqlite3.Connection = Depends(db)) -> dict:
    if body is not None and body.expect_user_id is not None and body.expect_user_id != user_id:
        raise HTTPException(409, "다른 계정으로 로그인되어 있음: 이 '관심 없음'을 기록하지 않음")
    _talk(conn, user_id, talk_id)
    with conn:
        analysis.add_feedback(conn, user_id, "irrelevant", recommended_talk_id=talk_id)
    return {"ok": True}


# ---------------------------------------------------------------- talk detail

def _nfc(p: Path) -> Path:
    return Path(unicodedata.normalize("NFC", str(p)))


def _image_file(image_path: str | None) -> Path | None:
    """IMAGE_ROOT 아래에 실제로 있는 이미지 파일만 (다른 컴퓨터에서 만든 경로·밖의 경로는 None).
    macOS는 한글 경로를 NFD로 돌려주기도 하므로(묶음의 image_path) 손으로 적은 CONFLAB_IMAGE_ROOT(NFC)와 정규화해 비교한다."""
    if not image_path:
        return None
    roots = (_nfc(IMAGE_ROOT), _nfc(upload_root()))  # 실제 데모 덱 그림 · 발표자가 올린 PDF의 쪽 그림
    path = Path(image_path).resolve()
    if any(r in _nfc(path).parents for r in roots) and path.is_file():
        return path
    return _rebased(image_path)


def _rebased(image_path: str) -> Path | None:
    """다른 컴퓨터에서 만든 DB의 절대경로(예: /Users/누군가/.../extracted/<덱>/s001.png)를 이 컴퓨터의 폴더로 옮겨 찾는다.
    경로에서 마지막 'extracted'·'uploads' 뒤 부분만 떼어 IMAGE_ROOT·upload_root() 아래에 붙인다. '..'은 받지 않는다."""
    parts = _nfc(Path(image_path)).parts
    for marker, root in (("extracted", IMAGE_ROOT), ("uploads", upload_root())):
        if marker not in parts:
            continue
        tail = parts[len(parts) - parts[::-1].index(marker):]
        if not tail or ".." in tail:
            continue
        cand = root.joinpath(*tail).resolve()
        if _nfc(root) in _nfc(cand).parents and cand.is_file():
            return cand
    return None


def _evidence(item: dict) -> list[dict]:
    """항목의 근거: 쪽 번호와 인용 원문. 화면이 사실 아래에 인용을 보여 주고 근거 슬라이드에서 그 구절을 강조한다 (D18·D22).
    'pages'(쪽 번호만)도 같이 보낸다 (예전 화면용)."""
    return [{"page_no": e["page_no"], "quote": e.get("quote") or None} for e in item["evidence"]]


def _analysis_view(conn: sqlite3.Connection, user_id: int, a: dict | None) -> dict | None:
    if a is None:
        return None
    fb = analysis.item_feedback(conn, user_id, a["id"])
    return {
        "id": a["id"], "created_at": a["created_at"], "included_notes": bool(a["included_notes"]),
        "model_id": a["model_id"],
        "source": real_analysis.source_of(a),
        "notice": real_analysis.result_notice(conn, user_id, a),
        "items": [{"id": i["id"], "kind": i["kind"], "text": i["text"], "evidence_status": i["evidence_status"],
                   "check_note": i.get("check_note"),
                   "pages": [e["page_no"] for e in i["evidence"]], "evidence": _evidence(i),
                   "saved": bool(i["saved_to_note"]),
                   "feedback": fb.get(i["id"])} for i in a["items"]],
    }


@app.get("/api/talks/{talk_id}")
def talk_detail(talk_id: int, user_id: int = Depends(current_user), conn: sqlite3.Connection = Depends(db)) -> dict:
    """Slides the user may view, the user's notes, latest analysis, and saved analysis items."""
    t = _talk(conn, user_id, talk_id)
    live = _expire_jobs(conn)
    gate_reason = material.ai_usable_slides(conn, talk_id)["reason"]
    mats = material.list_materials(conn, user_id, talk_id)
    shown = _shown_material(conn, user_id, talk_id)
    slides = []
    shown_ids: set[int] = set()
    if shown is not None:
        for s in material.list_slides(conn, user_id, shown["id"]):
            shown_ids.add(s["id"])
            slides.append({"id": s["id"], "page_no": s["page_no"], "failed": bool(s["extraction_failed"]),
                           "text": " · ".join(p["text"] for p in s["parts"] if p["tier"] != "T3"),
                           "image_url": f"/api/slides/{s['id']}/image" if _image_file(s.get("image_path")) else None})
    access = "ok" if mats else "no_material" if gate_reason == "no_material" else "denied"
    notes = personal.list_notes(conn, user_id, user_id, talk_id)
    # 자료 기반 요약: 지금 보여 주는 자료로 만든 것만 (AI 처리 허용·비공개 아님·같은 파일)
    summary = _summary_view(conn, user_id, talk_id) if access == "ok" else None
    return {
        "talk": {"id": t["id"], "title": t["title"], "demo_label": t.get("demo_label")},
        "access": access,
        "slides": slides,
        # 보여 주는 자료의 슬라이드 노트만 (다른 자료의 같은 쪽 번호 노트가 섞이지 않게)
        "notes": {str(n["page_no"]): n["body"] for n in notes if n["slide_id"] in shown_ids},
        "memo": next((n["body"] for n in notes if n["slide_id"] is None), ""),
        "analysis": _analysis_view(conn, user_id, analysis.latest_analysis(conn, user_id, talk_id)),
        "has_prepared_analysis": conn.execute("SELECT 1 FROM prepared_analysis WHERE talk_id = ?", (talk_id,)).fetchone() is not None,
        "summary": summary,
        "jobs": {k: jobs.view(jobs.pending(conn, user_id, k, talk_id=talk_id)) for k in ("analysis", "summary")},
        "live_ai": live,
        "saved_items": [{"id": i["id"], "kind": i["kind"], "text": i["text"], "evidence_status": i["evidence_status"],
                         "pages": [e["page_no"] for e in i["evidence"]], "evidence": _evidence(i)}
                        for i in analysis.saved_items(conn, user_id, talk_id)],
    }


def _shown_material(conn: sqlite3.Connection, user_id: int, talk_id: int) -> dict | None:
    """발표 화면이 보여 줄 자료: 이 사용자의 AI 작업이 쓰는 자료(볼 수 있고 AI 처리 허용), 없으면 볼 수 있는 최신 완료 자료.
    분석·요약의 근거 쪽 번호가 화면의 슬라이드와 같은 자료를 가리키게 한다."""
    usable = material.ai_usable_material(conn, talk_id, viewer_id=user_id)["material"]
    if usable is not None:
        return usable
    mats = material.list_materials(conn, user_id, talk_id)
    ready = [m for m in mats if m["status"] == "ready"]
    return ready[-1] if ready else mats[-1] if mats else None


def _summary_view(conn: sqlite3.Connection, user_id: int, talk_id: int) -> dict | None:
    """모두가 보는 요약은 비공개가 아닌 AI 허용 자료로만 만든다. 그 자료를 이 사용자가 지금 보고 있을 때만 보여 준다."""
    src = material.ai_usable_material(conn, talk_id, shared=True)
    shown = _shown_material(conn, user_id, talk_id)
    if src["reason"] is not None or shown is None or shown["id"] != src["material"]["id"]:
        return None
    stored = stage3.get_summary(conn, talk_id, src["material"])
    if stored is None and stage3.get_summary(conn, talk_id) is None:  # 한 번도 만들지 않았으면 미리 만든 요약 (데모)
        prep = demo.prepared(conn, talk_id)
        stored = prep.get("summary") if prep else None
    if stored is None:
        return None
    return {"note": stored.get("note", ""), "model_id": stored.get("model_id"), "created_at": stored.get("created_at"),
            "sentences": [{"text": x["text"], "evidence_status": x["evidence_status"], "pages": x.get("pages", [])}
                          for x in stored.get("sentences", [])]}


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


GATE_MESSAGES = material.GATE_MESSAGES  # AI 게이트가 막은 이유별 안내


class AnalysisIn(BaseModel):
    include_notes: bool = False
    # 화면이 누를 때 보여 준 방식. False = '실시간 분석 꺼짐 · 외부로 보내지 않음'을 보고 누름:
    # 그 사이 작업자가 켜졌어도 실시간 작업을 줄 세우지 않는다 (보낸다고 알리지 않은 것을 보내지 않게, AGENTS.md §11)
    live: bool | None = None


LIVE_OFF = "실시간 AI 작업자가 꺼져 있음: 운영자가 작업자(python -m conflab worker)를 켜야 함"
NO_PROFILE = "연구 프로필을 먼저 입력해 주세요 (상단 ‘연구 프로필’)"
NO_PREPARED_ANALYSIS = "미리 만든 분석 결과가 없습니다. 실시간 AI가 켜지면 분석할 수 있습니다."


def _ai_ready(conn: sqlite3.Connection, user_id: int, talk_id: int, *, shared: bool = False) -> None:
    """AI 작업 전 확인: 게이트(AI 처리 허용·처리 완료·쓸 수 있는 슬라이드) + 이 사용자가 볼 수 있는 자료인가.
    shared(요약처럼 모두가 보는 결과)면 비공개 자료는 쓰지 않는다. 작업자가 보내기 직전에 다시 확인한다."""
    reason = material.ai_usable_material(conn, talk_id, viewer_id=None if shared else user_id, shared=shared)["reason"]
    if reason == "not_viewable":
        raise PermissionDenied(GATE_MESSAGES["not_viewable"])
    if reason is not None:
        raise HTTPException(409, GATE_MESSAGES.get(reason, GATE_MESSAGES[None]))


@app.post("/api/talks/{talk_id}/analysis", status_code=200)
def run_analysis(talk_id: int, body: AnalysisIn, response: Response, user_id: int = Depends(current_user),
                 conn: sqlite3.Connection = Depends(db)) -> dict:
    """작업자가 켜져 있으면 실시간 분석 작업을 줄 세우고 {"job"}을 돌려준다 (202).
    꺼져 있거나 화면이 꺼짐 상태로 요청했으면(live=False) 미리 만든 결과(실제 데모 발표)나 목업 예시(가상 발표)를
    바로 저장해 돌려준다. 이때는 아무것도 외부로 보내지 않는다."""
    t = _talk(conn, user_id, talk_id)
    _ai_ready(conn, user_id, talk_id)
    if body.live is not False and jobs.worker_alive(conn):
        snap = personal.profile_snapshot(personal.get_profile(conn, user_id, user_id))
        if snap is None:
            raise HTTPException(422, NO_PROFILE)
        with conn:  # 요청한 때의 프로필로 분석한다 (기다리는 동안 프로필을 바꿔도)
            job = jobs.enqueue(conn, user_id, "analysis", talk_id=talk_id,
                               params={"include_notes": body.include_notes, "profile": snap})
            log.log_event(conn, user_id, "analysis_requested", {"talk_id": talk_id, "job_id": job["id"],
                                                                "include_notes": body.include_notes})
        response.status_code = 202
        return {"job": jobs.view(job)}
    with conn:
        # 실제 데모 발표는 오프라인 파이프라인 결과, 나머지(가상 발표)는 목업 예시
        analysis_id = real_analysis.run(conn, user_id, t, include_notes=body.include_notes)
        if analysis_id is NotImplemented:
            if t.get("demo_label"):
                raise HTTPException(503, NO_PREPARED_ANALYSIS)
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
        raise NotFound("slide")  # 볼 수 없는 슬라이드는 없는 슬라이드와 같게 (번호로 다른 학회 자료를 떠보지 못하게)
    path = _image_file(s["image_path"])
    if path is None:
        raise NotFound("슬라이드 이미지를 찾을 수 없습니다.")
    return FileResponse(path, media_type="image/png")


@app.post("/api/talks/{talk_id}/summary", status_code=200)
def request_summary(talk_id: int, response: Response, user_id: int = Depends(current_user),
                    conn: sqlite3.Connection = Depends(db)) -> dict:
    """요약이 이미 있으면 {"summary"}, 없으면 작업을 줄 세우고 {"job"} (202). 요약은 발표마다 하나다."""
    _talk(conn, user_id, talk_id)
    _ai_ready(conn, user_id, talk_id, shared=True)
    existing = _summary_view(conn, user_id, talk_id)
    if existing is not None:
        return {"summary": existing}
    if not jobs.worker_alive(conn):
        raise HTTPException(503, LIVE_OFF)
    with conn:
        job = jobs.enqueue(conn, user_id, "summary", talk_id=talk_id)
    response.status_code = 202
    return {"job": jobs.view(job)}


@app.post("/api/conferences/{slug}/recommendations", status_code=202)
def request_recommendations(slug: str, user_id: int = Depends(current_user),
                            conn: sqlite3.Connection = Depends(db)) -> dict:
    conf = conference.get_conference_by_slug(conn, slug)
    _member(conn, user_id, conf["id"])
    snap = personal.profile_snapshot(personal.get_profile(conn, user_id, user_id))
    if snap is None:
        raise HTTPException(422, NO_PROFILE)
    if not jobs.worker_alive(conn):
        raise HTTPException(503, LIVE_OFF)
    with conn:
        job = jobs.enqueue(conn, user_id, "recommend", conference_id=conf["id"], params={"profile": snap})
    return {"job": jobs.view(job)}


@app.get("/api/jobs/{job_id}")
def job_status(job_id: int, user_id: int = Depends(current_user), conn: sqlite3.Connection = Depends(db)) -> dict:
    """작업 상태. 끝났으면 결과도 함께 (분석 결과·요약·추천)."""
    _expire_jobs(conn)
    job = jobs.get_for(conn, user_id, job_id)
    out = {"job": jobs.view(job)}
    if job["status"] == "done":
        if job["kind"] == "analysis" and job["result_id"]:
            out["analysis"] = _analysis_view(conn, user_id, analysis.get_analysis(conn, user_id, job["result_id"]))
        elif job["kind"] == "summary":
            out["summary"] = _summary_view(conn, user_id, job["talk_id"])
        elif job["kind"] == "recommend":
            out["recommendations"] = _recommendations_view(
                conn, user_id, job["conference_id"], personal.get_profile(conn, user_id, user_id),
                analysis.dismissed_talks(conn, user_id, job["conference_id"]))
    return out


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
    return JSONResponse({"detail": "데이터를 처리하지 못했습니다. 잠시 뒤 다시 시도해 주세요."}, status_code=500)
