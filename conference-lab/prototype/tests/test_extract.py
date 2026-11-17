from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pymupdf
import pytest
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches

from conflab import extract as extract_mod
from conflab.extract import extract_deck, extract_pdf, finalize, guess_title, load_slides
from conflab.ocr import OcrUnavailable, ocr_png, parse_tsv
from conflab.pptx_extract import extract_pptx
from conflab.textutil import clean_text, word_recall

from .conftest import BODY, IMAGE_TEXT, H, W, add_title_body_page


class FakeOcr:
    def __init__(self, text: str = ""):
        self.calls = 0
        self.text = text

    def __call__(self, png: Path, lang: str) -> dict:
        assert png.exists() and lang == "eng"
        self.calls += 1
        return {"text": self.text, "words": len(self.text.split()), "mean_conf": 90.0, "low_conf_words": 0}


def by_index(slides):
    return {s["index"]: s for s in slides}


def test_pdf_fields_status_and_flags(sample_pdf: Path, tmp_path: Path):
    ocr = FakeOcr("")
    out = tmp_path / "out" / "deck-a"
    slides = extract_pdf(sample_pdf, "deck-a", out, ocr_fn=ocr)
    finalize(slides)
    s = by_index(slides)
    assert [x["slide_id"] for x in slides][:2] == ["deck-a/s001", "deck-a/s002"]

    # s001: 텍스트 레이어 충분, OCR 안 함
    assert s[1]["status"] == "ok"
    assert s[1]["fields"]["text_layer"]["tier"] == "T1"
    assert s[1]["fields"]["text_layer"]["words"] >= 15
    assert "ocr" not in s[1]["fields"]
    assert s[1]["title"] == {"text": "KV Cache Reuse Overview", "source": "text_layer"}
    assert (out / s[1]["image"]).exists() and s[1]["image"] == "pages/s001.png"

    # s002: 두 단어 → OCR 시도, 여전히 적음
    assert s[2]["status"] == "low_text"
    assert s[2]["fields"]["ocr"]["tier"] == "T2" and s[2]["fields"]["ocr"]["dpi"] == 300
    assert {"sparse_text", "ocr_used"} <= set(s[2]["flags"])

    # s003: 빈 페이지 → 추출 실패 (근거로 쓰지 않음)
    assert s[3]["status"] == "extraction_failed" and s[3]["error"] == "no_text"
    assert "no_text_layer" in s[3]["flags"]

    # s005는 s004와 거의 같다 (애니메이션 단계)
    assert s[4]["near_dup_prev"] is None
    assert s[5]["near_dup_prev"] is not None and s[5]["near_dup_prev"] >= 0.9
    assert "near_dup_prev" in s[5]["flags"]

    # s006: 그림만 있는 페이지
    assert s[6]["fields"]["text_layer"]["words"] == 0
    assert s[6]["stats"]["image_count"] == 1 and s[6]["stats"]["image_area_ratio"] > 0.9
    assert "image_heavy" in s[6]["flags"]

    assert ocr.calls == 3  # s002, s003, s006


def test_ocr_modes(sample_pdf: Path, tmp_path: Path):
    none = FakeOcr()
    slides = extract_pdf(sample_pdf, "deck-a", tmp_path / "n", ocr_mode="none", ocr_fn=none)
    assert none.calls == 0 and all("ocr" not in x["fields"] for x in slides)
    every = FakeOcr("x")
    extract_pdf(sample_pdf, "deck-a", tmp_path / "a", ocr_mode="all", ocr_fn=every)
    assert every.calls == 6
    with pytest.raises(ValueError):
        extract_pdf(sample_pdf, "deck-a", tmp_path / "b", ocr_mode="sometimes", ocr_fn=every)


def test_ocr_failure_keeps_text_layer(sample_pdf: Path, tmp_path: Path):
    def broken(png, lang):
        raise RuntimeError("boom")

    slides = extract_pdf(sample_pdf, "deck-a", tmp_path / "o", ocr_fn=broken)
    finalize(slides)
    s = by_index(slides)
    assert s[2]["status"] == "low_text" and "ocr_error" in s[2]["flags"]
    assert s[1]["status"] == "ok"


def test_title_none_when_all_same_size(tmp_path: Path):
    doc = pymupdf.open()
    page = doc.new_page(width=W, height=H)
    page.insert_textbox(pymupdf.Rect(60, 60, W - 60, H - 60), BODY, fontsize=18)
    assert guess_title(page) is None


def test_title_skips_section_numbers_and_handles_cover_slides():
    doc = pymupdf.open()
    section = doc.new_page(width=W, height=H)
    section.insert_text((60, 70), "01", fontsize=60)  # 섹션 번호: 글자 없음
    section.insert_text((60, 150), "Background", fontsize=36)
    section.insert_textbox(pymupdf.Rect(60, 200, W - 60, H - 40), BODY, fontsize=16)
    assert guess_title(section)["text"] == "Background"
    cover = doc.new_page(width=W, height=H)  # 표지: 제목 두 줄 + 저자 한 줄 (제목 줄이 더 많음)
    cover.insert_text((60, 80), "CacheSlide: Unlocking Cross Position-Aware KV", fontsize=32)
    cover.insert_text((60, 125), "Cache Reuse for Accelerating LLM Serving", fontsize=32)
    cover.insert_text((60, 300), "Yang Liu, Yunfei Gu", fontsize=16)
    assert guess_title(cover)["text"] == "CacheSlide: Unlocking Cross Position-Aware KV Cache Reuse for Accelerating LLM Serving"


def test_clean_text_collapses_layout_spaces():
    assert clean_text("throughput  for agent   applications \n\n\n  x") == "throughput for agent applications\n\nx"


def test_short_identical_slides_are_not_near_dups():
    def slide(i, text):
        return {"slide_id": f"d/s{i:03d}", "deck_id": "d", "index": i, "title": None, "image": "p.png", "stats": {},
                "error": None, "fields": {"text_layer": {"text": text, "words": len(text.split()), "tier": "T1"}}}
    slides = [slide(1, "Fig 3 results"), slide(2, "Fig 3 results"), slide(3, BODY), slide(4, BODY)]
    finalize(slides)
    assert slides[1]["near_dup_prev"] is None  # 3단어끼리는 비교하지 않음
    assert slides[3]["near_dup_prev"] == 1.0


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract not installed")
def test_real_tesseract_reads_image_page(sample_pdf: Path, tmp_path: Path):
    slides = extract_pdf(sample_pdf, "deck-a", tmp_path / "t", ocr_fn=lambda png, lang: ocr_png(png, lang=lang))
    finalize(slides)
    img = by_index(slides)[6]
    assert img["fields"]["ocr"]["mean_conf"] > 60
    assert word_recall(IMAGE_TEXT, img["fields"]["ocr"]["text"]) == 1.0
    assert img["status"] == "low_text"  # 4단어 < 15


def test_parse_tsv_groups_lines_and_skips_non_words():
    tsv = "\t".join(["level", "page_num", "block_num", "par_num", "line_num", "word_num",
                     "left", "top", "width", "height", "conf", "text"]) + "\n"
    rows = [
        (1, 1, 0, 0, 0, 0, -1, ""),
        (5, 1, 1, 1, 1, 1, 95.0, "Prefix"),
        (5, 1, 1, 1, 1, 2, 40.0, "caching"),
        (5, 1, 1, 1, 2, 1, 88.0, "latency"),
        (5, 1, 1, 1, 2, 2, 80.0, " "),
    ]
    for lv, pg, b, p, ln, wn, conf, text in rows:
        tsv += "\t".join(map(str, [lv, pg, b, p, ln, wn, 0, 0, 0, 0, conf, text])) + "\n"
    r = parse_tsv(tsv)
    assert r["text"] == "Prefix caching\nlatency"
    assert r["words"] == 3 and r["low_conf_words"] == 1
    assert r["mean_conf"] == round((95 + 40 + 88) / 3, 1)


def test_extract_deck_writes_outputs_and_cleans_pages(sample_pdf: Path, tmp_path: Path):
    raw = sample_pdf.parent
    out_root = tmp_path / "extracted"
    stale = out_root / "deck-a" / "pages" / "s099.png"
    stale.parent.mkdir(parents=True)
    stale.write_bytes(b"old")
    meta = extract_deck("deck-a", raw, out_root, source_sha256="abc", ocr_fn=FakeOcr(""))
    assert not stale.exists()
    assert meta["slides"] == 6
    assert meta["sources"] == {"deck-a.pdf": hashlib.sha256(sample_pdf.read_bytes()).hexdigest()}
    assert "sha256 differs from manifest" in meta["warnings"][0]  # 매니페스트 해시 "abc"와 다름
    assert meta["status_counts"] == {"ok": 3, "low_text": 1, "extraction_failed": 2}
    assert [p.name for p in out_root.iterdir()] == ["deck-a"]  # 작업 폴더가 남지 않음
    lines = (out_root / "deck-a" / "slides.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 6 and json.loads(lines[0])["slide_id"] == "deck-a/s001"
    saved = json.loads((out_root / "deck-a" / "deck.json").read_text(encoding="utf-8"))
    assert saved["extractor"].startswith("extract-v") and saved["params"]["ocr_threshold"] == 15


def test_extract_deck_missing_file(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        extract_deck("nope", tmp_path, tmp_path / "x", ocr_mode="none")


def test_failed_rerun_keeps_previous_output(sample_pdf: Path, tmp_path: Path, monkeypatch):
    raw, out_root = sample_pdf.parent, tmp_path / "extracted"
    extract_deck("deck-a", raw, out_root, ocr_mode="none")
    before = (out_root / "deck-a" / "slides.jsonl").read_text(encoding="utf-8")

    def boom(*a, **k):
        raise RuntimeError("finalize crashed")

    monkeypatch.setattr(extract_mod, "finalize", boom)
    with pytest.raises(RuntimeError):
        extract_deck("deck-a", raw, out_root, ocr_mode="none")
    assert (out_root / "deck-a" / "slides.jsonl").read_text(encoding="utf-8") == before
    assert (out_root / "deck-a" / "pages" / "s001.png").exists()
    assert sorted(p.name for p in out_root.iterdir()) == ["deck-a"]
    assert len(load_slides(out_root)) == 6


def test_missing_ocr_language_fails_fast(sample_pdf: Path, tmp_path: Path, monkeypatch):
    monkeypatch.setattr(extract_mod, "tesseract_version", lambda: "tesseract 5")
    monkeypatch.setattr(extract_mod, "tesseract_langs", lambda: {"eng", "osd"})
    with pytest.raises(OcrUnavailable, match="kor"):
        extract_deck("deck-a", sample_pdf.parent, tmp_path / "x", ocr_lang="eng+kor")


# ------------------------------------------------------------------ PPTX

def make_pptx(path: Path, n_extra: int = 0) -> Path:
    prs = Presentation()
    s1 = prs.slides.add_slide(prs.slide_layouts[1])  # 제목 + 내용
    s1.shapes.title.text = "CacheSlide Results"
    s1.placeholders[1].text = "Latency drops on agent benchmarks"
    table = s1.shapes.add_table(2, 2, Inches(1), Inches(4), Inches(4), Inches(1)).table
    table.cell(0, 0).text, table.cell(0, 1).text = "Metric", "Speedup"
    table.cell(1, 0).text, table.cell(1, 1).text = "Latency", "3.11"
    s1.notes_slide.notes_text_frame.text = "Mention the vLLM baseline."

    s2 = prs.slides.add_slide(prs.slide_layouts[5])  # 제목만
    s2.shapes.title.text = "Throughput"
    data = CategoryChartData()
    data.categories = ["vLLM", "CacheSlide"]
    data.add_series("req/s", (1.0, 5.8))
    s2.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(2), Inches(6), Inches(4), data)
    for _ in range(n_extra):
        prs.slides.add_slide(prs.slide_layouts[6])
    prs.save(str(path))
    return path


def test_pptx_text_table_chart_notes(tmp_path: Path):
    slides = extract_pptx(make_pptx(tmp_path / "d.pptx"), "d")
    s1, s2 = slides
    assert s1["title"] == {"text": "CacheSlide Results", "source": "pptx"}
    text = s1["fields"]["pptx"]["text"]
    assert "Latency drops on agent benchmarks" in text and "Latency | 3.11" in text
    assert s1["fields"]["pptx"]["tables"] == [[["Metric", "Speedup"], ["Latency", "3.11"]]]
    assert s1["fields"]["notes"] == {"text": "Mention the vLLM baseline.", "words": 4, "tier": "T1"}
    chart = s2["fields"]["pptx"]["charts"][0]
    assert chart["categories"] == ["vLLM", "CacheSlide"]
    assert chart["series"] == [{"name": "req/s", "values": ["1", "5.8"]}]
    assert "req/s: vLLM=1, CacheSlide=5.8" in s2["fields"]["pptx"]["text"]
    assert "notes" not in s2["fields"]


def _two_page_pdf(path: Path) -> None:
    doc = pymupdf.open()
    add_title_body_page(doc, "CacheSlide Results", BODY)
    add_title_body_page(doc, "Throughput", BODY)
    doc.save(path)


def test_hidden_slide_and_chart_error(tmp_path: Path, monkeypatch):
    path = make_pptx(tmp_path / "d.pptx", n_extra=1)
    prs = Presentation(str(path))
    prs.slides[2]._element.set("show", "0")  # 셋째 슬라이드 숨김
    prs.save(str(path))
    import conflab.pptx_extract as px

    def bad_chart(shape):
        raise ValueError("unsupported plot type")

    monkeypatch.setattr(px, "_chart", bad_chart)
    slides = extract_pptx(path, "d")
    assert slides[2]["hidden"] and slides[2]["error"] == "hidden_slide"
    assert slides[1]["fields"]["pptx"]["charts"] == [{"error": "ValueError: unsupported plot type"}]
    assert slides[1]["error"] is None  # 차트 하나 때문에 슬라이드 전체가 실패하지 않음


def test_merge_ignores_hidden_slides_when_counting(tmp_path: Path):
    raw = tmp_path / "raw"
    raw.mkdir()
    _two_page_pdf(raw / "d.pdf")
    path = make_pptx(raw / "d.pptx", n_extra=1)
    prs = Presentation(str(path))
    prs.slides[2]._element.set("show", "0")
    prs.save(str(path))
    meta = extract_deck("d", raw, tmp_path / "x", ocr_mode="none")
    assert set(meta["sources"]) == {"d.pdf", "d.pptx"} and meta["warnings"] == []


def test_deck_merges_pptx_when_counts_match(tmp_path: Path):
    raw = tmp_path / "raw"
    raw.mkdir()
    _two_page_pdf(raw / "d.pdf")
    make_pptx(raw / "d.pptx")
    meta = extract_deck("d", raw, tmp_path / "x", ocr_mode="none")
    assert set(meta["sources"]) == {"d.pdf", "d.pptx"} and meta["warnings"] == []
    first = json.loads((tmp_path / "x" / "d" / "slides.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert {"text_layer", "pptx", "notes"} <= set(first["fields"])
    assert first["title"]["source"] == "pptx" and first["image"] == "pages/s001.png"


def test_deck_ignores_pptx_on_count_mismatch(tmp_path: Path):
    raw = tmp_path / "raw"
    raw.mkdir()
    _two_page_pdf(raw / "d.pdf")
    make_pptx(raw / "d.pptx", n_extra=1)
    meta = extract_deck("d", raw, tmp_path / "x", ocr_mode="none")
    assert set(meta["sources"]) == {"d.pdf"} and "pptx ignored" in meta["warnings"][0]


def test_pptx_only_deck_is_not_rendered(tmp_path: Path):
    raw = tmp_path / "raw"
    raw.mkdir()
    make_pptx(raw / "d.pptx", n_extra=1)
    extract_deck("d", raw, tmp_path / "x", ocr_mode="none")
    slides = [json.loads(x) for x in (tmp_path / "x" / "d" / "slides.jsonl").read_text(encoding="utf-8").splitlines()]
    assert all("not_rendered" in s["flags"] for s in slides)
    assert slides[2]["status"] == "extraction_failed"  # 빈 슬라이드


def test_corrupt_pptx_next_to_pdf_is_ignored_with_warning(tmp_path: Path):
    raw = tmp_path / "raw"
    raw.mkdir()
    _two_page_pdf(raw / "d.pdf")
    (raw / "d.pptx").write_bytes(b"not a zip")
    meta = extract_deck("d", raw, tmp_path / "x", ocr_mode="none")
    assert set(meta["sources"]) == {"d.pdf"} and "pptx ignored" in meta["warnings"][0]
    assert meta["slides"] == 2


def test_hidden_slide_show_false(tmp_path: Path):
    path = make_pptx(tmp_path / "d.pptx", n_extra=1)
    prs = Presentation(str(path))
    prs.slides[2]._element.set("show", "false")
    prs.save(str(path))
    assert extract_pptx(path, "d")[2]["hidden"]


def test_chart_error_is_flagged(tmp_path: Path, monkeypatch):
    import conflab.pptx_extract as px

    monkeypatch.setattr(px, "_chart", lambda shape: (_ for _ in ()).throw(ValueError("3-D")))
    slides = extract_pptx(make_pptx(tmp_path / "d.pptx"), "d")
    finalize(slides)
    assert "pptx_chart_error" in slides[1]["flags"]
