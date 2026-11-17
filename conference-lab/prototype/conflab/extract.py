"""덱(PDF/PPTX) → 슬라이드 JSONL + 슬라이드 PNG (추출기 v0).

슬라이드 한 장 = 검색·인용 단위. 필드마다 출처와 근거 등급을 남긴다 (AGENTS.md §4.5):
  text_layer (T1, PDF 텍스트 레이어) / pptx (T1) / notes (T1, 발표자 노트) / ocr (T2)
VLM 그림 설명(T3)은 아직 만들지 않는다. LLM 키가 생긴 뒤 별도 필드 `vlm`으로 붙인다.

상태 (`status`):
  ok                 슬라이드 내용 텍스트가 임계값(기본 15단어) 이상
  low_text           텍스트는 있지만 OCR 뒤에도 임계값 미만 (제목·감사 슬라이드 등)
  extraction_failed  추출 오류, 또는 어떤 출처에서도 텍스트가 없음 → 근거로 쓰지 않는다
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import statistics
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import pymupdf

from . import EXTRACTOR_VERSION
from .ocr import OcrUnavailable, ocr_png, tesseract_langs, tesseract_version
from .textutil import clean_text, jaccard, tokens, word_count

OCR_MODES = ("none", "low_text", "all")
CONTENT_FIELDS = ("text_layer", "pptx", "ocr")  # 슬라이드 화면의 내용. notes는 화면 밖이라 상태 계산에서 뺀다.
STATUS_MIN_WORDS = 15  # ok / low_text 경계. --ocr-threshold와 따로 둬서 OCR 설정이 달라도 상태를 비교할 수 있게
NEAR_DUP = 0.9  # 애니메이션 단계별로 쪼개진 페이지 표시용
NEAR_DUP_MIN_WORDS = 5  # 이보다 짧은 페이지끼리는 near-dup으로 보지 않는다 (꼬리말만 같은 그림 슬라이드)
_LETTER = re.compile(r"[^\W\d_]")


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def guess_title(page: pymupdf.Page) -> dict | None:
    """페이지 위쪽 40% 안에서 글자가 가장 큰 줄(들)을 제목으로 본다. 크기 차이가 없으면 None."""
    lines: list[tuple[float, float, str]] = []
    for block in page.get_text("dict")["blocks"]:
        if block.get("type") != 0:
            continue
        for line in block["lines"]:
            spans = [s for s in line["spans"] if s["text"].strip()]
            if not spans:
                continue
            text = " ".join("".join(s["text"] for s in spans).split())
            lines.append((max(s["size"] for s in spans), line["bbox"][1], text))
    if not lines:
        return None
    limit = page.rect.y0 + page.rect.height * 0.4
    # 글자가 없는 줄(섹션 번호 "01", 쪽 번호)은 제목 후보에서 뺀다.
    top = [ln for ln in lines if ln[1] <= limit and _LETTER.search(ln[2])]
    if not top:
        return None
    biggest = max(size for size, _, _ in top)
    chosen = [ln for ln in top if ln[0] >= biggest * 0.95]
    others = [ln for ln in lines if ln not in chosen]
    if others:
        # 제목 줄이 나머지 글자보다 확실히 커야 한다 (표지처럼 제목 줄이 많아도 됨)
        if biggest < 1.15 * statistics.median(size for size, _, _ in others):
            return None
    elif len(chosen) > 2:
        return None  # 모든 줄이 같은 크기인 본문 페이지
    chosen.sort(key=lambda ln: ln[1])
    return {"text": " ".join(t for _, _, t in chosen)[:300], "source": "text_layer"}


def page_stats(page: pymupdf.Page) -> dict:
    area = page.rect.width * page.rect.height
    infos = page.get_image_info()
    covered = 0.0
    for info in infos:
        r = pymupdf.Rect(info["bbox"]) & page.rect
        if not r.is_empty:
            covered += r.width * r.height
    return {
        "image_count": len(infos),
        # 이미지 영역 합 / 페이지 넓이 (겹침은 빼지 않은 근사치, 1로 자름)
        "image_area_ratio": round(min(1.0, covered / area), 3) if area else 0.0,
        "drawing_count": len(page.get_drawings()),
    }


def _run_ocr(page: pymupdf.Page, dpi: int, lang: str, ocr_fn: Callable[[Path, str], dict]) -> dict:
    with tempfile.TemporaryDirectory() as td:
        png = Path(td) / "page.png"
        page.get_pixmap(dpi=dpi).save(png)
        result = ocr_fn(png, lang)
    result.update(tier="T2", dpi=dpi)
    return result


def extract_pdf(
    pdf: Path,
    deck_id: str,
    out_dir: Path,
    *,
    render_dpi: int = 110,
    ocr_mode: str = "low_text",
    ocr_threshold: int = 15,
    ocr_dpi: int = 300,
    ocr_lang: str = "eng",
    ocr_fn: Callable[[Path, str], dict] | None = None,
) -> list[dict]:
    if ocr_mode not in OCR_MODES:
        raise ValueError(f"ocr_mode must be one of {OCR_MODES}")
    ocr_fn = ocr_fn or (lambda png, lang: ocr_png(png, lang=lang))
    pages_dir = out_dir / "pages"
    pages_dir.mkdir(parents=True, exist_ok=True)
    slides: list[dict] = []
    with pymupdf.open(pdf) as doc:
        for i, page in enumerate(doc, start=1):
            slide = {
                "slide_id": f"{deck_id}/s{i:03d}",
                "deck_id": deck_id,
                "index": i,
                "title": None,
                "fields": {},
                "image": None,
                "stats": {},
                "error": None,
            }
            try:
                text = clean_text(page.get_text("text", sort=True))
                n = word_count(text)
                slide["fields"]["text_layer"] = {"text": text, "words": n, "tier": "T1"}
                slide["title"] = guess_title(page)
                slide["stats"] = page_stats(page)
                png = pages_dir / f"s{i:03d}.png"
                page.get_pixmap(dpi=render_dpi).save(png)
                slide["image"] = png.relative_to(out_dir).as_posix()
            except Exception as e:  # 한 페이지 오류로 덱 전체를 멈추지 않는다
                slide["error"] = f"{type(e).__name__}: {e}"
                slides.append(slide)
                continue
            if ocr_mode == "all" or (ocr_mode == "low_text" and n < ocr_threshold):
                try:
                    slide["fields"]["ocr"] = _run_ocr(page, ocr_dpi, ocr_lang, ocr_fn)
                except OcrUnavailable:
                    raise
                except Exception as e:  # OCR 실패는 텍스트 레이어를 무효로 만들지 않는다
                    slide["ocr_error"] = f"{type(e).__name__}: {e}"
            slides.append(slide)
    return slides


def merge_pptx(pdf_slides: list[dict], pptx_slides: list[dict]) -> None:
    """PDF 페이지 수와 PPTX의 보이는 슬라이드 수가 같을 때 PPTX 필드(pptx, notes)와 제목을 붙인다.
    숨긴 슬라이드는 PDF로 내보내지 않으므로 맞출 때 뺀다."""
    visible = [x for x in pptx_slides if not x.get("hidden")]
    if len(pdf_slides) != len(visible):
        raise ValueError(f"pptx visible slides {len(visible)} != pdf pages {len(pdf_slides)}")
    for p, x in zip(pdf_slides, visible):
        for name in ("pptx", "notes"):
            if name in x["fields"]:
                p["fields"][name] = x["fields"][name]
        if x["title"]:
            p["title"] = x["title"]
        if x.get("error"):
            p["pptx_error"] = x["error"]


def _content_text(slide: dict) -> str:
    return "\n".join(slide["fields"][f]["text"] for f in CONTENT_FIELDS if f in slide["fields"])


def finalize(slides: list[dict], ocr_threshold: int = 15) -> None:
    """flags, near_dup_prev, status를 채운다. `ocr_threshold`는 sparse_text 표시에만 쓴다."""
    prev_text: str | None = None
    for slide in slides:
        fields = slide["fields"]
        flags: list[str] = []
        primary = max((fields[f]["words"] for f in ("text_layer", "pptx") if f in fields), default=0)
        if "text_layer" in fields and fields["text_layer"]["words"] == 0:
            flags.append("no_text_layer")
        if primary < ocr_threshold:
            flags.append("sparse_text")
        if "ocr" in fields:
            flags.append("ocr_used")
        if slide.get("ocr_error"):
            flags.append("ocr_error")
        if slide["stats"].get("image_area_ratio", 0) >= 0.5:
            flags.append("image_heavy")
        if slide.get("hidden"):
            flags.append("hidden")
        if slide.get("pptx_error"):
            flags.append("pptx_error")
        if any("error" in c for c in fields.get("pptx", {}).get("charts", [])):
            flags.append("pptx_chart_error")  # 차트 데이터 일부를 못 읽음 (status가 ok여도 확인 필요)
        if slide["image"] is None and not slide["error"]:
            flags.append("not_rendered")
        text = _content_text(slide)
        sim = None
        if prev_text is not None and min(len(tokens(prev_text)), len(tokens(text))) >= NEAR_DUP_MIN_WORDS:
            sim = jaccard(prev_text, text)
        slide["near_dup_prev"] = round(sim, 3) if sim is not None and sim >= NEAR_DUP else None
        if slide["near_dup_prev"] is not None:
            flags.append("near_dup_prev")
        best = max((fields[f]["words"] for f in CONTENT_FIELDS if f in fields), default=0)
        if slide["error"]:
            slide["status"] = "extraction_failed"
        elif best == 0:
            slide["status"] = "extraction_failed"
            slide["error"] = "no_text"
        elif best < STATUS_MIN_WORDS:
            slide["status"] = "low_text"
        else:
            slide["status"] = "ok"
        slide["flags"] = flags
        prev_text = text


def _check_ocr(ocr_lang: str) -> str:
    version = tesseract_version()
    if version is None:
        raise OcrUnavailable("tesseract not found (brew install tesseract), or run with --ocr none")
    missing = [lang for lang in ocr_lang.split("+") if lang not in tesseract_langs()]
    if missing:
        raise OcrUnavailable(f"tesseract language data missing: {missing} (e.g. brew install tesseract-lang)")
    return version


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def extract_deck(
    deck_id: str,
    raw_dir: Path,
    out_root: Path,
    *,
    source_sha256: str | None = None,
    render_dpi: int = 110,
    ocr_mode: str = "low_text",
    ocr_threshold: int = 15,
    ocr_dpi: int = 300,
    ocr_lang: str = "eng",
    ocr_fn: Callable[[Path, str], dict] | None = None,
) -> dict:
    """덱 하나를 추출한다. 결과는 임시 폴더에 만든 뒤 바꿔 넣는다:
    중간에 실패하면 이전 결과(slides.jsonl, deck.json, pages/)가 그대로 남는다.
    `source_sha256`은 매니페스트의 해시. 실제 읽은 파일의 해시와 다르면 경고를 남긴다."""
    pdf = raw_dir / f"{deck_id}.pdf"
    pptx = raw_dir / f"{deck_id}.pptx"
    if not pdf.exists() and not pptx.exists():
        raise FileNotFoundError(f"no {deck_id}.pdf or {deck_id}.pptx in {raw_dir}")
    tesseract = _check_ocr(ocr_lang) if ocr_mode != "none" and ocr_fn is None else None

    out_root.mkdir(parents=True, exist_ok=True)
    out_dir = out_root / deck_id
    work = out_root / f".tmp-{deck_id}"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir()
    try:
        warnings: list[str] = []
        slides: list[dict] = []
        sources: dict[str, str] = {}
        if pdf.exists():
            sources[pdf.name] = _sha256(pdf)
            if source_sha256 and source_sha256 != sources[pdf.name]:
                warnings.append(f"{pdf.name}: sha256 differs from manifest (file replaced after collect?)")
            slides = extract_pdf(pdf, deck_id, work, render_dpi=render_dpi, ocr_mode=ocr_mode,
                                 ocr_threshold=ocr_threshold, ocr_dpi=ocr_dpi, ocr_lang=ocr_lang, ocr_fn=ocr_fn)
        if pptx.exists():
            from .pptx_extract import extract_pptx

            try:
                pptx_slides = extract_pptx(pptx, deck_id)
            except Exception as e:  # 깨진 PPTX: PDF가 있으면 PDF만으로 계속
                if not pdf.exists():
                    raise
                warnings.append(f"{pptx.name}: {type(e).__name__}: {e}; pptx ignored")
                pptx_slides = None
            pptx_sha = _sha256(pptx)
            if pptx_slides is None:
                pass
            elif not pdf.exists():
                slides = pptx_slides
                sources[pptx.name] = pptx_sha
            else:
                try:
                    merge_pptx(slides, pptx_slides)
                    sources[pptx.name] = pptx_sha
                except ValueError as e:
                    warnings.append(f"{pptx.name}: {e}; pptx ignored")
        finalize(slides, ocr_threshold)

        with open(work / "slides.jsonl", "w", encoding="utf-8") as f:
            for s in slides:
                f.write(json.dumps(s, ensure_ascii=False) + "\n")
        counts: dict[str, int] = {}
        for s in slides:
            counts[s["status"]] = counts.get(s["status"], 0) + 1
        meta = {
            "deck_id": deck_id,
            "sources": sources,  # 파일 이름 → 실제 읽은 파일의 sha256
            "slides": len(slides),
            "status_counts": counts,
            "ocr_slides": sum(1 for s in slides if "ocr" in s["fields"]),
            "near_dup_slides": sum(1 for s in slides if s["near_dup_prev"] is not None),
            "warnings": warnings,
            "extractor": EXTRACTOR_VERSION,
            "pymupdf": pymupdf.version[0],
            "tesseract": tesseract,
            "params": {"render_dpi": render_dpi, "ocr_mode": ocr_mode, "ocr_threshold": ocr_threshold,
                       "status_min_words": STATUS_MIN_WORDS, "ocr_dpi": ocr_dpi, "ocr_lang": ocr_lang},
            "created_at": _now(),
        }
        (work / "deck.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise
    old = out_root / f".old-{deck_id}"
    if old.exists():
        shutil.rmtree(old)
    if out_dir.exists():
        out_dir.rename(old)
    work.rename(out_dir)
    shutil.rmtree(old, ignore_errors=True)
    return meta


def load_slides(extracted_dir: Path, deck_ids: list[str] | None = None) -> list[dict]:
    out: list[dict] = []
    if deck_ids:
        dirs = [extracted_dir / d for d in deck_ids]
    else:  # .tmp-*/.old-* 작업 폴더는 건너뛴다
        dirs = sorted(p for p in extracted_dir.iterdir() if p.is_dir() and not p.name.startswith("."))
    for d in dirs:
        path = d / "slides.jsonl"
        if not path.exists():
            continue
        with open(path, encoding="utf-8") as f:
            out.extend(json.loads(line) for line in f if line.strip())
    return out
