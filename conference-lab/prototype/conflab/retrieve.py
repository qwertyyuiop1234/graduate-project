"""검색 비교 (prototype-spec §2 검색 비교, AGENTS.md §5).

시스템:
- bm25: 어휘 검색 (bm25s, Lucene BM25 k1=1.5 b=0.75, 영어 불용어 제거 + Snowball 어간 추출)
- dense: bge-m3 dense, 코사인
- sparse: bge-m3 sparse (토큰 가중치 내적)
- rrf_dense_bm25, rrf_dense_sparse, rrf_all: Reciprocal Rank Fusion (k=60)
- rrf_all+rerank: rrf_all 상위 N개(기본 30)를 bge-reranker-v2-m3로 다시 정렬하고, 그 뒤에는 rrf_all 순서를
  그대로 붙인다 (다른 시스템과 길이를 맞춰 발표 순위가 공정하게). 그래서 이 시스템의 N+1위부터는 점수가 RRF 점수다.

실행 결과(run)는 질의마다 [(unit_id, score), ...] (점수 내림차순, 같으면 unit_id 순).
RRF는 전체 순위를 합친 뒤 출력 깊이(--depth)로 자른다. 어휘 검색은 점수 0인 문서(겹치는 단어 없음)를 넣지 않는다.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np

from .corpus import Unit
from .encoders import EmbeddingCache, Sparse, sparse_dot

RRF_K = 60
BASE_SYSTEMS = ("bm25", "dense", "sparse")
FUSIONS = {
    "rrf_dense_bm25": ("dense", "bm25"),
    "rrf_dense_sparse": ("dense", "sparse"),
    "rrf_all": ("dense", "sparse", "bm25"),
}
RERANK_BASE = "rrf_all"
RERANK_SYSTEM = "rrf_all+rerank"
SYSTEMS = BASE_SYSTEMS + tuple(FUSIONS) + (RERANK_SYSTEM,)

Ranked = list[tuple[str, float]]


def rank(ids: list[str], scores: np.ndarray, depth: int | None = None, drop_nonpositive: bool = False) -> Ranked:
    pairs = [(i, float(s)) for i, s in zip(ids, scores, strict=True) if not (drop_nonpositive and s <= 0)]
    pairs.sort(key=lambda p: (-p[1], p[0]))
    return pairs if depth is None else pairs[:depth]


def rrf(runs: list[Ranked], k: int = RRF_K, depth: int | None = None) -> Ranked:
    """점수 = Σ 1/(k + 순위), 순위는 1부터. 한 결과에 없는 문서는 그 결과에서 0점."""
    fused: dict[str, float] = {}
    for run in runs:
        for r, (uid, _) in enumerate(run, start=1):
            fused[uid] = fused.get(uid, 0.0) + 1.0 / (k + r)
    # 수학적으로 같은 점수가 덧셈 순서 때문에 끝자리만 다를 수 있다 → 반올림해서 비교하고 같으면 unit_id 순
    out = sorted(fused.items(), key=lambda p: (-round(p[1], 12), p[0]))
    return out if depth is None else out[:depth]


class LexicalIndex:
    def __init__(self, texts: list[str]):
        import bm25s
        import Stemmer

        self._bm25s = bm25s
        self.stemmer = Stemmer.Stemmer("english")
        tokens = self._tok(texts)
        self.bm25 = bm25s.BM25()  # method="lucene", k1=1.5, b=0.75
        self.bm25.index(tokens, show_progress=False)
        self.n = len(texts)

    def _tok(self, texts: list[str]) -> list[list[str]]:
        return self._bm25s.tokenize(texts, stopwords="en", stemmer=self.stemmer, return_ids=False, show_progress=False)

    def scores(self, query: str) -> np.ndarray:
        qt = self._tok([query])[0]
        if not qt:
            return np.zeros(self.n, dtype=np.float32)
        return np.asarray(self.bm25.get_scores(qt), dtype=np.float32)


@dataclass
class Index:
    units: list[Unit]
    dense: np.ndarray
    sparse: list[Sparse]
    lexical: LexicalIndex

    @property
    def ids(self) -> list[str]:
        return [u.unit_id for u in self.units]


def build_index(units: list[Unit], cache: EmbeddingCache) -> tuple[Index, int]:
    if not units:
        raise ValueError("no units to index")
    texts = [u.text for u in units]
    dense, sparse, new = cache.encode(texts)
    return Index(units, dense, sparse, LexicalIndex(texts)), new


def search(
    index: Index,
    query: str,
    query_dense: np.ndarray,
    query_sparse: Sparse,
    depth: int,
    reranker: Callable[[str, list[str]], list[float]] | None = None,
    rerank_n: int = 30,
) -> dict[str, Ranked]:
    if depth < 1 or rerank_n < 1:
        raise ValueError("depth and rerank_n must be >= 1")
    ids = index.ids
    full: dict[str, Ranked] = {  # 전체 순위 (합치기는 자르기 전에 한다)
        "bm25": rank(ids, index.lexical.scores(query), drop_nonpositive=True),
        "dense": rank(ids, index.dense @ query_dense),
        "sparse": rank(ids, np.array([sparse_dot(query_sparse, d) for d in index.sparse], dtype=np.float32), drop_nonpositive=True),
    }
    for name, parts in FUSIONS.items():
        full[name] = rrf([full[p] for p in parts])
    if reranker is not None:
        base = full[RERANK_BASE]
        head = base[:rerank_n]
        text = {u.unit_id: u.text for u in index.units}
        scores = reranker(query, [text[uid] for uid, _ in head]) if head else []
        reranked = sorted(((uid, float(s)) for (uid, _), s in zip(head, scores, strict=True)), key=lambda p: (-p[1], p[0]))
        full[RERANK_SYSTEM] = reranked + base[rerank_n:]
    return {name: ranked[:depth] for name, ranked in full.items()}


def talk_ranking(slide_run: Ranked, abstract_run: Ranked, deck_of: dict[str, str], k: int = RRF_K) -> Ranked:
    """발표 순위 = RRF(슬라이드 최고 순위로 줄 세운 발표, 초록 순위). 추천은 발표 단위로 모아 쓴다 (AGENTS §5)."""
    by_slide: list[str] = []
    for uid, _ in slide_run:
        d = deck_of[uid]
        if d not in by_slide:
            by_slide.append(d)
    by_abstract = [deck_of[uid] for uid, _ in abstract_run]
    return rrf([[(d, 0.0) for d in by_slide], [(d, 0.0) for d in by_abstract]], k=k)


RUN_COLUMNS = ["kind", "system", "qtype", "profile_id", "rank", "unit_id", "score"]


def write_runs(path: Path, rows: list[tuple[str, str, str, str, Ranked]]) -> int:
    """rows: (kind, system, qtype, profile_id, ranked). ID와 점수만 쓴다 (덱 텍스트 없음)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    tmp = path.with_name(f".{path.name}.tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(RUN_COLUMNS)
        for kind, system, qtype, pid, ranked in rows:
            for r, (uid, score) in enumerate(ranked, start=1):
                w.writerow([kind, system, qtype, pid, r, uid, f"{score:.6f}"])
                n += 1
    tmp.replace(path)
    return n


def replace_runs(path: Path, rows: list[tuple[str, str, str, str, Ranked]], meta: dict | None = None) -> int:
    """이번 실행 결과로 파일을 통째로 바꾼다. 결과가 없으면 지난 파일(과 meta)을 지운다.

    예: 커밋 동의를 철회한 프로필의 지난 순위가 커밋용 파일에 남지 않게 한다.
    """
    meta_path = path.with_name(path.stem + ".meta.json")
    if not rows:
        for p in (path, meta_path):
            if p.exists():
                p.unlink()
        return 0
    n = write_runs(path, rows)
    if meta is not None:
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return n


def read_runs(*paths: Path) -> dict[tuple[str, str, str, str], Ranked]:
    """(kind, system, qtype, profile_id) → ranked. 여러 파일(커밋용 + 로컬용)을 합친다. 없는 파일은 건너뛴다.
    같은 키가 두 파일에 있으면 오류 (한 프로필은 한 파일에만 있어야 한다)."""
    runs: dict[tuple[str, str, str, str], list[tuple[int, str, float]]] = {}
    for path in paths:
        if not path.exists():
            continue
        seen_here: set[tuple[str, str, str, str]] = set()
        with open(path, encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f, delimiter="\t"):
                key = (row["kind"], row["system"], row["qtype"], row["profile_id"])
                if key in runs and key not in seen_here:
                    raise ValueError(f"{path}: run {key} also appears in another runs file")
                seen_here.add(key)
                runs.setdefault(key, []).append((int(row["rank"]), row["unit_id"], float(row["score"])))
    return {k: [(u, s) for _, u, s in sorted(v)] for k, v in runs.items()}
