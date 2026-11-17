"""검색 CLI(search·pool·retrieval-eval)와 BgeM3.encode를 모델 없이 시험한다."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from conflab.__main__ import main
from conflab.retrieve import read_runs, write_runs

DECKS_HEAD = "deck_id\tvenue\tyear\trole\tprior_stars\tfetch\tlicense_status\ttitle\tslides_url\tabstract_url\n"


def _slide(deck: str, i: int, text: str) -> dict:
    return {"slide_id": f"{deck}/s{i:03d}", "deck_id": deck, "index": i, "status": "ok",
            "fields": {"text_layer": {"text": text, "words": len(text.split()), "tier": "T1"}},
            "near_dup_prev": None, "image": f"pages/s{i:03d}.png", "flags": [], "title": {"text": text.split()[0]}}


@pytest.fixture
def world(tmp_path: Path) -> dict:
    decks = tmp_path / "decks.tsv"
    decks.write_text(DECKS_HEAD
                     + "kv\tX\t2026\tcandidate\t3\tauto\tnone\tKV Talk\thttps://example.org/kv.pdf\thttps://example.org/kv\n"
                     + "web\tX\t2026\ttrap\t0\tauto\tnone\tWeb Talk\thttps://example.org/web.pdf\thttps://example.org/web\n",
                     encoding="utf-8")
    ex = tmp_path / "extracted"
    for deck, texts in {"kv": ["kv cache reuse", "prefix caching results"], "web": ["browser cache", "cdn latency"]}.items():
        (ex / deck).mkdir(parents=True)
        with open(ex / deck / "slides.jsonl", "w", encoding="utf-8") as f:
            for i, t in enumerate(texts, start=1):
                f.write(json.dumps(_slide(deck, i, t)) + "\n")
    profiles = []
    for pid, consent in (("p00", True), ("p01", False)):
        p = tmp_path / f"{pid}.json"
        p.write_text(json.dumps({"profile_id": pid, "topic": "kv cache", "problem": "reuse", "keywords": ["kv cache"],
                                 "consent": {"commit_labels": consent}}), encoding="utf-8")
        profiles.append(p)
    committed, local = tmp_path / "runs.tsv", tmp_path / "local" / "runs.local.tsv"
    write_runs(committed, [("slide", "bm25", "kw", "p00", [("kv/s001", 2.0), ("web/s001", 1.0)]),
                           ("slide", "dense", "kw", "p00", [("kv/s002", 0.9), ("kv/s001", 0.8)])])
    write_runs(local, [("slide", "bm25", "kw", "p01", [("web/s002", 1.0)])])
    return {"tmp": tmp_path, "decks": decks, "ex": ex, "profiles": profiles, "committed": committed, "local": local}


def _pool_args(w: dict, **over) -> list[str]:
    t = w["tmp"]
    args = {"--runs": [str(w["committed"]), str(w["local"])], "--profiles": [str(p) for p in w["profiles"]],
            "--decks": [str(w["decks"])], "--extracted": [str(w["ex"])], "--out": [str(t / "pool.tsv")],
            "--local-out": [str(t / "local" / "pool.local.tsv")], "--html-dir": [str(t / "reports")]}
    args.update(over)
    return ["pool"] + [x for k, v in args.items() for x in [k, *v]]


def test_pool_splits_committed_and_local_by_consent(world):
    assert main(_pool_args(world)) == 0
    t = world["tmp"]
    committed = (t / "pool.tsv").read_text(encoding="utf-8")
    local = (t / "local" / "pool.local.tsv").read_text(encoding="utf-8")
    assert "p00\t" in committed and "p01" not in committed.split("\n", 2)[2]  # 동의 없는 p01은 커밋 파일에 없음
    assert "p01\tweb/s002" in local and "p00\t" not in local
    assert sorted(l.split("\t")[1] for l in committed.splitlines()[3:]) == ["kv/s001", "kv/s002", "web/s001"]
    assert (t / "reports" / "relevance_p00.html").exists() and (t / "reports" / "relevance_p01.html").exists()


def test_pool_validates_before_writing(world):
    write_runs(world["committed"], [("slide", "bm25", "kw", "p00", [("gone/s009", 1.0)])])
    assert main(_pool_args(world)) == 2
    assert not (world["tmp"] / "pool.tsv").exists()


def test_subset_runs_require_explicit_outputs(world):
    assert main(["pool", "--profiles", str(world["profiles"][0])]) == 2
    assert main(["search", "--profiles", str(world["profiles"][0])]) == 2


def test_search_stops_before_loading_models_when_corpus_is_empty(world, tmp_path: Path):
    empty = tmp_path / "empty"
    empty.mkdir()
    rc = main(["search", "--profiles", str(world["profiles"][0]), "--out", str(tmp_path / "o.tsv"),
               "--local-out", str(tmp_path / "l.tsv"), "--decks", str(world["decks"]), "--extracted", str(empty)])
    assert rc == 2 and not (tmp_path / "o.tsv").exists()


def test_read_runs_merges_files_and_rejects_duplicates(world):
    runs = read_runs(world["committed"], world["local"], world["tmp"] / "missing.tsv")
    assert {k[3] for k in runs} == {"p00", "p01"}
    with pytest.raises(ValueError):
        read_runs(world["committed"], world["committed"])


def test_retrieval_eval_end_to_end(world, capsys):
    labels = world["tmp"] / "relevance_p00_kim.csv"
    labels.write_text("profile_id,unit_id,grade,annotator,labeled_at\np00,kv/s001,3,kim,\np00,kv/s002,2,kim,\np00,web/s001,0,kim,\n",
                      encoding="utf-8")
    out = world["tmp"] / "metrics.tsv"
    assert main(["retrieval-eval", str(labels), "--runs", str(world["committed"]), str(world["local"]), "--out", str(out)]) == 0
    rows = {l.split("\t")[0]: l.split("\t") for l in out.read_text(encoding="utf-8").splitlines()[1:]}
    assert set(rows) == {"bm25", "dense"}
    # dense: kv/s002(2), kv/s001(3) → recall@10 = 1, MRR = 1
    header = out.read_text(encoding="utf-8").splitlines()[0].split("\t")
    dense = dict(zip(header, rows["dense"]))
    assert float(dense["recall@10"]) == 1.0 and float(dense["mrr@10"]) == 1.0 and dense["n_ndcg@10"] == "1"


def test_show_prints_titles_without_writing(world, capsys):
    before = sorted(p.name for p in world["tmp"].rglob("*"))
    rc = main(["show", "--profile", "p00", "--qtype", "kw", "--runs", str(world["committed"]), str(world["local"]),
               "--decks", str(world["decks"]), "--extracted", str(world["ex"]), "--top", "1"])
    out = capsys.readouterr().out
    assert rc == 0 and "[bm25]" in out and "kv/s001" in out and "kv" in out and "web/s001" not in out  # top 1만
    assert sorted(p.name for p in world["tmp"].rglob("*")) == before
    write_runs(world["committed"], [("talk", "bm25", "kw", "p00", [("web", 0.03), ("kv", 0.02)])])
    assert main(["show", "--kind", "talk", "--runs", str(world["committed"]), "--decks", str(world["decks"]),
                 "--extracted", str(world["ex"])]) == 0
    assert "Web Talk  ← 함정" in capsys.readouterr().out
    assert main(["show", "--profile", "nobody", "--runs", str(world["committed"])]) == 2


def test_bgem3_encode_uses_cls_and_attention_mask():
    import torch

    from conflab.encoders import BgeM3

    enc = object.__new__(BgeM3)  # 모델을 받지 않고 encode만 시험
    enc.torch, enc.device, enc.max_length, enc.batch_size, enc.unused = torch, "cpu", 8, 8, {0, 2}

    class Batch(dict):
        def to(self, _device):
            return self

    class Tok:
        def __call__(self, batch, **kw):
            # 오른쪽 패딩. 패딩 id 9는 일부러 unused에 넣지 않았다 → attention mask로 걸러야 한다
            return Batch(input_ids=torch.tensor([[0, 5, 6, 2, 9], [0, 7, 2, 9, 9]]),
                         attention_mask=torch.tensor([[1, 1, 1, 1, 0], [1, 1, 1, 0, 0]]))

    class Model:
        def __call__(self, input_ids, attention_mask):
            hidden = torch.stack([input_ids.float(), torch.ones_like(input_ids, dtype=torch.float)], dim=-1)
            hidden[:, 0] = torch.tensor([3.0, 4.0])  # CLS 위치
            return type("Out", (), {"last_hidden_state": hidden})()

    lin = torch.nn.Linear(2, 1)
    lin.weight.data = torch.tensor([[1.0, 0.0]])  # 토큰 가중치 = 토큰 id 값
    lin.bias.data = torch.zeros(1)
    enc.tokenizer, enc.model, enc.sparse_linear = Tok(), Model(), lin
    dense, sparse = enc.encode(["x", "y"])
    np.testing.assert_allclose(dense, [[0.6, 0.8], [0.6, 0.8]], rtol=1e-6)  # CLS 벡터를 정규화
    assert sparse == [{5: 5.0, 6: 6.0}, {7: 7.0}]  # 특수 토큰(0, 2)과 패딩(9) 제외


def test_b2_kit_and_import(world, tmp_path: Path):
    from conflab.analyze import load_results
    from conflab.factlabel import items_from_records

    kits, analyses = tmp_path / "b2", tmp_path / "analyses"
    kit_args = ["b2-kit", "--profiles", str(world["profiles"][0]), "--profile", "p00", "--deck", "kv",
                "--decks", str(world["decks"]), "--extracted", str(world["ex"]), "--out", str(kits)]
    assert main(kit_args) == 2 and not kits.exists()  # 덱 AI 처리 비허용 + 동의 없음 → 키트를 만들지 않는다
    world["decks"].write_text(world["decks"].read_text(encoding="utf-8").replace("abstract_url", "abstract_url\tai_processing")
                              .replace("example.org/kv\n", "example.org/kv\tallowed\n"), encoding="utf-8")
    world["profiles"][0].write_text(json.dumps({"profile_id": "p00", "topic": "kv cache", "problem": "reuse", "keywords": ["kv cache"],
                                                "consent": {"llm": True, "b2": True}}), encoding="utf-8")
    assert main(kit_args) == 0
    kit = kits / "p00_kv_notebooklm"
    prompt = (kit / "prompt.txt").read_text(encoding="utf-8")
    assert "연구 주제" in prompt and "어떻게 활용" in prompt and "NotebookLM" in (kit / "protocol.md").read_text(encoding="utf-8")
    imp = ["b2-import", "--profile", "p00", "--deck", "kv", "--decks", str(world["decks"]), "--kits", str(kits), "--analyses", str(analyses)]
    assert main(imp) == 2  # 빈 답
    (kit / "answer.md").write_text("KV cache를 재사용하면 지연이 줄어든다고 slide 1에서 설명합니다.\n", encoding="utf-8")
    assert main(imp) == 0
    (rec,) = load_results(analyses)
    assert rec["condition"] == "B2_notebooklm" and rec["model"] == "product:notebooklm"
    by_id = {f"kv/s00{i}": {"deck_id": "kv", "fields": {}, "status": "ok"} for i in (1, 2)}
    items = items_from_records([], [rec], by_id)
    assert items and items[0]["condition"] == "B2_notebooklm" and items[0]["slide_ids"] == ["kv/s001"]
