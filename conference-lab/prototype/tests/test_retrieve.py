from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest

from conflab.corpus import abstract_units, group_near_dups, slide_units
from conflab.encoders import EmbeddingCache, aggregate_sparse, sparse_dot, text_key
from conflab.profiles import build_queries, can_commit, kw_has_hangul, load_profiles
from conflab.relevance import (build_relevance_html, evaluate, make_pool, mrr_at, ndcg_at, read_qrels, recall_at,
                               write_pool)
from conflab.retrieve import (RERANK_SYSTEM, SYSTEMS, LexicalIndex, build_index, rank, read_runs, rrf, search,
                              talk_ranking, write_runs)
from conflab.textutil import tokens


def slide(deck: str, i: int, text: str, status: str = "ok", near: float | None = None, ocr: str | None = None) -> dict:
    fields = {"text_layer": {"text": text, "words": len(text.split()), "tier": "T1"}}
    if ocr:
        fields["ocr"] = {"text": ocr, "words": len(ocr.split()), "tier": "T2"}
    return {"slide_id": f"{deck}/s{i:03d}", "deck_id": deck, "index": i, "status": status, "fields": fields,
            "near_dup_prev": near, "image": f"pages/s{i:03d}.png", "flags": []}


class FakeEncoder:
    """단어 해시로 만든 결정적 임베딩. 같은 단어가 많을수록 dense·sparse 점수가 높다."""

    model_id = "fake/encoder"
    revision = "r1"
    max_length = 64

    def __init__(self):
        self.calls = 0

    def encode(self, texts):
        self.calls += len(texts)
        dense, sparse = [], []
        for t in texts:
            v = np.zeros(32, dtype=np.float32)
            sp: dict[int, float] = {}
            for w in tokens(t):
                h = sum(map(ord, w))
                v[h % 32] += 1
                sp[h] = sp.get(h, 0.0) + 1.0
            n = np.linalg.norm(v)
            dense.append(v / n if n else v)
            sparse.append(sp)
        return np.stack(dense), sparse


# ---------- corpus ----------

def test_near_dup_runs_merge_and_keep_fullest_slide():
    slides = [
        slide("d", 1, "intro to kv cache"),
        slide("d", 2, "step one of the method", near=None),
        slide("d", 3, "step one of the method plus step two", near=0.92),
        slide("d", 4, "step one of the method plus step two", near=1.0),  # 같은 단어 수 → 뒤 페이지
        slide("d", 5, "", status="extraction_failed"),
        slide("d", 6, "results table", near=0.95),  # 앞 페이지가 실패라 합치지 않음
    ]
    groups = group_near_dups([s for s in slides if s["status"] != "extraction_failed"])
    assert [[s["index"] for s in g] for g in groups] == [[1], [2, 3, 4], [6]]
    units = slide_units(slides)
    assert [u.unit_id for u in units] == ["d/s001", "d/s004", "d/s006"]
    assert units[1].members == ("d/s002", "d/s003", "d/s004")


def test_slide_units_use_t1_t2_fields_and_optional_title():
    s = slide("d", 1, "layer text", ocr="ocr text")
    s["fields"]["vlm"] = {"text": "vlm caption", "tier": "T3"}
    (u,) = slide_units([s])
    assert "layer text" in u.text and "ocr text" in u.text and "vlm" not in u.text
    (t,) = slide_units([s], {"d": "Talk Title"}, context="title")
    assert t.text.startswith("Talk Title\n")
    with pytest.raises(ValueError):
        slide_units([s], context="bogus")


def test_abstract_units(tmp_path: Path):
    (tmp_path / "a.txt").write_text("abstract body", encoding="utf-8")
    (tmp_path / "b.txt").write_text("  ", encoding="utf-8")
    units = abstract_units(["a", "b", "c"], {"a": "Title A"}, tmp_path)
    assert [(u.unit_id, u.text) for u in units] == [("a/abstract", "Title A\nabstract body")]


# ---------- profiles ----------

def test_queries_from_profile(tmp_path: Path):
    p = {"profile_id": "p01", "topic": "kv cache reuse", "problem": "스킬 스키마 최적화", "keywords": ["kv cache", " llm "]}
    path = tmp_path / "p01.json"
    path.write_text(json.dumps(p, ensure_ascii=False), encoding="utf-8")
    (prof,) = load_profiles([path])
    q = build_queries(prof)
    assert q == {"kw": "kv cache, llm", "raw": "kv cache reuse\n스킬 스키마 최적화\nkv cache, llm"}
    prof["queries"] = {"llm": "Prompt schema design for KV cache reuse in agents", "kw": "skill schema"}
    q = build_queries(prof)
    assert list(q) == ["kw", "raw", "llm"] and q["kw"] == "skill schema"
    assert kw_has_hangul({"kw": "캐시"}) and not kw_has_hangul(q)


def test_profile_validation(tmp_path: Path):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"profile_id": "x y", "topic": "t", "problem": "p", "keywords": ["k"]}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_profiles([bad])
    a = tmp_path / "a.json"
    a.write_text(json.dumps({"profile_id": "p1", "topic": "t", "problem": "p", "keywords": ["k"]}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_profiles([a, a])
    nl = tmp_path / "nl.json"
    nl.write_text(json.dumps({"profile_id": "p00\n", "topic": "t", "problem": "p", "keywords": ["k"]}), encoding="utf-8")
    with pytest.raises(ValueError):  # 줄바꿈이 붙은 ID는 TSV·파일 이름을 깨뜨린다
        load_profiles([nl])
    for bad_field in ({"topic": 3}, {"queries": {"kw": 1}}, {"queries": {"other": "x"}}, {"keywords": []}):
        f = tmp_path / "f.json"
        f.write_text(json.dumps({"profile_id": "p2", "topic": "t", "problem": "p", "keywords": ["k"], **bad_field}), encoding="utf-8")
        with pytest.raises(ValueError):
            load_profiles([f])


def test_commit_consent_flag():
    assert can_commit({"consent": {"commit_labels": True}})
    assert not can_commit({}) and not can_commit({"consent": {"commit_labels": "yes"}})


def test_repo_test_profile_loads():
    from conflab import paths

    (p,) = load_profiles([paths.TEST_PROFILE])
    assert p["profile_id"] == "p00" and set(build_queries(p)) == {"kw", "raw"} and can_commit(p)


# ---------- encoders ----------

def test_aggregate_sparse_matches_flagembedding_rule():
    # 특수 토큰(0,2) 제외, 0 이하 제외, 같은 토큰은 최댓값
    out = aggregate_sparse([0, 5, 7, 5, 9, 2], [0.9, 0.2, 0.0, 0.4, -0.1, 0.8], unused={0, 2})
    assert out == {5: pytest.approx(0.4)}
    assert sparse_dot({1: 0.5, 2: 1.0}, {2: 0.25, 3: 9.0}) == pytest.approx(0.25)


def test_embedding_cache_reuses_and_invalidates(tmp_path: Path):
    enc = FakeEncoder()
    cache = EmbeddingCache(tmp_path, enc)
    d1, s1, new = cache.encode(["kv cache", "web cache", "kv cache"])
    assert new == 2 and enc.calls == 2 and d1.shape == (3, 32) and s1[0] == s1[2]
    enc2 = FakeEncoder()
    d2, _, new2 = EmbeddingCache(tmp_path, enc2).encode(["web cache", "kv cache"])
    assert new2 == 0 and enc2.calls == 0
    np.testing.assert_allclose(d2[1], d1[0])
    enc3 = FakeEncoder()
    enc3.revision = "r2"  # 모델 리비전이 바뀌면 캐시를 쓰지 않는다
    _, _, new3 = EmbeddingCache(tmp_path, enc3).encode(["kv cache"])
    assert new3 == 1
    assert text_key("a") != text_key("b")


# ---------- retrieval ----------

def test_rank_is_deterministic_and_drops_zero_lexical():
    assert rank(["b", "a", "c"], np.array([1.0, 1.0, 0.0]), depth=5, drop_nonpositive=True) == [("a", 1.0), ("b", 1.0)]


def test_rrf_scores():
    fused = rrf([[("a", 9), ("b", 8)], [("b", 1), ("c", 0)]], k=60)
    assert fused[0][0] == "b"
    assert dict(fused)["b"] == pytest.approx(1 / 62 + 1 / 61)
    assert dict(fused)["c"] == pytest.approx(1 / 62)


def test_bm25_stems_and_ignores_unknown_terms():
    idx = LexicalIndex(["Caching key value tensors", "Web page caches for browsers", "Gradient descent"])
    s = idx.scores("cache reuse")  # cache ~ caching ~ caches (어간), reuse는 말뭉치에 없음
    assert s[0] > 0 and s[1] > 0 and s[2] == 0
    assert not idx.scores("的").any() and not idx.scores("").any()


def _toy_index(tmp_path: Path):
    slides = [
        slide("kv", 1, "KV cache reuse across agent prompts with position independent caching"),
        slide("kv", 2, "Thank you"),
        slide("kv", 3, "Throughput results for prefix caching on GPUs"),
        slide("web", 1, "Browser web cache eviction for HTTP objects"),
        slide("web", 2, "CDN latency measurements"),
    ]
    units = slide_units(slides)
    enc = FakeEncoder()
    index, _ = build_index(units, EmbeddingCache(tmp_path / "c", enc))
    return index, enc, units


def test_search_runs_all_systems_and_rerank_reorders(tmp_path: Path):
    index, enc, _ = _toy_index(tmp_path)
    q = "kv cache reuse for agent prompts"
    (qd,), (qs,) = enc.encode([q])
    out = search(index, q, qd, qs, depth=10)
    assert set(out) == set(SYSTEMS) - {RERANK_SYSTEM}
    for system in ("bm25", "dense", "sparse", "rrf_all"):
        assert out[system][0][0] == "kv/s001", system
    # 리랭커: 텍스트 길이가 짧을수록 높은 점수를 주는 가짜 → 상위 3개 순서만 바뀌고, 뒤는 rrf_all 순서 그대로
    out2 = search(index, q, qd, qs, depth=10, reranker=lambda _q, ts: [-len(t) for t in ts], rerank_n=3)
    head = [u for u, _ in out2[RERANK_SYSTEM][:3]]
    assert head == sorted([u for u, _ in out["rrf_all"][:3]], key=lambda u: len(next(x.text for x in index.units if x.unit_id == u)))
    assert out2[RERANK_SYSTEM][3:] == out["rrf_all"][3:]
    assert len(out2[RERANK_SYSTEM]) == len(out["rrf_all"])
    # 출력 깊이를 줄여도 합치기는 전체 순위로 한다 (깊이 2의 rrf_all = 전체 rrf_all의 앞 2개)
    assert search(index, q, qd, qs, depth=2)["rrf_all"] == out["rrf_all"][:2]
    with pytest.raises(ValueError):
        search(index, q, qd, qs, depth=0)
    with pytest.raises(ValueError):
        build_index([], EmbeddingCache(tmp_path / "c2", enc))


def test_rrf_float_ties_break_by_id():
    # b는 1·2·8위, a는 8·1·2위 → 점수는 수학적으로 같지만 더하는 순서가 다르다. unit_id 순(a, b)이어야 한다.
    def run(at: dict[str, int]) -> list[tuple[str, float]]:
        slots = [f"f{i}" for i in range(1, 9)]
        for uid, r in at.items():
            slots[r - 1] = uid
        return [(u, 0.0) for u in slots]

    runs = [run({"b": 1, "a": 8}), run({"a": 1, "b": 2}), run({"a": 2, "b": 8})]
    fused = rrf(runs)
    scores = dict(fused)
    assert scores["a"] == pytest.approx(scores["b"])
    assert [u for u, _ in fused if u in ("a", "b")] == ["a", "b"]
    assert [u for u, _ in rrf(list(reversed(runs))) if u in ("a", "b")] == ["a", "b"]


def test_talk_ranking_fuses_slide_and_abstract_order():
    deck_of = {"a/s1": "a", "a/s2": "a", "b/s1": "b", "a/abstract": "a", "b/abstract": "b", "c/abstract": "c"}
    slide_run = [("b/s1", 3.0), ("a/s1", 2.0), ("a/s2", 1.0)]
    abstract_run = [("a/abstract", 1.0), ("b/abstract", 0.5), ("c/abstract", 0.1)]
    order = [d for d, _ in talk_ranking(slide_run, abstract_run, deck_of)]
    assert set(order[:2]) == {"a", "b"} and order[2] == "c"


def test_runs_roundtrip(tmp_path: Path):
    path = tmp_path / "runs.tsv"
    rows = [("slide", "bm25", "kw", "p00", [("x/s001", 2.5), ("y/s002", 1.0)]),
            ("talk", "bm25", "kw", "p00", [("x", 0.03)])]
    assert write_runs(path, rows) == 3
    runs = read_runs(path)
    assert runs[("slide", "bm25", "kw", "p00")] == [("x/s001", 2.5), ("y/s002", 1.0)]
    assert "text" not in path.read_text(encoding="utf-8").splitlines()[0]


# ---------- relevance ----------

def test_pool_unions_top_k_and_hides_order(tmp_path: Path):
    runs = {
        ("slide", "bm25", "kw", "p00"): [("a", 3), ("b", 2), ("c", 1)],
        ("slide", "dense", "raw", "p00"): [("c", 3), ("d", 2), ("e", 1)],
        ("abstract", "bm25", "kw", "p00"): [("z/abstract", 1)],
    }
    pool = make_pool(runs, depth=2, seed=1)
    assert sorted(pool["p00"]) == ["a", "b", "c", "d"]
    assert make_pool(runs, depth=2, seed=1) == pool  # 같은 시드 → 같은 순서
    out = tmp_path / "pool.tsv"
    write_pool(out, pool, 2, 1, {"p00": 2}, "abc123")
    lines = out.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("#") and "p00=2" in lines[0] and lines[1] == "# runs sha256: abc123"
    assert lines[2] == "profile_id\tunit_id" and len(lines) == 7


def test_metrics_hand_computed():
    grades = {"a": 3, "b": 0, "c": 2, "d": 1}
    ranked = ["b", "a", "x", "c"]
    dcg = 3 / math.log2(3) + 2 / math.log2(5)
    idcg = 3 / math.log2(2) + 2 / math.log2(3) + 1 / math.log2(4)
    assert ndcg_at(ranked, grades, 10) == pytest.approx(dcg / idcg)
    assert recall_at(ranked, grades, 2) == pytest.approx(0.5)  # 관련(≥2) = a, c
    assert mrr_at(ranked, grades, 10) == pytest.approx(0.5)
    assert ndcg_at(ranked, {"a": 0}, 10) is None and recall_at(ranked, {"a": 1}, 10) is None
    assert mrr_at(["z"], {"a": 3}, 10) == 0.0


def test_qrels_average_two_judges_and_evaluate(tmp_path: Path):
    f1, f2 = tmp_path / "r1.csv", tmp_path / "r2.csv"
    f1.write_text("profile_id,unit_id,grade,annotator,labeled_at\np00,a,3,kim,\np00,b,0,kim,\n", encoding="utf-8")
    f2.write_text("profile_id,unit_id,grade,annotator,labeled_at\np00,a,2,lee,\np00,b,1,lee,\n", encoding="utf-8")
    qrels, by_judge = read_qrels([f1, f2])
    assert qrels["p00"] == {"a": 2.5, "b": 0.5} and by_judge[("p00", "a")] == {"kim": 3, "lee": 2}
    runs = {("slide", "bm25", "kw", "p00"): [("a", 1.0), ("b", 0.5)], ("slide", "dense", "kw", "p00"): [("b", 1.0), ("a", 0.5)],
            ("slide", "dense", "kw", "p99"): [("a", 1.0)]}
    rows = {r["system"]: r for r in evaluate(runs, qrels)}
    assert rows["bm25"]["ndcg@10"] == pytest.approx(1.0) and rows["bm25"]["n_ndcg@10"] == 1
    assert rows["dense"]["mrr@10"] == pytest.approx(0.5)
    bad = tmp_path / "bad.csv"
    bad.write_text("profile_id,unit_id,grade,annotator\np00,a,5,kim\n", encoding="utf-8")
    with pytest.raises(ValueError):
        read_qrels([bad])


def test_qrels_reject_unnamed_and_conflicting_judges_and_accept_bom(tmp_path: Path):
    head = "profile_id,unit_id,grade,annotator,labeled_at\n"
    anon = tmp_path / "anon.csv"
    anon.write_text(head + "p00,a,3,anon,\n", encoding="utf-8")
    with pytest.raises(ValueError):
        read_qrels([anon])
    f1, f2 = tmp_path / "k1.csv", tmp_path / "k2.csv"
    f1.write_text(head + "p00,a,3,kim,\n", encoding="utf-8")
    f2.write_text(head + "p00,a,1,kim,\n", encoding="utf-8")
    with pytest.raises(ValueError):  # 같은 판정자가 같은 슬라이드에 다른 등급
        read_qrels([f1, f2])
    bom = tmp_path / "bom.csv"
    bom.write_text("\ufeff" + head + "p00,a,2,kim,\n", encoding="utf-8")
    assert read_qrels([bom])[0] == {"p00": {"a": 2.0}}


def test_weighted_kappa():
    from conflab.stats import weighted_kappa

    assert weighted_kappa([0, 1, 2, 3], [0, 1, 2, 3], [0, 1, 2, 3]) == pytest.approx(1.0)
    near = weighted_kappa([0, 1, 2, 3, 3], [0, 1, 3, 3, 2], [0, 1, 2, 3])
    far = weighted_kappa([0, 1, 2, 3, 3], [3, 1, 0, 0, 0], [0, 1, 2, 3])
    assert 0 < near < 1 and far < near  # 한 칸 차이는 덜 깎인다
    assert weighted_kappa([], [], [0, 1]) is None


def test_relevance_html_is_blind_and_escaped(tmp_path: Path):
    s = slide("d", 1, "<script>alert(1)</script> kv cache")
    profile = {"profile_id": "p00", "topic": "kv <b>cache</b>", "problem": "문제", "keywords": ["kv"]}
    out = build_relevance_html(profile, ["d/s001"], {"d/s001": s}, {"d/s001": ["d/s001"]}, {"d": "Talk"},
                               {"d/s001": "<script>alert(1)</script> kv cache"}, tmp_path / "ex", tmp_path / "r" / "rel.html")
    doc = out.read_text(encoding="utf-8")
    assert "<script>alert(1)" not in doc and "&lt;script&gt;" in doc and "kv &lt;b&gt;cache" in doc
    assert "bm25" not in doc and "dense" not in doc  # 시스템 이름이 드러나지 않음
    assert 'data-profile="p00"' in doc and doc.count('class="card"') == 1


def test_vlm_text_is_added_only_when_asked(tmp_path: Path):
    from conflab.corpus import load_vlm

    (tmp_path / "d").mkdir()
    (tmp_path / "d" / "vlm.jsonl").write_text(
        '{"slide_id": "d/s001", "text": "Bar chart: TTFT 120 ms vs 380 ms"}\n{"slide_id": "d/s002", "text": "No figure."}\n',
        encoding="utf-8")
    vlm = load_vlm(tmp_path, ["d", "missing"])
    assert vlm == {"d/s001": "Bar chart: TTFT 120 ms vs 380 ms"}
    s = [slide("d", 1, "results"), slide("d", 2, "thanks")]
    plain = slide_units(s)
    withv = slide_units(s, vlm=vlm)
    assert "[figure]" not in plain[0].text and withv[0].text.endswith("[figure] Bar chart: TTFT 120 ms vs 380 ms")
    assert withv[1].text == plain[1].text


def test_extract_compare_with_fake_engine(tmp_path: Path):
    from conflab.compare_extract import compare_deck, summarize_rows, transcript_recall, write_summary

    s = [slide("d", 1, "kv cache reuse across agents"), slide("d", 2, "results table", ocr="chart 40 percent")]
    s[1]["flags"] = ["sparse_text", "ocr_used"]
    fake = lambda pdf: {1: "kv cache reuse across agents", 2: "results table chart 40 percent extra words"}
    rows, secs = compare_deck("d", tmp_path / "x.pdf", s, fake)
    assert rows[0]["ours_in_other"] == 1.0 and rows[1]["other_in_ours"] < 1.0 and rows[1]["other_words"] == 7
    sm = summarize_rows("d", rows, secs)
    assert sm["slides"] == 2 and sm["hard_slides"] == 1 and sm["empty_other"] == 0
    out = tmp_path / "c.tsv"
    write_summary(out, "fake", [sm])
    assert out.read_text(encoding="utf-8").splitlines()[1].startswith("deck_id\tslides")
    tr = tmp_path / "t.jsonl"
    tr.write_text('{"slide_id": "d/s002", "text": "results table chart 40 percent extra"}\n', encoding="utf-8")
    rec = transcript_recall(tr, {r["slide_id"]: r for r in rows}, {x["slide_id"]: x for x in s})
    assert rec["n"] == 1 and rec["other"] == 1.0 and rec["ours"] < 1.0
