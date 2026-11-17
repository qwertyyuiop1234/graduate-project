from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest

W, H = 960, 540  # 16:9 슬라이드 (pt)

BODY = (
    "Position independent caching lets the server reuse the key value cache of a "
    "document chunk even when the chunk appears at a different offset in the prompt "
    "which reduces time to first token for agent workloads."
)
IMAGE_TEXT = "Prefix caching reduces latency"


def add_title_body_page(doc: pymupdf.Document, title: str, body: str) -> None:
    page = doc.new_page(width=W, height=H)
    page.insert_text((60, 80), title, fontsize=36)
    page.insert_textbox(pymupdf.Rect(60, 140, W - 60, H - 40), body, fontsize=18)


def add_image_only_page(doc: pymupdf.Document, text: str) -> None:
    """글자를 그림으로만 넣은 페이지 (텍스트 레이어 없음 → OCR 대상)."""
    src = pymupdf.open()
    p = src.new_page(width=W, height=H)
    p.insert_text((60, 270), text, fontsize=48)
    pix = p.get_pixmap(dpi=200)
    page = doc.new_page(width=W, height=H)
    page.insert_image(page.rect, pixmap=pix)


@pytest.fixture
def sample_pdf(tmp_path: Path) -> Path:
    doc = pymupdf.open()
    add_title_body_page(doc, "KV Cache Reuse Overview", BODY)  # s001 ok
    page = doc.new_page(width=W, height=H)  # s002 low_text
    page.insert_text((300, 270), "Thank you", fontsize=40)
    doc.new_page(width=W, height=H)  # s003 blank → extraction_failed
    add_title_body_page(doc, "KV Cache Reuse Overview", BODY)  # s004 앞 페이지가 비어 있어 near-dup 아님
    add_title_body_page(doc, "KV Cache Reuse Overview", BODY + " Questions")  # s005 near-dup of s004
    add_image_only_page(doc, IMAGE_TEXT)  # s006 image only
    path = tmp_path / "raw" / "deck-a.pdf"
    path.parent.mkdir(parents=True)
    doc.save(path)
    return path
