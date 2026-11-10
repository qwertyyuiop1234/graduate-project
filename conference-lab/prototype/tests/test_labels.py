from __future__ import annotations

from pathlib import Path

import pytest

from conflab.review import build_review
from conflab.sample import read_sample, sample_slides, stratum, write_sample
from conflab.stats import cohen_kappa, wilson
from conflab.textutil import clean_text, jaccard, tokens, word_recall


def fake_slides() -> list[dict]:
    slides = []
    for d in ("a", "b", "c"):
        for i in range(1, 31):
            flags = ["sparse_text"] if i % 5 == 0 else []
            slides.append({
                "slide_id": f"{d}/s{i:03d}", "deck_id": d, "index": i,
                "status": "low_text" if flags else "ok", "flags": flags,
                "near_dup_prev": 0.95 if i % 7 == 0 else None,
            })
    return slides


def test_sample_is_stratified_deterministic_and_skips_near_dups(tmp_path: Path):
    slides = fake_slides()
    a = sample_slides(slides, n=20)
    b = sample_slides(slides, n=20)
    assert [s["slide_id"] for s in a] == [s["slide_id"] for s in b]
    assert len(a) == 20 and len({s["slide_id"] for s in a}) == 20
    assert all(s["near_dup_prev"] is None for s in a)
    assert sum(stratum(s) == "hard" for s in a) == 8
    assert {s["deck_id"] for s in a} == {"a", "b", "c"}
    path = tmp_path / "sample.tsv"
    write_sample(path, a, seed=1)
    assert read_sample(path) == [s["slide_id"] for s in a]


def test_sample_fills_from_hard_when_normal_runs_out():
    slides = [s for s in fake_slides() if s["deck_id"] == "a"][:10]
    picked = sample_slides(slides, n=10)
    assert len(picked) == len([s for s in slides if s["near_dup_prev"] is None])


def test_wilson_matches_plan_example():
    lo, hi = wilson(90, 100)  # midterm-plan.md R4: 90% → [82.6%, 94.5%]
    assert round(lo, 3) == 0.826 and round(hi, 3) == 0.945
    assert wilson(0, 0) == (0.0, 1.0)


def test_cohen_kappa():
    a = ["ok"] * 8 + ["fail"] * 2
    assert cohen_kappa(a, a) == 1.0
    b = ["ok"] * 7 + ["fail"] * 3
    # po = 0.9, pe = 0.8*0.7 + 0.2*0.3 = 0.62 → κ = 0.28/0.38
    assert cohen_kappa(a, b) == pytest.approx(0.28 / 0.38)
    with pytest.raises(ValueError):
        cohen_kappa(a, b[:-1])


def test_text_helpers():
    assert tokens("ﬁle KV-cache 캐시 재사용_x") == ["file", "kv", "cache", "캐시", "재사용", "x"]
    assert word_recall("the cache the", "cache the") == pytest.approx(2 / 3)
    assert word_recall("", "x") is None
    assert jaccard("a b", "") is None and jaccard("a b", "b a") == 1.0
    assert clean_text("a  \r\n\n\n\nb\n") == "a\n\nb"


def test_review_html_escapes_and_links_images(tmp_path: Path):
    slide = {
        "slide_id": "deck/s001", "deck_id": "deck", "index": 1, "status": "ok", "flags": [],
        "title": {"text": "<b>Title</b>", "source": "text_layer"},
        "fields": {"text_layer": {"text": "</pre><script>alert(1)</script>", "words": 3, "tier": "T1"}},
        "image": "pages/s001.png",
    }
    extracted = tmp_path / "data" / "extracted"
    out = build_review([slide], extracted, tmp_path / "data" / "reports" / "r.html")
    page = out.read_text(encoding="utf-8")
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;" in page
    assert 'data-slide="deck/s001"' in page
    assert 'src="../extracted/deck/pages/s001.png"' in page
