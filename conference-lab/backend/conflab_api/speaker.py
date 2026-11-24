"""Speaker API: my talks and PDF material upload (2026-11-19 사용자 결정: PDF만, 기본 참가자만 + AI 허용, 50MB).

Upload answers right away; slide splitting runs after the response (FastAPI background task):
each page becomes a PNG and its text layer (T1). A page with no text is marked extraction_failed
so it is never used as evidence (AGENTS.md §2). Materials are not deleted here: notes and evidence
on their slides cascade with them.
"""
import hashlib
import logging
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Literal

import pymupdf
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from conflab_db import _q, auth, conference, material, open_db
from conflab_db.errors import NotFound, PermissionDenied

MAX_BYTES = 50 * 1024 * 1024
CHUNK = 1024 * 1024
RENDER_DPI = 110  # 뷰어 그림 해상도 (실제 데모 덱 PNG와 비슷한 크기)

logger = logging.getLogger(__name__)


class PolicyIn(BaseModel):
    visibility: Literal["public", "attendees_only", "private"] | None = None
    ai_processing: Literal["allowed", "not_allowed"] | None = None


def extract_pdf(db_path: str, material_id: int) -> None:
    """Split the PDF into slides: one PNG and the text layer per page. Status: extracting → ready | failed."""
    conn = open_db(db_path, check_same_thread=False)
    try:
        m = material.get_material(conn, material_id)
        with conn:
            material.set_material_status(conn, material_id, "extracting")
        out = Path(m["file_path"]).parent / f"m{material_id}"
        out.mkdir(parents=True, exist_ok=True)
        try:
            with pymupdf.open(m["file_path"]) as doc, conn:
                for page_no, page in enumerate(doc, start=1):
                    png = out / f"{page_no:03d}.png"
                    page.get_pixmap(dpi=RENDER_DPI).save(png)
                    text = page.get_text().strip()
                    s = material.add_slide(conn, material_id, page_no, image_path=str(png), extraction_failed=not text)
                    if text:
                        material.add_slide_part(conn, s["id"], "text_layer", text)
                material.set_material_status(conn, material_id, "ready")
        except Exception:
            logger.exception("material %s: PDF extraction failed", material_id)
            with conn:
                material.set_material_status(conn, material_id, "failed")
    finally:
        conn.close()


def _material_view(conn: sqlite3.Connection, m: dict) -> dict:
    counts = _q.one(conn, "SELECT count(*) AS pages, coalesce(sum(extraction_failed), 0) AS failed FROM slide WHERE material_id = ?",
                    (m["id"],))
    return {"id": m["id"], "status": m["status"], "visibility": m["visibility"], "ai_processing": m["ai_processing"],
            "created_at": m["created_at"], "pages": counts["pages"], "failed_pages": counts["failed"]}


def build_router(db: Callable, current_user: Callable, db_path: Callable[[], str],
                 upload_root: Callable[[], Path]) -> APIRouter:
    router = APIRouter()

    def member_talk(conn: sqlite3.Connection, user_id: int, talk_id: int) -> dict:
        t = conference.get_talk(conn, talk_id)
        if not auth.roles_of(conn, user_id, t["conference_id"]):
            raise NotFound("talk")
        if not auth.can_edit_talk(conn, user_id, talk_id):
            raise PermissionDenied("이 발표의 발표자·세션 호스트·주최자만 자료를 올릴 수 있음")
        return t

    @router.get("/api/conferences/{slug}/my-talks")
    def my_talks(slug: str, user_id: int = Depends(current_user), conn: sqlite3.Connection = Depends(db)) -> list[dict]:
        """Talks this user presents in this conference, with their materials (newest last)."""
        conf = conference.get_conference_by_slug(conn, slug)
        if not auth.roles_of(conn, user_id, conf["id"]):
            raise NotFound("conference")
        talks = _q.many(
            conn,
            "SELECT t.id, t.title, t.starts_at, t.ends_at, r.code AS room, r.name AS room_name, s.name AS session"
            " FROM talk t JOIN talk_speaker ts ON ts.talk_id = t.id JOIN session s ON s.id = t.session_id"
            " JOIN room r ON r.id = s.room_id WHERE r.conference_id = ? AND ts.user_id = ? ORDER BY t.starts_at, r.code",
            (conf["id"], user_id))
        for t in talks:
            mats = _q.many(conn, "SELECT * FROM material WHERE talk_id = ? ORDER BY id", (t["id"],))
            t["materials"] = [_material_view(conn, m) for m in mats]
        return talks

    @router.post("/api/talks/{talk_id}/materials")
    async def upload(talk_id: int, background: BackgroundTasks, file: UploadFile = File(...),
                     visibility: Literal["public", "attendees_only", "private"] = Form("attendees_only"),
                     ai_processing: Literal["allowed", "not_allowed"] = Form("allowed"),
                     user_id: int = Depends(current_user), conn: sqlite3.Connection = Depends(db)) -> dict:
        member_talk(conn, user_id, talk_id)
        data = bytearray()
        while chunk := await file.read(CHUNK):
            data += chunk
            if len(data) > MAX_BYTES:
                raise HTTPException(413, "파일이 너무 큼 · 50MB까지")
        if not data.startswith(b"%PDF-"):
            raise HTTPException(422, "PDF 파일만 올릴 수 있음")
        try:
            with pymupdf.open(stream=bytes(data), filetype="pdf") as doc:
                if doc.page_count == 0:
                    raise HTTPException(422, "쪽이 없는 PDF")
        except (pymupdf.FileDataError, RuntimeError, ValueError):
            raise HTTPException(422, "열 수 없는 PDF · 파일을 확인해 주세요") from None
        sha = hashlib.sha256(data).hexdigest()
        path = upload_root() / f"talk-{talk_id}" / f"{sha[:16]}.pdf"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        with conn:
            m = material.add_material(conn, user_id, talk_id, file_path=str(path), sha256=sha, mime="application/pdf",
                                      visibility=visibility, ai_processing=ai_processing)
        background.add_task(extract_pdf, db_path(), m["id"])
        return _material_view(conn, m)

    @router.put("/api/materials/{material_id}")
    def set_policy(material_id: int, body: PolicyIn, user_id: int = Depends(current_user),
                   conn: sqlite3.Connection = Depends(db)) -> dict:
        m = material.get_material(conn, material_id)
        member_talk(conn, user_id, m["talk_id"])
        with conn:
            m = material.set_material_policy(conn, user_id, material_id, **body.model_dump())
        return _material_view(conn, m)

    return router
