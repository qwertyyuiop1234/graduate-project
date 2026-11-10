"""PPTX → 슬라이드별 텍스트·표·차트 데이터·발표자 노트 (모두 근거 등급 T1).

슬라이드 이미지는 만들지 않는다 (LibreOffice 변환이 필요). 같은 덱의 PDF가 있으면
extract.py가 페이지 수가 같을 때 PDF 슬라이드에 이 필드들을 합친다.
"""

from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from .textutil import clean_text, word_count


def _ordered(shapes):
    return sorted(shapes, key=lambda s: ((s.top or 0), (s.left or 0)))


def _walk(shapes):
    for shape in _ordered(shapes):
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _walk(shape.shapes)
        else:
            yield shape


def _fmt_value(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _chart(shape) -> dict:
    chart = shape.chart
    title = None
    if chart.has_title and chart.chart_title.has_text_frame:
        title = chart.chart_title.text_frame.text.strip() or None
    out = {"title": title, "type": str(chart.chart_type), "categories": [], "series": []}
    for plot in chart.plots:
        cats = [str(c) for c in plot.categories]
        if cats and not out["categories"]:
            out["categories"] = cats
        for series in plot.series:
            out["series"].append({"name": series.name, "values": [_fmt_value(v) for v in series.values]})
    return out


def _chart_lines(chart: dict) -> list[str]:
    lines = [chart["title"]] if chart["title"] else []
    cats = chart["categories"]
    for s in chart["series"]:
        pairs = [f"{c}={v}" for c, v in zip(cats, s["values"])] if cats else s["values"]
        lines.append(f"{s['name']}: " + ", ".join(pairs))
    return lines


def _slide_fields(slide) -> tuple[dict, dict | None]:
    texts: list[str] = []
    tables: list[list[list[str]]] = []
    charts: list[dict] = []
    for shape in _walk(slide.shapes):
        if shape.has_text_frame and shape.text_frame.text.strip():
            texts.append(shape.text_frame.text)
        if getattr(shape, "has_table", False) and shape.has_table:
            rows = [[cell.text.strip() for cell in row.cells] for row in shape.table.rows]
            tables.append(rows)
            texts.extend(" | ".join(r) for r in rows)
        if getattr(shape, "has_chart", False) and shape.has_chart:
            try:
                c = _chart(shape)
            except Exception as e:  # python-pptx가 모르는 차트 종류(3-D 등)
                charts.append({"error": f"{type(e).__name__}: {e}"})
                continue
            charts.append(c)
            texts.extend(_chart_lines(c))
    text = clean_text("\n".join(texts))
    fields: dict = {"pptx": {"text": text, "words": word_count(text), "tier": "T1", "tables": tables, "charts": charts}}
    if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
        notes = clean_text(slide.notes_slide.notes_text_frame.text)
        if notes:
            fields["notes"] = {"text": notes, "words": word_count(notes), "tier": "T1"}
    title = None
    title_shape = slide.shapes.title
    if title_shape is not None and title_shape.has_text_frame and title_shape.text_frame.text.strip():
        title = {"text": " ".join(title_shape.text_frame.text.split()), "source": "pptx"}
    return fields, title


def extract_pptx(path: Path, deck_id: str) -> list[dict]:
    """슬라이드마다 한 항목. 숨긴 슬라이드(show="0")는 `hidden`으로 표시하고 근거로 쓰지 않는다
    (발표에서 보이지 않았고, PDF 내보내기에도 없다)."""
    prs = Presentation(str(path))
    slides: list[dict] = []
    for i, slide in enumerate(prs.slides, start=1):
        hidden = (slide._element.get("show") or "").lower() in ("0", "false")
        item = {
            "slide_id": f"{deck_id}/s{i:03d}",
            "deck_id": deck_id,
            "index": i,
            "title": None,
            "fields": {},
            "image": None,
            "stats": {},
            "error": "hidden_slide" if hidden else None,
            "hidden": hidden,
        }
        try:
            item["fields"], item["title"] = _slide_fields(slide)
        except Exception as e:  # 한 슬라이드 오류로 덱 전체를 멈추지 않는다
            item["error"] = f"{type(e).__name__}: {e}"
        slides.append(item)
    return slides
