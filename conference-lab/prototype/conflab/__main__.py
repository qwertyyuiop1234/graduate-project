"""CLI: python -m conflab <command>. 명령 목록은 `python -m conflab -h`."""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from pathlib import Path

from . import paths


def cmd_collect(args) -> int:
    from .collect import MIN_INTERVAL, PoliteFetcher, collect, dry_run, load_decks

    all_decks = load_decks(args.decks)
    decks = all_decks
    if args.only:
        wanted = set(args.only)
        unknown = wanted - {d.deck_id for d in decks}
        if unknown:
            print(f"unknown deck ids: {sorted(unknown)}", file=sys.stderr)
            return 2
        decks = [d for d in decks if d.deck_id in wanted]
    if not math.isfinite(args.min_interval) or args.min_interval < MIN_INTERVAL:
        print(f"--min-interval must be a number >= {MIN_INTERVAL:.0f}s (USENIX Crawl-delay 10, AGENTS.md §11)", file=sys.stderr)
        return 2
    fetcher = PoliteFetcher(min_interval=args.min_interval)
    if args.dry_run:
        dry_run(decks, fetcher)
        return 0
    # 일부만 받을 때도 매니페스트에는 전체 목록이 decks.tsv 순서로 남는다.
    records = collect(decks, args.raw, args.abstracts, args.manifest, fetcher, args.refresh,
                      order=[d.deck_id for d in all_decks], refresh_abstracts=args.refresh_abstracts)
    bad = [r["deck_id"] for r in records if r["slides"]["status"] != "ok" or r["abstract"]["status"] != "ok"]
    print(f"\n{len(records) - len(bad)}/{len(records)} decks fully ok; requests sent: {fetcher.requests}")
    if bad:
        print("check: " + ", ".join(bad))
    return 0


def cmd_extract(args) -> int:
    from .collect import load_manifest
    from .extract import extract_deck

    manifest = load_manifest(args.manifest)
    if args.deck:
        deck_ids = args.deck
    else:
        deck_ids = [d for d, r in manifest.items() if r["slides"]["status"] == "ok"]
        deck_ids += sorted(p.stem for p in args.raw.glob("*.pptx") if p.stem not in deck_ids)
    if not deck_ids:
        print("no decks to extract (run collect first)", file=sys.stderr)
        return 2
    from .ocr import OcrUnavailable

    failed: list[str] = []
    for deck_id in deck_ids:
        sha = (manifest.get(deck_id) or {}).get("slides", {}).get("sha256")
        try:
            meta = extract_deck(deck_id, args.raw, args.out, source_sha256=sha, render_dpi=args.dpi,
                                ocr_mode=args.ocr, ocr_threshold=args.ocr_threshold, ocr_dpi=args.ocr_dpi,
                                ocr_lang=args.ocr_lang)
        except OcrUnavailable as e:  # 환경 문제: 다른 덱도 똑같이 실패하므로 바로 멈춘다
            print(f"error: {e}", file=sys.stderr)
            return 2
        except Exception as e:  # 덱 하나가 깨져도 나머지는 계속 (이전 결과는 그대로 남는다)
            failed.append(deck_id)
            print(f"{deck_id:28s} FAILED {type(e).__name__}: {e}", file=sys.stderr)
            continue
        warn = f"  warnings: {meta['warnings']}" if meta["warnings"] else ""
        print(f"{deck_id:28s} slides={meta['slides']:3d} {meta['status_counts']} ocr={meta['ocr_slides']} near_dup={meta['near_dup_slides']}{warn}")
    if failed:
        print(f"\n{len(failed)} deck(s) failed: {', '.join(failed)}", file=sys.stderr)
        return 1
    return 0


def cmd_sample(args) -> int:
    from .extract import load_slides
    from .sample import sample_slides, write_sample

    slides = load_slides(args.extracted)
    picked = sample_slides(slides, n=args.n, seed=args.seed)
    write_sample(args.out, picked, args.seed)
    by = {}
    for s in picked:
        by[s["deck_id"]] = by.get(s["deck_id"], 0) + 1
    print(f"{len(picked)} slides from {len(by)} decks → {args.out}")
    return 0


def cmd_review(args) -> int:
    from .extract import load_slides
    from .review import build_review
    from .sample import read_sample

    slides = load_slides(args.extracted, args.deck or None)
    if not args.deck:
        ids = read_sample(args.sample)
        index = {s["slide_id"]: s for s in slides}
        missing = [i for i in ids if i not in index]
        if missing:
            print(f"sample ids not found in extracted data: {missing[:5]}...", file=sys.stderr)
            return 2
        slides = [index[i] for i in ids]
    out = build_review(slides, args.extracted, args.out)
    print(f"{len(slides)} slides → {out}")
    return 0


def cmd_recall(args) -> int:
    from .extract import load_slides
    from .textutil import word_count, word_recall

    index = {s["slide_id"]: s for s in load_slides(args.extracted)}
    rows = []
    with open(args.transcripts, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            t = json.loads(line)
            s = index.get(t["slide_id"])
            if s is None:
                print(f"skip unknown slide {t['slide_id']}", file=sys.stderr)
                continue
            fields = s["fields"]
            primary = "\n".join(fields[n]["text"] for n in ("text_layer", "pptx") if n in fields)
            combined = primary + ("\n" + fields["ocr"]["text"] if "ocr" in fields else "")
            rows.append({
                "slide_id": t["slide_id"],
                "annotator": t.get("annotator", ""),
                "ref_words": word_count(t["text"]),
                "recall_primary": word_recall(t["text"], primary),
                "recall_with_ocr": word_recall(t["text"], combined),
                "ocr_used": "ocr" in fields,
            })
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(["slide_id", "annotator", "ref_words", "recall_primary", "recall_with_ocr", "ocr_used"])
        for r in rows:
            w.writerow([r["slide_id"], r["annotator"], r["ref_words"],
                        "" if r["recall_primary"] is None else f"{r['recall_primary']:.4f}",
                        "" if r["recall_with_ocr"] is None else f"{r['recall_with_ocr']:.4f}", int(r["ocr_used"])])
    for key in ("recall_primary", "recall_with_ocr"):
        vals = [r[key] for r in rows if r[key] is not None]
        if vals:
            print(f"{key:16s} mean={sum(vals) / len(vals):.3f} (n={len(vals)})")
    print(f"→ {args.out}")
    return 0


def cmd_labels_summary(args) -> int:
    from .stats import cohen_kappa, wilson

    tables = []
    for path in args.files:
        with open(path, encoding="utf-8", newline="") as f:
            tables.append({r["slide_id"]: r["label"] for r in csv.DictReader(f)})
    for path, labels in zip(args.files, tables):
        n = len(labels)
        print(f"{path} (n={n})")
        for code in ("ok", "partial", "fail"):
            k = sum(1 for v in labels.values() if v == code)
            lo, hi = wilson(k, n)
            print(f"  {code:8s} {k:3d}  {k / n if n else 0:.1%}  95% CI [{lo:.1%}, {hi:.1%}]")
    if len(tables) == 2:
        common = sorted(set(tables[0]) & set(tables[1]))
        kappa = cohen_kappa([tables[0][i] for i in common], [tables[1][i] for i in common])
        print(f"Cohen's kappa on {len(common)} common slides: {kappa if kappa is None else round(kappa, 3)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="conflab", description="Conference Lab 1단계 프로토타입")
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("collect", help="덱 PDF·초록 수집, 매니페스트 갱신 (robots.txt, 호스트당 10초 간격)")
    c.add_argument("--decks", type=Path, default=paths.DECKS_TSV)
    c.add_argument("--manifest", type=Path, default=paths.MANIFEST)
    c.add_argument("--raw", type=Path, default=paths.RAW_DIR)
    c.add_argument("--abstracts", type=Path, default=paths.ABSTRACT_DIR)
    c.add_argument("--only", nargs="+", metavar="DECK_ID")
    c.add_argument("--refresh", action="store_true", help="이미 받은 덱·초록도 다시 받기 (실패한 기록 포함)")
    c.add_argument("--refresh-abstracts", action="store_true", help="초록 페이지만 다시 받기")
    c.add_argument("--min-interval", type=float, default=10.0, help="같은 호스트 요청 간 최소 초 (기본 10)")
    c.add_argument("--dry-run", action="store_true", help="robots.txt 확인만 하고 받지 않기")
    c.set_defaults(func=cmd_collect)

    e = sub.add_parser("extract", help="덱 → 슬라이드 JSONL + PNG")
    e.add_argument("--manifest", type=Path, default=paths.MANIFEST)
    e.add_argument("--raw", type=Path, default=paths.RAW_DIR)
    e.add_argument("--out", type=Path, default=paths.EXTRACTED_DIR)
    e.add_argument("--deck", nargs="+", metavar="DECK_ID")
    e.add_argument("--ocr", choices=("none", "low_text", "all"), default="low_text")
    e.add_argument("--ocr-threshold", type=int, default=15, help="이 단어 수 미만이면 OCR (기본 15)")
    e.add_argument("--ocr-dpi", type=int, default=300)
    e.add_argument("--ocr-lang", default="eng")
    e.add_argument("--dpi", type=int, default=110, help="슬라이드 PNG 해상도")
    e.set_defaults(func=cmd_extract)

    s = sub.add_parser("sample", help="추출 품질 라벨용 표본 뽑기")
    s.add_argument("--extracted", type=Path, default=paths.EXTRACTED_DIR)
    s.add_argument("--out", type=Path, default=paths.EXTRACTION_SAMPLE)
    s.add_argument("--n", type=int, default=50)
    s.add_argument("--seed", type=int, default=20261103)
    s.set_defaults(func=cmd_sample)

    r = sub.add_parser("review", help="라벨링용 HTML 만들기 (표본 또는 --deck)")
    r.add_argument("--extracted", type=Path, default=paths.EXTRACTED_DIR)
    r.add_argument("--sample", type=Path, default=paths.EXTRACTION_SAMPLE)
    r.add_argument("--deck", nargs="+", metavar="DECK_ID", help="표본 대신 이 덱의 모든 슬라이드")
    r.add_argument("--out", type=Path, default=paths.REPORT_DIR / "extraction_review.html")
    r.set_defaults(func=cmd_review)

    rc = sub.add_parser("recall", help="손 전사 대비 단어 재현율")
    rc.add_argument("transcripts", type=Path)
    rc.add_argument("--extracted", type=Path, default=paths.EXTRACTED_DIR)
    rc.add_argument("--out", type=Path, default=paths.LABELS_DIR / "extraction_recall.tsv")
    rc.set_defaults(func=cmd_recall)

    ls = sub.add_parser("labels-summary", help="라벨 CSV 집계 (Wilson 95%%), 두 파일이면 Cohen's kappa")
    ls.add_argument("files", type=Path, nargs="+")
    ls.set_defaults(func=cmd_labels_summary)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
