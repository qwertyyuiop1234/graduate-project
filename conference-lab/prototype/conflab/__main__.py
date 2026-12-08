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
    bad = [r["deck_id"] for r in records
           if r["slides"]["status"] != "ok" or r["abstract"]["status"] not in ("ok", "no_url")]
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
        with open(path, encoding="utf-8-sig", newline="") as f:  # 엑셀로 다시 저장하면 BOM이 붙는다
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


def _load_profiles_or_fail(given: list[Path] | None):
    from .profiles import load_profiles

    profile_paths = given or paths.default_profile_paths()
    if not profile_paths:
        print(f"no profiles: put JSON files in {paths.PROFILE_DIR} or keep {paths.TEST_PROFILE}", file=sys.stderr)
        return None
    return load_profiles(profile_paths)


def _versions() -> dict:
    import importlib.metadata as md

    out = {}
    for pkg in ("torch", "transformers", "bm25s", "PyStemmer", "numpy"):
        try:
            out[pkg] = md.version(pkg)
        except md.PackageNotFoundError:
            out[pkg] = None
    return out


def _sha256(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else "missing"


def cmd_search(args) -> int:
    import datetime
    import hashlib
    import time

    from .collect import load_decks
    from .corpus import abstract_units, slide_units
    from .encoders import BgeM3, EmbeddingCache, Reranker, text_key
    from .extract import load_slides
    from .profiles import attach_generated, build_queries, can_commit, kw_has_hangul
    from .retrieve import RRF_K, SYSTEMS, build_index, replace_runs, search, talk_ranking

    if args.depth < 1 or args.rerank_n < 1:
        print("--depth and --rerank-n must be >= 1", file=sys.stderr)
        return 2
    # 일부 프로필만 돌리면서 기본 출력 파일을 덮어쓰면 다른 프로필의 결과가 사라진다
    if args.with_vlm and (args.out == paths.RETRIEVAL_RUNS or args.local_out == paths.LOCAL_RUNS):
        print("with --with-vlm, pass --out and --local-out (a separate variant run; keep the default runs as the baseline)",
              file=sys.stderr)
        return 2
    if args.profiles and (args.out == paths.RETRIEVAL_RUNS or args.local_out == paths.LOCAL_RUNS):
        print("with --profiles, also pass --out and --local-out (default run files hold every profile)", file=sys.stderr)
        return 2
    profiles = _load_profiles_or_fail(args.profiles)
    if profiles is None:
        return 2
    decks = [d for d in load_decks(args.decks) if d.role != "demo"]
    titles = {d.deck_id: d.title for d in decks}
    roles = {d.deck_id: d.role for d in decks}
    all_slides = load_slides(args.extracted)
    slides = [s for s in all_slides if s["deck_id"] in titles]  # decks.tsv에 있는 덱만
    extra = sorted({s["deck_id"] for s in all_slides} - set(titles))
    if extra:
        print(f"note: skipping extracted decks not in {args.decks.name}: {extra}")
    vlm = None
    if args.with_vlm:
        from .corpus import load_vlm

        vlm = load_vlm(args.extracted, sorted(titles))
        print(f"with-vlm: {len(vlm)} slide descriptions (T3) added to retrieval text")
    s_units = slide_units(slides, titles, context=args.context, vlm=vlm)
    a_units = abstract_units([d.deck_id for d in decks], titles, args.abstracts)
    if not s_units:
        print("no usable slides (run collect and extract first)", file=sys.stderr)
        return 2
    if not a_units:
        print(f"warning: no abstracts in {args.abstracts}; talk ranking uses slides only", file=sys.stderr)
    merged = sum(len(u.members) for u in s_units)
    print(f"units: {len(s_units)} slide units (from {merged} slides, near-dup runs merged), {len(a_units)} abstracts")

    t0 = time.time()
    encoder = BgeM3(device=args.device, max_length=args.max_length)
    cache = EmbeddingCache(args.cache / encoder.model_id.replace("/", "__"), encoder)
    s_index, new_s = build_index(s_units, cache)
    a_index, new_a = build_index(a_units, cache) if a_units else (None, 0)
    print(f"bge-m3 {encoder.revision[:12]} on {encoder.device}: encoded {new_s + new_a} new texts ({time.time() - t0:.1f}s)")
    reranker = None if args.no_rerank else Reranker(device=args.device)
    score = reranker.score if reranker else None
    deck_of = {u.unit_id: u.deck_id for u in s_units + a_units}

    rows = {True: [], False: []}  # can_commit → rows
    qtypes_used: dict[bool, dict[str, list[str]]] = {True: {}, False: {}}
    for p in profiles:
        p = attach_generated(p, args.queries)
        pid, commit = p["profile_id"], can_commit(p)
        queries = build_queries(p)
        qtypes_used[commit][pid] = list(queries)
        if kw_has_hangul(queries):
            print(f"warning: {pid} kw query has Hangul; set queries.kw to English keywords", file=sys.stderr)
        if "llm" not in queries:
            print(f"note: {pid} has no queries.llm (needs the LLM step) → llm query type skipped")
        qdense, qsparse = encoder.encode(list(queries.values()))
        for (qtype, q), qd, qs in zip(queries.items(), qdense, qsparse, strict=True):
            sr = search(s_index, q, qd, qs, depth=args.depth, reranker=score, rerank_n=args.rerank_n)
            ar = (search(a_index, q, qd, qs, depth=len(a_units), reranker=score, rerank_n=len(a_units))
                  if a_index else {system: [] for system in sr})
            for system in sr:
                rows[commit].append(("slide", system, qtype, pid, sr[system]))
                rows[commit].append(("abstract", system, qtype, pid, ar[system]))
                rows[commit].append(("talk", system, qtype, pid, talk_ranking(sr[system], ar[system], deck_of)))

    fingerprint = hashlib.sha256("\n".join(f"{u.unit_id}\t{text_key(u.text)}" for u in s_units + a_units).encode()).hexdigest()
    meta_base = {
        "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "systems": [s for s in SYSTEMS if reranker or not s.endswith("+rerank")],
        "params": {"depth": args.depth, "rrf_k": RRF_K, "rerank_n": args.rerank_n, "context": args.context,
                   "with_vlm": bool(args.with_vlm),
                   "bm25": "bm25s lucene k1=1.5 b=0.75, english stopwords, snowball english stemmer",
                   "fusion": "RRF over full rankings, then cut to depth",
                   "rerank": f"top-{args.rerank_n} of rrf_all reranked, rest in rrf_all order",
                   "talk": "RRF(best slide rank per deck, abstract rank)"},
        "encoder": {"model": encoder.model_id, "revision": encoder.revision, "max_length": encoder.max_length, "device": encoder.device},
        "reranker": None if reranker is None else {"model": reranker.model_id, "revision": reranker.revision, "max_length": reranker.max_length},
        "corpus": {"slide_units": len(s_units), "slides_in_units": merged, "abstract_units": len(a_units), "fingerprint": fingerprint},
        "versions": _versions(),
        "seconds": round(time.time() - t0, 1),
    }
    # 두 파일 모두 이번 실행으로 바꾼다 (해당 프로필이 없으면 지난 결과를 지운다)
    for commit, out in ((True, args.out), (False, args.local_out)):
        n = replace_runs(out, rows[commit], {**meta_base, "profiles": qtypes_used[commit]})
        if n:
            print(f"{n} rows → {out}{'' if commit else ' (local: no commit consent)'}")
        else:
            print(f"no rows for {out.name} (old file removed if any)")

    # 함정 발표(role=trap)가 발표 순위에서 어디에 오는지. 함정은 KV cache 테스트 프로필(p00) 기준으로 고른 것이다.
    traps = sorted(d for d, r in roles.items() if r == "trap")
    print(f"\ntrap talk ranks (of {len(decks)} talks; traps chosen for the KV-cache test profile): {', '.join(traps)}")
    for kind, system, qtype, pid, ranked in rows[True] + rows[False]:
        if kind != "talk":
            continue
        order = [d for d, _ in ranked]
        ranks = [order.index(t) + 1 if t in order else None for t in traps]
        print(f"  {pid:6s} {qtype:4s} {system:16s} {ranks}")
    return 0


def cmd_pool(args) -> int:
    from .collect import load_decks
    from .corpus import slide_units
    from .extract import load_slides
    from .profiles import can_commit
    from .relevance import build_relevance_html, make_pool, write_pool
    from .retrieve import read_runs

    if args.profiles and (args.out == paths.RELEVANCE_POOL or args.local_out == paths.LOCAL_POOL):
        print("with --profiles, also pass --out and --local-out (default pool files hold every profile)", file=sys.stderr)
        return 2
    run_files = args.runs or paths.default_run_files()
    runs = read_runs(*run_files)
    if not runs:
        print(f"no runs in {[str(p) for p in run_files]} (run search first)", file=sys.stderr)
        return 2
    profiles = _load_profiles_or_fail(args.profiles)
    if profiles is None:
        return 2
    by_pid = {p["profile_id"]: p for p in profiles}
    if args.profiles:  # 지정한 프로필만
        runs = {k: v for k, v in runs.items() if k[3] in by_pid}
    pool = make_pool(runs, "slide", depth=args.depth, seed=args.seed)
    n_runs: dict[str, int] = {}
    for kind, _s, _q, pid in runs:
        if kind == "slide":
            n_runs[pid] = n_runs.get(pid, 0) + 1
    titles = {d.deck_id: d.title for d in load_decks(args.decks)}
    slides = load_slides(args.extracted)
    by_id = {s["slide_id"]: s for s in slides}
    units = {u.unit_id: u for u in slide_units([s for s in slides if s["deck_id"] in titles], titles, context="none")}
    # 먼저 모두 확인하고, 문제가 없을 때만 쓴다
    for pid, ids in pool.items():
        if pid not in by_pid:
            print(f"{pid}: runs exist but no profile file found (pass --profiles)", file=sys.stderr)
            return 2
        missing = [i for i in ids if i not in units or i not in by_id]
        if missing:
            print(f"{pid}: {len(missing)} pooled ids not in current extraction (re-run search): {missing[:3]}", file=sys.stderr)
            return 2
    for pid in by_pid:
        if pid not in pool:
            print(f"note: {pid} has no runs yet (run search) → no pool")
    runs_sha = _sha256(run_files[0]) if len(run_files) == 1 else ",".join(_sha256(p)[:16] for p in run_files)
    for commit, out in ((True, args.out), (False, args.local_out)):
        part = {pid: ids for pid, ids in pool.items() if can_commit(by_pid[pid]) == commit}
        if part:
            write_pool(out, part, args.depth, args.seed, n_runs, runs_sha)
            print(f"pool → {out}{'' if commit else ' (local: no commit consent)'}")
    for pid, ids in pool.items():
        out = build_relevance_html(by_pid[pid], ids, by_id, {u: list(units[u].members) for u in ids}, titles,
                                   {u: units[u].text for u in ids}, args.extracted, args.html_dir / f"relevance_{pid}.html")
        print(f"{pid}: {len(ids)} slides pooled from {n_runs[pid]} runs → {out}")
    return 0


def cmd_show(args) -> int:
    """검색 결과(ID·점수만 있는 TSV)를 슬라이드·발표 제목과 함께 보여 준다. 화면 출력만 하고 파일은 쓰지 않는다."""
    from .collect import load_decks
    from .extract import load_slides
    from .retrieve import SYSTEMS, read_runs

    runs = read_runs(*(args.runs or paths.default_run_files()))
    runs = {k: v for k, v in runs.items() if k[0] == args.kind}
    if not runs:
        print(f"no {args.kind} runs (run search first)", file=sys.stderr)
        return 2
    pids = sorted({k[3] for k in runs})
    pid = args.profile or pids[0]
    if pid not in pids:
        print(f"no runs for profile {pid}; have {pids}", file=sys.stderr)
        return 2
    decks = load_decks(args.decks)
    titles = {d.deck_id: d.title for d in decks}
    traps = {d.deck_id for d in decks if d.role == "trap"}
    slide_titles = {s["slide_id"]: (s.get("title") or {}).get("text") or "" for s in load_slides(args.extracted)} if args.kind == "slide" else {}
    present = {k[1] for k in runs if k[3] == pid}
    systems = [s for s in (args.systems or (*SYSTEMS, "image_colsmol")) if s in present]
    qtypes = [q for q in ("kw", "raw", "llm") if any(k[2] == q and k[3] == pid for k in runs)]
    for qtype in ([args.qtype] if args.qtype else qtypes):
        print(f"\n== profile {pid} · query {qtype} · {args.kind} top {args.top}")
        for system in systems:
            ranked = runs.get((args.kind, system, qtype, pid))
            if not ranked:
                continue
            print(f"  [{system}]")
            for r, (uid, score) in enumerate(ranked[: args.top], start=1):
                if args.kind == "slide":
                    label = slide_titles.get(uid, "")[:70]
                else:
                    deck = uid.split("/")[0]
                    label = titles.get(deck, "")[:60] + ("  ← 함정" if deck in traps else "")
                print(f"   {r:2d}. {uid:30s} {score:9.4f}  {label}")
    return 0


def cmd_retrieval_eval(args) -> int:
    from .relevance import GRADES, METRICS, REL_MIN, evaluate, read_qrels
    from .retrieve import read_runs
    from .stats import cohen_kappa, weighted_kappa

    run_files = args.runs or paths.default_run_files()
    runs = read_runs(*run_files)
    qrels, by_judge = read_qrels(args.files)
    judges = sorted({a for j in by_judge.values() for a in j})
    if len(judges) == 2:
        both = [j for j in by_judge.values() if len(j) == 2]
        a = [j[judges[0]] for j in both]
        b = [j[judges[1]] for j in both]
        k_exact = cohen_kappa(a, b)
        k_bin = cohen_kappa([x >= REL_MIN for x in a], [x >= REL_MIN for x in b])
        k_w = weighted_kappa(a, b, sorted(g for g, _, _ in GRADES))

        def fmt(k):
            return k if k is None else round(k, 3)

        print(f"kappa on {len(both)} items ({judges[0]} vs {judges[1]}): exact={fmt(k_exact)} "
              f"binary(>={REL_MIN})={fmt(k_bin)} quadratic-weighted={fmt(k_w)}")
    elif len(judges) > 2:
        print(f"note: {len(judges)} annotators; kappa is reported only for exactly two")
    for (kind, system, qtype, pid), ranked in sorted(runs.items()):
        if kind == "slide" and pid in qrels:
            unjudged = [u for u, _ in ranked[:10] if u not in qrels[pid]]
            if unjudged:
                print(f"warning: {pid} {system} {qtype}: {len(unjudged)} of top-10 unjudged (counted as 0)", file=sys.stderr)
    rows = evaluate(runs, qrels)
    names = list(METRICS)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(["system", "qtype"] + names + [f"n_{m}" for m in names])
        for r in rows:
            w.writerow([r["system"], r["qtype"]] + ["" if r[m] is None else f"{r[m]:.4f}" for m in names] + [r[f"n_{m}"] for m in names])
    print(f"{'system':16s} {'qtype':5s} " + " ".join(f"{m:>9s}" for m in names) + "  n")
    for r in rows:
        cells = " ".join(f"{'-' if r[m] is None else format(r[m], '.3f'):>9s}" for m in names)
        print(f"{r['system']:16s} {r['qtype']:5s} {cells}  {r['n_ndcg@10']}")
    print(f"→ {args.out}")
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

    se = sub.add_parser("search", help="프로필 질의로 슬라이드·초록·발표 검색 (bm25, bge-m3, RRF, 리랭커) → 실행 결과 TSV")
    se.add_argument("--profiles", type=Path, nargs="+", help="기본: eval/test_profile.json + eval/profiles/*.json")
    se.add_argument("--decks", type=Path, default=paths.DECKS_TSV)
    se.add_argument("--extracted", type=Path, default=paths.EXTRACTED_DIR)
    se.add_argument("--abstracts", type=Path, default=paths.ABSTRACT_DIR)
    se.add_argument("--cache", type=Path, default=paths.INDEX_DIR)
    se.add_argument("--queries", type=Path, default=paths.QUERIES_DIR, help="llm-queries가 만든 영어 질의")
    se.add_argument("--out", type=Path, default=paths.RETRIEVAL_RUNS, help="커밋 동의한 프로필의 결과 (커밋)")
    se.add_argument("--local-out", type=Path, default=paths.LOCAL_RUNS, help="커밋 동의 없는 프로필의 결과 (로컬)")
    se.add_argument("--context", choices=("none", "title"), default="none", help="슬라이드 텍스트 앞에 발표 제목을 붙일지")
    se.add_argument("--with-vlm", action="store_true", help="그림 설명(T3, vlm 명령 결과)을 검색 텍스트에 덧붙이는 변형")
    se.add_argument("--depth", type=int, default=50, help="질의마다 남길 슬라이드 수")
    se.add_argument("--rerank-n", type=int, default=30, help="리랭커로 다시 정렬할 rrf_all 상위 개수")
    se.add_argument("--no-rerank", action="store_true")
    se.add_argument("--max-length", type=int, default=1024)
    se.add_argument("--device", help="cpu | mps | cuda (기본: 자동)")
    se.set_defaults(func=cmd_search)

    po = sub.add_parser("pool", help="관련도 라벨 풀 (모든 실행의 상위 10개 합집합) + 프로필별 라벨링 HTML")
    po.add_argument("--runs", type=Path, nargs="+", help="기본: 커밋용 + 로컬용 실행 결과")
    po.add_argument("--profiles", type=Path, nargs="+")
    po.add_argument("--decks", type=Path, default=paths.DECKS_TSV)
    po.add_argument("--extracted", type=Path, default=paths.EXTRACTED_DIR)
    po.add_argument("--depth", type=int, default=10)
    po.add_argument("--seed", type=int, default=20261110)
    po.add_argument("--out", type=Path, default=paths.RELEVANCE_POOL)
    po.add_argument("--local-out", type=Path, default=paths.LOCAL_POOL)
    po.add_argument("--html-dir", type=Path, default=paths.REPORT_DIR)
    po.set_defaults(func=cmd_pool)

    sh = sub.add_parser("show", help="검색 결과를 제목과 함께 보기 (화면 출력만)")
    sh.add_argument("--profile", help="기본: 첫 프로필")
    sh.add_argument("--qtype", choices=("kw", "raw", "llm"), help="기본: 모든 질의 유형")
    sh.add_argument("--kind", choices=("slide", "talk", "abstract"), default="slide")
    sh.add_argument("--systems", nargs="+", help="기본: 7개 전부")
    sh.add_argument("--top", type=int, default=5)
    sh.add_argument("--runs", type=Path, nargs="+")
    sh.add_argument("--decks", type=Path, default=paths.DECKS_TSV)
    sh.add_argument("--extracted", type=Path, default=paths.EXTRACTED_DIR)
    sh.set_defaults(func=cmd_show)

    re_ = sub.add_parser("retrieval-eval", help="관련도 라벨 CSV로 nDCG@5·10, Recall@10, MRR@10")
    re_.add_argument("files", type=Path, nargs="+")
    re_.add_argument("--runs", type=Path, nargs="+", help="기본: 커밋용 + 로컬용 실행 결과")
    re_.add_argument("--out", type=Path, default=paths.RUNS_DIR / "retrieval_metrics.tsv")
    re_.set_defaults(func=cmd_retrieval_eval)

    from .cli_ai import (add_b2_parsers, add_compare_parser, add_demo_parser, add_eval_parsers, add_parsers,
                         add_stage3_parsers, add_worker_parser)

    add_parsers(sub)
    add_eval_parsers(sub)
    add_demo_parser(sub)
    add_stage3_parsers(sub)
    add_compare_parser(sub)
    add_b2_parsers(sub)
    add_worker_parser(sub)

    args = p.parse_args(argv)
    try:
        return args.func(args)
    except NotImplementedError as e:  # 공개 저장소에서 제외한 모듈 (생성·검증 로직)
        print(f"error: {e} — 이 명령은 공개 저장소에서 제외된 구현이 필요하다", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
