"""추출 비교 (prototype-spec §2 추출 비교: 텍스트 레이어만 / + OCR / (선택) Docling).

같은 PDF를 Docling(레이아웃 모델 + 표 구조 + OCR)으로 추출해 우리 추출(PyMuPDF 텍스트 레이어 + 글자 적은 슬라이드 OCR)과
슬라이드마다 비교한다. 사람 전사가 있으면 두 방식의 단어 재현율도 계산한다.

- 텍스트는 data.nosync/compare/<engine>/<deck>.jsonl (로컬), 집계만 eval/runs/extract_compare_<engine>.tsv (커밋).
  다시 돌리면 이번에 돌린 덱의 행만 바꾸고 다른 덱의 행은 남긴다.
- Docling은 선택 의존성 그룹 `compare` (`uv sync --group compare`).
"""

from __future__ import annotations

import csv
import json
import time
from pathlib import Path
from typing import Callable

from .corpus import slide_body
from .textutil import jaccard, word_count, word_recall

PageExtractor = Callable[[Path], dict[int, str]]


_CONVERTERS: dict[bool, object] = {}


def _converter(ocr: bool):
    """Docling 변환기는 모델을 읽어 들이느라 만들기 비싸다. 설정마다 하나만 만들어 덱 사이에 다시 쓴다."""
    if ocr not in _CONVERTERS:
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions
        from docling.document_converter import DocumentConverter, PdfFormatOption

        opts = PdfPipelineOptions()
        opts.do_ocr = ocr
        _CONVERTERS[ocr] = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)})
    return _CONVERTERS[ocr]


def docling_pages(pdf: Path, ocr: bool = True) -> dict[int, str]:
    """Docling 파이프라인으로 페이지 번호(1부터) → 텍스트. 표는 마크다운으로.
    ocr=True: 기본(레이아웃 + 표 구조 + 이미지 영역 OCR). 2026-11-10 M4에서 27장에 약 86분 걸렸다.
    ocr=False: 레이아웃·읽기 순서·표 구조만 (텍스트 레이어 기반) — 전체 덱 비교용."""
    doc = _converter(ocr).convert(str(pdf)).document
    pages: dict[int, list[str]] = {}
    for item, _level in doc.iterate_items():
        prov = getattr(item, "prov", None)
        if not prov:
            continue
        if "Picture" in type(item).__name__:  # 그림 자체는 텍스트가 아니다 (자리표시 문구가 섞이지 않게). 캡션은 별도 항목
            continue
        text = getattr(item, "text", None)
        if not text and "Table" in type(item).__name__ and hasattr(item, "export_to_markdown"):
            try:
                text = item.export_to_markdown(doc=doc)
            except TypeError:
                text = item.export_to_markdown()
        if text and text.strip():
            pages.setdefault(prov[0].page_no, []).append(text.strip())
    return {p: "\n".join(v) for p, v in pages.items()}


def compare_deck(deck_id: str, pdf: Path, slides: list[dict], extractor: PageExtractor) -> tuple[list[dict], float]:
    t0 = time.time()
    other = extractor(pdf)
    seconds = time.time() - t0
    rows = []
    for s in sorted(slides, key=lambda x: x["index"]):
        ours = slide_body(s)
        theirs = other.get(s["index"], "")
        rows.append({
            "slide_id": s["slide_id"], "status": s.get("status"), "flags": s.get("flags", []),
            "ours_words": word_count(ours), "other_words": word_count(theirs),
            "ours_in_other": word_recall(ours, theirs),  # 우리 단어 중 상대에도 있는 비율
            "other_in_ours": word_recall(theirs, ours),  # 상대 단어 중 우리에게도 있는 비율 (상대가 더 찾은 것 = 1 - 이것)
            "jaccard": jaccard(ours, theirs),
            "other_text": theirs,
        })
    return rows, seconds


def _mean(xs: list) -> float | None:
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def summarize_rows(deck_id: str, rows: list[dict], seconds: float) -> dict:
    hard = [r for r in rows if r["status"] != "ok" or {"sparse_text", "image_heavy", "ocr_used"} & set(r["flags"])]
    return {
        "deck_id": deck_id, "slides": len(rows), "seconds": round(seconds, 1),
        "ours_words": _mean([r["ours_words"] for r in rows]), "other_words": _mean([r["other_words"] for r in rows]),
        "ours_in_other": _mean([r["ours_in_other"] for r in rows]), "other_in_ours": _mean([r["other_in_ours"] for r in rows]),
        "jaccard": _mean([r["jaccard"] for r in rows]),
        "hard_slides": len(hard), "hard_other_in_ours": _mean([r["other_in_ours"] for r in hard]),
        "empty_ours": sum(1 for r in rows if r["ours_words"] == 0), "empty_other": sum(1 for r in rows if r["other_words"] == 0),
    }


SUMMARY_COLUMNS = ["deck_id", "slides", "seconds", "ours_words", "other_words", "ours_in_other", "other_in_ours", "jaccard",
                   "hard_slides", "hard_other_in_ours", "empty_ours", "empty_other"]


def read_summary(path: Path) -> list[dict]:
    """write_summary로 쓴 파일 → 덱별 행 (숫자는 float/int로)."""
    if not path.exists():
        return []
    lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln and not ln.startswith("#")]
    out = []
    for row in csv.DictReader(lines, delimiter="\t"):
        r: dict = {}
        for c in SUMMARY_COLUMNS:
            v = row.get(c, "")
            if c == "deck_id":
                r[c] = v
            elif v == "":
                r[c] = None
            else:
                r[c] = float(v) if "." in v else int(v)
        out.append(r)
    return out


def merge_summaries(old: list[dict], new: list[dict]) -> list[dict]:
    """이번에 돌린 덱만 바꾸고 나머지 덱의 지난 결과는 남긴다 (--deck로 일부만 돌려도 요약이 줄지 않게)."""
    by_deck = {s["deck_id"]: s for s in old}
    by_deck.update({s["deck_id"]: s for s in new})
    return [by_deck[d] for d in sorted(by_deck)]


def write_summary(path: Path, engine: str, summaries: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(f"# extraction comparison: ours (PyMuPDF text layer + OCR on low-text slides) vs {engine}. aggregates only.\n")
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(SUMMARY_COLUMNS)
        for s in summaries:
            w.writerow([("" if s[c] is None else (f"{s[c]:.4f}" if isinstance(s[c], float) else s[c])) for c in SUMMARY_COLUMNS])


def transcript_recall(transcripts: Path, engine_rows: dict[str, dict], slides_by_id: dict[str, dict]) -> dict:
    """사람 전사(JSONL: slide_id, text) 대비 단어 재현율: 우리 vs 비교 엔진."""
    ours, other = [], []
    for line in transcripts.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        t = json.loads(line)
        s = slides_by_id.get(t["slide_id"])
        r = engine_rows.get(t["slide_id"])
        if s is None or r is None:
            continue
        ours.append(word_recall(t["text"], slide_body(s)))
        other.append(word_recall(t["text"], r["other_text"]))
    return {"n": len(ours), "ours": _mean(ours), "other": _mean(other)}
