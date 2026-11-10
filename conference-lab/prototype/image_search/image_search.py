"""선택 실험: 슬라이드 이미지 기반 검색 (midterm-plan R3·F6·F7, 시간이 부족하면 가장 먼저 자르는 항목).

ColPali 계열의 작은 모델 vidore/colSmol-256M으로 슬라이드 PNG를 직접 임베딩하고(멀티 벡터),
프로필 질의와 MaxSim으로 점수를 매긴다. 텍스트 추출을 거치지 않는 대신, 결과를 근거로 쓰려면 여전히
슬라이드 텍스트로 검증해야 한다 (AGENTS §4.5) → 여기서는 검색 순위만 만들고 비교한다.

- 단위는 텍스트 검색과 같다 (near-dup 묶음 = 1단위, 점수는 묶음 안 이미지 중 최댓값).
- 결과는 ../../eval/runs/retrieval_runs_image.tsv (system=image_colsmol, 커밋 동의 프로필만)와 로컬 파일.
  `python -m conflab pool --runs ../eval/runs/retrieval_runs.tsv ../eval/runs/retrieval_runs_image.tsv ...`로
  관련도 풀에 넣고, retrieval-eval로 같은 라벨에서 비교한다.
- 모두 로컬 실행. 외부로 보내는 것이 없다.

실행: cd prototype/image_search && make setup && make run
"""

from __future__ import annotations

import argparse
import datetime
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))  # conflab (순수 파이썬 부분만 쓴다: corpus, profiles, retrieve.write_runs)

from conflab import paths  # noqa: E402
from conflab.corpus import slide_units  # noqa: E402
from conflab.profiles import attach_generated, build_queries, can_commit, load_profiles  # noqa: E402
from conflab.retrieve import replace_runs  # noqa: E402

MODEL = "vidore/colSmol-256M"


def load_slides(extracted: Path) -> list[dict]:
    """conflab.extract.load_slides와 같음 (pymupdf 없이 읽으려고 여기 둔다)."""
    out: list[dict] = []
    for d in sorted(p for p in extracted.iterdir() if p.is_dir() and not p.name.startswith(".")):
        f = d / "slides.jsonl"
        if f.exists():
            out.extend(json.loads(line) for line in f.read_text(encoding="utf-8").splitlines() if line.strip())
    return out
SYSTEM = "image_colsmol"


def pick_device(torch) -> str:
    if torch.cuda.is_available():
        return "cuda"
    if torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def image_key(paths_: list[Path]) -> list[str]:
    """캐시 키: 경로 + 크기 + 수정 시각. 같은 경로에 다시 추출한 이미지가 오면 다시 계산한다."""
    out = []
    for p in paths_:
        st = p.stat()
        out.append(f"{p}|{st.st_size}|{st.st_mtime_ns}")
    return out


def embed_images(model, processor, torch, paths_: list[Path], batch: int, cache: Path) -> list:
    from PIL import Image

    key = image_key(paths_)
    if cache.exists():
        saved = torch.load(cache, map_location="cpu", weights_only=True)
        if saved.get("model") == MODEL and saved.get("key") == key:
            return saved["emb"]
    out = []
    with torch.no_grad():
        for i in range(0, len(paths_), batch):
            imgs = [Image.open(p).convert("RGB") for p in paths_[i: i + batch]]
            b = processor.process_images(imgs).to(model.device)
            emb = model(**b)
            out.extend(e.float().cpu() for e in emb)
            print(f"  images {min(i + batch, len(paths_))}/{len(paths_)}", flush=True)
    cache.parent.mkdir(parents=True, exist_ok=True)
    torch.save({"model": MODEL, "key": key, "emb": out}, cache)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--depth", type=int, default=50)
    ap.add_argument("--batch", type=int, default=4)
    ap.add_argument("--out", type=Path, default=paths.RUNS_DIR / "retrieval_runs_image.tsv")
    ap.add_argument("--local-out", type=Path, default=paths.DATA_DIR / "runs" / "retrieval_runs_image.local.tsv")
    args = ap.parse_args(argv)

    import torch
    from colpali_engine.models import ColIdefics3, ColIdefics3Processor

    from conflab.collect import load_decks

    decks = load_decks(paths.DECKS_TSV)
    titles = {d.deck_id: d.title for d in decks}
    slides = [s for s in load_slides(paths.EXTRACTED_DIR) if s["deck_id"] in titles]
    units = slide_units(slides, titles)
    by_id = {s["slide_id"]: s for s in slides}
    images: list[Path] = []
    owner: list[str] = []  # 이미지 → 단위 id
    for u in units:
        for sid in u.members:
            s = by_id[sid]
            if s.get("image"):
                images.append(paths.EXTRACTED_DIR / s["deck_id"] / s["image"])
                owner.append(u.unit_id)
    device = pick_device(torch)
    t0 = time.time()
    dtype = torch.float32 if device == "mps" else torch.bfloat16
    model = ColIdefics3.from_pretrained(MODEL, torch_dtype=dtype).to(device).eval()
    processor = ColIdefics3Processor.from_pretrained(MODEL)
    print(f"{MODEL} on {device}: {len(images)} images in {len(units)} units")
    img_emb = embed_images(model, processor, torch, images, args.batch, paths.INDEX_DIR / "colsmol" / "images.pt")
    profiles = load_profiles(paths.default_profile_paths())
    rows = {True: [], False: []}
    for p in profiles:
        p = attach_generated(p, paths.QUERIES_DIR)
        queries = build_queries(p)
        with torch.no_grad():
            qb = processor.process_queries(list(queries.values())).to(model.device)
            q_emb = [e.float().cpu() for e in model(**qb)]
        scores = processor.score_multi_vector(q_emb, img_emb)  # [질의, 이미지]
        for qi, qtype in enumerate(queries):
            best: dict[str, float] = {}
            for j, uid in enumerate(owner):
                v = float(scores[qi][j])
                if v > best.get(uid, float("-inf")):
                    best[uid] = v
            ranked = sorted(best.items(), key=lambda kv: (-kv[1], kv[0]))[: args.depth]
            rows[can_commit(p)].append(("slide", SYSTEM, qtype, p["profile_id"], ranked))
    meta = {"created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "model": MODEL,
            "device": device, "images": len(images), "units": len(units), "seconds": round(time.time() - t0, 1),
            "scoring": "MaxSim (colpali_engine score_multi_vector), unit score = max over its slide images"}
    # 두 파일 모두 이번 실행으로 바꾼다 (해당 프로필이 없으면 지난 결과를 지운다)
    for commit, out in ((True, args.out), (False, args.local_out)):
        n = replace_runs(out, rows[commit], meta)
        print(f"{n} rows → {out}" if n else f"no rows for {out.name} (old file removed if any)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
