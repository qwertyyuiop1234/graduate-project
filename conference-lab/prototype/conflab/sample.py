"""추출 품질 라벨용 슬라이드 표본 (prototype-spec §5: 50장).

- 애니메이션 단계로 거의 같은 페이지(near_dup_prev)는 뺀다.
- 문제가 생기기 쉬운 슬라이드(글자 적음·이미지 위주·OCR·추출 실패)를 약 40% 넣는다.
- 덱마다 고르게 뽑는다. 시드를 고정해 다시 뽑아도 같은 표본이 나온다.
"""

from __future__ import annotations

import csv
import random
from pathlib import Path

HARD_FLAGS = {"sparse_text", "image_heavy", "ocr_used", "no_text_layer", "ocr_error", "pptx_error", "pptx_chart_error"}


def stratum(slide: dict) -> str:
    if slide["status"] == "extraction_failed" or HARD_FLAGS.intersection(slide["flags"]):
        return "hard"
    return "normal"


def _round_robin(slides: list[dict], k: int, rng: random.Random) -> list[dict]:
    by_deck: dict[str, list[dict]] = {}
    for s in slides:
        by_deck.setdefault(s["deck_id"], []).append(s)
    for items in by_deck.values():
        rng.shuffle(items)
    decks = sorted(by_deck)
    rng.shuffle(decks)
    out: list[dict] = []
    while len(out) < k and any(by_deck.values()):
        for d in decks:
            if by_deck[d] and len(out) < k:
                out.append(by_deck[d].pop())
    return out


def sample_slides(slides: list[dict], n: int = 50, hard_share: float = 0.4, seed: int = 20261103) -> list[dict]:
    rng = random.Random(seed)
    pool = [s for s in slides if s.get("near_dup_prev") is None]
    hard = [s for s in pool if stratum(s) == "hard"]
    normal = [s for s in pool if stratum(s) == "normal"]
    k_hard = min(len(hard), round(n * hard_share))
    picked = _round_robin(hard, k_hard, rng)
    picked += _round_robin(normal, n - len(picked), rng)
    if len(picked) < n:  # normal이 모자라면 hard에서 채운다
        rest = [s for s in hard if s not in picked]
        picked += _round_robin(rest, n - len(picked), rng)
    return sorted(picked, key=lambda s: (s["deck_id"], s["index"]))


def write_sample(path: Path, picked: list[dict], seed: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(f"# extraction label sample, seed={seed}, n={len(picked)}. slide ids only (no deck text).\n")
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(["slide_id", "deck_id", "stratum", "status"])
        for s in picked:
            w.writerow([s["slide_id"], s["deck_id"], stratum(s), s["status"]])


def read_sample(path: Path) -> list[str]:
    with open(path, encoding="utf-8", newline="") as f:
        rows = csv.DictReader((line for line in f if not line.startswith("#")), delimiter="\t")
        return [r["slide_id"] for r in rows]
