"""AI 단계 CLI: llm-queries · analyze · verify · vlm. (`python -m conflab <command>`)"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

from . import paths


def _profiles(given):
    from .profiles import load_profiles

    found = given or paths.default_profile_paths()
    if not found:
        print(f"no profiles in {paths.PROFILE_DIR} or {paths.TEST_PROFILE}", file=sys.stderr)
        return None
    return load_profiles(found)


def _client(args, decks, profiles):
    from .llm import GeminiClient, Gate

    return GeminiClient(Gate.from_sources(decks, profiles), args.llm_cache, args.llm_log, model=args.model,
                        offline=args.offline, min_interval=args.min_interval)


def _smoke_dirs(args, *names: str) -> None:
    """실험 모델이 아닌 모델로 돌리면 결과를 data.nosync/smoke/<model>/ 아래로 보낸다 (실험 결과와 섞지 않음)."""
    from .llm import GEMINI_MODEL

    if args.model == GEMINI_MODEL:
        return
    for name in names:
        current = getattr(args, name)
        if current.is_relative_to(paths.DATA_DIR) and "smoke" not in current.parts:
            setattr(args, name, paths.DATA_DIR / "smoke" / args.model / current.relative_to(paths.DATA_DIR))
    print(f"note: model {args.model} is not the experiment model {GEMINI_MODEL}; outputs go under data.nosync/smoke/{args.model}/")


def _decks_inputs(args, deck_ids: list[str]):
    from .analyze import DeckInput
    from .collect import load_decks
    from .extract import load_slides

    decks = {d.deck_id: d for d in load_decks(args.decks)}
    out = {}
    for deck_id in deck_ids:
        if deck_id not in decks:
            raise SystemExit(f"unknown deck {deck_id} (not in {args.decks})")
        slides = load_slides(args.extracted, [deck_id])
        if not slides:
            raise SystemExit(f"no extracted slides for {deck_id} (run extract)")
        ab = args.abstracts / f"{deck_id}.txt"
        out[deck_id] = DeckInput(deck_id, decks[deck_id].title, ab.read_text(encoding="utf-8").strip() if ab.exists() else "", slides)
    return decks, out


def cmd_llm_queries(args) -> int:
    from .collect import load_decks
    from .llm import LLMError, QuotaExceeded, text_part
    from .prompts import QUERY_SCHEMA, QUERY_SYSTEM, profile_block, prompt_sha

    profiles = _profiles(args.profiles)
    if profiles is None:
        return 2
    _smoke_dirs(args, "queries")
    client = _client(args, load_decks(args.decks), profiles)
    args.queries.mkdir(parents=True, exist_ok=True)
    failed = 0
    for p in profiles:
        pid = p["profile_id"]
        if (p.get("consent") or {}).get("llm") is not True:
            print(f"{pid}: skipped (no consent.llm)")
            continue
        try:
            res = client.generate(purpose="query", deck_ids=[], profile_ids=[pid], parts=[text_part(profile_block(p))],
                                  system=QUERY_SYSTEM, schema=QUERY_SCHEMA, max_output_tokens=4096, thinking_level="low")
        except QuotaExceeded as e:
            print(f"stopping: {e}", file=sys.stderr)
            return 3
        except LLMError as e:
            print(f"{pid}: FAILED {e}", file=sys.stderr)
            failed += 1
            continue
        out = {"llm": res.data["query"].strip(), "model": res.model, "model_version": res.model_version,
               "created_at": res.created_at, "prompt_sha": prompt_sha("query")}
        (args.queries / f"{pid}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"{pid}: {out['llm']}{' (cached)' if res.cached else ''}")
    return 1 if failed else 0


def _retrieve_in_deck(profile: dict, deck_ids: list[str], slides_all: list[dict], titles: dict, k: int, device, queries_dir):
    """덱마다 그 덱 슬라이드 안에서 rrf_all+rerank로 상위 k개 (질의: llm 있으면 llm, 없으면 raw)."""
    from .corpus import slide_units
    from .encoders import BgeM3, EmbeddingCache, Reranker
    from .profiles import attach_generated, build_queries
    from .retrieve import RERANK_SYSTEM, build_index, search

    queries = build_queries(attach_generated(profile, queries_dir))
    qtype = "llm" if "llm" in queries else "raw"
    q = queries[qtype]
    encoder = BgeM3(device=device)
    cache = EmbeddingCache(paths.INDEX_DIR / encoder.model_id.replace("/", "__"), encoder)
    reranker = Reranker(device=device)
    (qd,), (qs,) = encoder.encode([q])
    out = {}
    for deck_id in deck_ids:
        units = slide_units([s for s in slides_all if s["deck_id"] == deck_id], titles)
        index, _ = build_index(units, cache)
        ranked = search(index, q, qd, qs, depth=len(units), reranker=reranker.score, rerank_n=min(30, len(units)))[RERANK_SYSTEM]
        out[deck_id] = [uid for uid, _ in ranked[:k]]
    return qtype, out


def cmd_analyze(args) -> int:
    from .analyze import CONDITIONS, run_one
    from .report import result_path, save
    from .extract import load_slides
    from .llm import LLMError, QuotaExceeded

    profiles = _profiles(args.profiles)
    if profiles is None:
        return 2
    _smoke_dirs(args, "out", "queries")
    conditions = args.conditions or list(CONDITIONS)
    bad = [c for c in conditions if c not in CONDITIONS]
    if bad:
        print(f"unknown conditions {bad}; choose from {CONDITIONS}", file=sys.stderr)
        return 2
    failed = 0
    for p in profiles:
        pid = p["profile_id"]
        deck_ids = args.deck or p.get("decks") or []
        if not deck_ids:
            print(f"{pid}: no decks (set \"decks\" in the profile)", file=sys.stderr)
            continue
        if (p.get("consent") or {}).get("llm") is not True:
            print(f"{pid}: skipped (no consent.llm)")
            continue
        decks, inputs = _decks_inputs(args, deck_ids)
        client = _client(args, list(decks.values()), profiles)
        retrieved: dict[str, list[str]] = {d: [] for d in deck_ids}
        qtype = None
        if any(c in ("ours_a", "ours_b") for c in conditions):
            slides_all = load_slides(args.extracted, deck_ids)
            qtype, retrieved = _retrieve_in_deck(p, deck_ids, slides_all, {d: decks[d].title for d in deck_ids},
                                                 args.top_k, args.device, args.queries)
            print(f"{pid}: retrieval query = {qtype}")
        for deck_id in deck_ids:
            for cond in conditions:
                for k in range(args.samples):
                    path = result_path(args.out, pid, deck_id, cond, k)
                    if path.exists() and not args.force:
                        continue
                    try:
                        rec = run_one(client, cond, p, inputs[deck_id], retrieved[deck_id], k, args.thinking_level)
                    except QuotaExceeded as e:
                        print(f"stopping: {e}", file=sys.stderr)
                        return 3
                    except LLMError as e:
                        failed += 1
                        print(f"{pid} {deck_id} {cond} s{k}: FAILED {e}", file=sys.stderr)
                        continue
                    rec["retrieval_qtype"] = qtype if cond in ("ours_a", "ours_b") else None
                    save(rec, args.out)
                    n = len(rec["output"].get("facts", [])) if cond != "B0" else len(rec["output"]["free_text"])
                    print(f"{pid} {deck_id:22s} {cond:6s} s{k} {'facts=' if cond != 'B0' else 'chars='}{n}"
                          f"{' (cached)' if rec['cached'] else ''} tokens={rec['usage'].get('totalTokenCount')}")
    return 1 if failed else 0


def cmd_verify(args) -> int:
    from .analyze import STRUCTURED
    from .collect import load_decks
    from .extract import load_slides
    from .judge import available_judge
    from .llm import Gate
    from .report import load_results, save
    from .verify import MiniCheckFT5, status_counts, verify_record

    records = [r for r in load_results(args.analyses) if r["condition"] in STRUCTURED]
    if not records:
        print(f"no structured analyses in {args.analyses} (run analyze)", file=sys.stderr)
        return 2
    decks = load_decks(args.decks)
    titles = {d.deck_id: d.title for d in decks}
    profiles = _profiles(None) or []
    gate = Gate.from_sources(decks, profiles)
    judge, why = (None, "disabled (--no-judge)") if args.no_judge else available_judge(gate, args.llm_cache, args.llm_log)
    print(f"judge: {'Anthropic ' + judge.model if judge else 'none — ' + why}")
    consent = {p["profile_id"]: (p.get("consent") or {}) for p in profiles}
    scorer = MiniCheckFT5(device=args.device)
    print(f"scorer: {scorer.model_id} {scorer.revision[:12]} on {scorer.device}")
    by_id = {s["slide_id"]: s for s in load_slides(args.extracted, sorted({r['deck_id'] for r in records}))}
    failed = 0
    for rec in records:
        # 판정 모델은 동의 2번(consent.judge)을 한 프로필의 결과에만 쓴다. 아니면 MiniCheck만
        use_judge = judge if judge and consent.get(rec["profile_id"], {}).get("judge") is True else None
        try:
            out = verify_record(rec, by_id, titles.get(rec["deck_id"], ""), scorer, use_judge)
        except Exception as e:  # 한 건이 깨져도 나머지는 계속
            failed += 1
            print(f"{rec['profile_id']} {rec['deck_id']} {rec['condition']} s{rec['sample']}: FAILED {type(e).__name__}: {e}", file=sys.stderr)
            continue
        save(out, args.out)
        c = status_counts(out)
        print(f"{rec['profile_id']} {rec['deck_id']:22s} {rec['condition']:6s} s{rec['sample']} verified={c['verified']} "
              f"insufficient={c['insufficient']}{'' if use_judge or not judge else ' (no judge consent)'}")
    return 1 if failed else 0


def cmd_vlm(args) -> int:
    """그림 위주·글자 적은 슬라이드의 PNG를 Gemini로 설명 (T3). fact 근거로는 쓰지 않는다."""
    from .collect import load_decks
    from .extract import load_slides
    from .llm import LLMError, QuotaExceeded, image_part, text_part
    from .prompts import VLM_PROMPT, prompt_sha

    decks = load_decks(args.decks)
    client = _client(args, decks, [])
    want = set(args.flags)
    deck_ids = args.deck or sorted(d.deck_id for d in decks)
    total = failed = 0
    for deck_id in deck_ids:
        slides = load_slides(args.extracted, [deck_id])
        targets = [s for s in slides if s.get("image") and s.get("status") != "extraction_failed"
                   and (args.all or want.intersection(s.get("flags", [])) or s.get("status") == "low_text")]
        if not targets:
            continue
        from .llm import GEMINI_MODEL

        out_path = (args.extracted / deck_id / paths.VLM_FILE if args.model == GEMINI_MODEL
                    else paths.DATA_DIR / "smoke" / args.model / "vlm" / f"{deck_id}.jsonl")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        done = {}
        if out_path.exists():
            for line in out_path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    row = json.loads(line)
                    done[row["slide_id"]] = row
        for s in targets:
            if s["slide_id"] in done and not args.force:
                continue
            png = (args.extracted / deck_id / s["image"]).read_bytes()
            try:
                res = client.generate(purpose="vlm", deck_ids=[deck_id], profile_ids=[], parts=[image_part(png), text_part(VLM_PROMPT)],
                                      max_output_tokens=4096, thinking_level="low", temperature=0.0)
            except QuotaExceeded as e:
                print(f"stopping: {e} (new descriptions so far: {total})", file=sys.stderr)
                return 3
            except LLMError as e:
                failed += 1
                print(f"{s['slide_id']}: FAILED {e}", file=sys.stderr)
                continue
            done[s["slide_id"]] = {"slide_id": s["slide_id"], "text": res.text.strip(), "tier": "T3", "source": "vlm",
                                   "model": res.model, "model_version": res.model_version, "created_at": res.created_at,
                                   "prompt_sha": prompt_sha("vlm")}
            total += 1
            tmp = out_path.with_suffix(".tmp")
            tmp.write_text("".join(json.dumps(done[k], ensure_ascii=False) + "\n" for k in sorted(done)), encoding="utf-8")
            tmp.replace(out_path)
        print(f"{deck_id}: {len(done)} slides described")
    print(f"new descriptions: {total}, failed: {failed}")
    return 1 if failed else 0


def add_parsers(sub) -> None:
    from .llm import GEMINI_MODEL

    def llm_opts(p):
        p.add_argument("--decks", type=Path, default=paths.DECKS_TSV)
        p.add_argument("--llm-cache", type=Path, default=paths.LLM_CACHE)
        p.add_argument("--llm-log", type=Path, default=paths.LLM_LOG)
        p.add_argument("--offline", action="store_true", help="캐시에 없는 요청은 보내지 않음")
        p.add_argument("--min-interval", type=float, default=4.0, help="Gemini 요청 사이 최소 초")
        p.add_argument("--model", default=GEMINI_MODEL, help=f"기본 {GEMINI_MODEL} (실험 모델). 다른 모델은 smoke/ 아래에 저장")

    q = sub.add_parser("llm-queries", help="프로필 → LLM이 정리한 영어 검색 질의 (consent.llm 필요)")
    q.add_argument("--profiles", type=Path, nargs="+")
    q.add_argument("--queries", type=Path, default=paths.QUERIES_DIR)
    llm_opts(q)
    q.set_defaults(func=cmd_llm_queries)

    a = sub.add_parser("analyze", help="연구 연결 생성: B0·B1·ours_a·ours_b × k (Gemini)")
    a.add_argument("--profiles", type=Path, nargs="+")
    a.add_argument("--deck", nargs="+", help="기본: 프로필의 decks")
    a.add_argument("--conditions", nargs="+", help="기본: B0 B1 ours_a ours_b")
    a.add_argument("--samples", type=int, default=3, help="조건마다 생성 횟수 k (§10.1: 3)")
    a.add_argument("--top-k", type=int, default=8, help="ours_a에 넣을 슬라이드 수")
    a.add_argument("--thinking-level", choices=("low", "medium", "high"), help="기본: 모델 기본값")
    a.add_argument("--extracted", type=Path, default=paths.EXTRACTED_DIR)
    a.add_argument("--abstracts", type=Path, default=paths.ABSTRACT_DIR)
    a.add_argument("--queries", type=Path, default=paths.QUERIES_DIR)
    a.add_argument("--out", type=Path, default=paths.ANALYSES_DIR)
    a.add_argument("--device")
    a.add_argument("--force", action="store_true", help="이미 있는 결과도 다시 만듦 (캐시가 있으면 같은 결과)")
    llm_opts(a)
    a.set_defaults(func=cmd_analyze)

    v = sub.add_parser("verify", help="생성 결과 검증: 코드 검사 → MiniCheck → (있으면) Claude 판정")
    v.add_argument("--analyses", type=Path, default=paths.ANALYSES_DIR)
    v.add_argument("--out", type=Path, default=paths.VERIFIED_DIR)
    v.add_argument("--extracted", type=Path, default=paths.EXTRACTED_DIR)
    v.add_argument("--decks", type=Path, default=paths.DECKS_TSV)
    v.add_argument("--llm-cache", type=Path, default=paths.LLM_CACHE)
    v.add_argument("--llm-log", type=Path, default=paths.LLM_LOG)
    v.add_argument("--no-judge", action="store_true")
    v.add_argument("--device")
    v.set_defaults(func=cmd_verify)

    m = sub.add_parser("vlm", help="그림 위주 슬라이드 설명 (T3, Gemini 이미지 입력)")
    m.add_argument("--deck", nargs="+")
    m.add_argument("--flags", nargs="+", default=["image_heavy", "sparse_text", "no_text_layer"])
    m.add_argument("--all", action="store_true", help="모든 슬라이드")
    m.add_argument("--extracted", type=Path, default=paths.EXTRACTED_DIR)
    m.add_argument("--force", action="store_true")
    llm_opts(m)
    m.set_defaults(func=cmd_vlm)


# ---------- 평가·리포트 ----------

REAL_NOTE = "실제 공개 발표자료 · 실제 파이프라인 결과 (학회 자료는 로컬에만 보관, 짧은 인용만)"


def _all_records(args, verified_for: tuple[str, ...] = ("B1", "ours_a", "ours_b")) -> dict:
    """(profile, deck, condition, sample) → record. verified_for 조건은 검증본이 있으면 검증본, 나머지는 원본."""
    from .report import load_results

    recs = {}
    for r in load_results(args.analyses):
        recs[(r["profile_id"], r["deck_id"], r["condition"], r["sample"])] = r
    for r in load_results(args.verified):
        if r["condition"] in verified_for:
            recs[(r["profile_id"], r["deck_id"], r["condition"], r["sample"])] = r
    return recs


def _slides_titles(args, deck_ids):
    from .collect import load_decks
    from .extract import load_slides

    decks = load_decks(args.decks)
    by_id = {s["slide_id"]: s for s in load_slides(args.extracted, sorted(deck_ids))}
    return decks, {d.deck_id: d.title for d in decks}, by_id


def cmd_fact_pool(args) -> int:
    from .factlabel import build_fact_html, is_free_text, items_from_records, make_corruptions, write_items
    from .judge import available_judge
    from .llm import Gate
    from .verify import MiniCheckFT5, verify_record

    recs = _all_records(args)
    picked = [r for (p, d, c, s), r in recs.items() if s in args.samples]
    verified = [r for r in picked if r["condition"] in ("B1", "ours_a", "ours_b")]
    if any("verification" not in r for r in verified):
        print("some structured analyses are not verified yet (run verify first)", file=sys.stderr)
        return 2
    b0 = [r for r in picked if is_free_text(r["condition"])]  # 자유형 응답 (B0, B2_<제품> = b2-import)
    decks, titles, by_id = _slides_titles(args, {r["deck_id"] for r in picked})
    items = items_from_records(verified, b0, by_id)
    corrupt = make_corruptions(items, by_id, args.corrupt, args.seed)
    if corrupt:  # 망가뜨린 fact도 같은 검증기로 판정해 둔다 (검증기가 잡는지 보려고)
        scorer = MiniCheckFT5(device=args.device)
        judge, why = (None, "--no-judge") if args.no_judge else available_judge(Gate.from_sources(decks, _profiles(None) or []), args.llm_cache, args.llm_log)
        consent = {p["profile_id"]: (p.get("consent") or {}) for p in (_profiles(None) or [])}
        for c in corrupt:
            use_judge = judge if judge and consent.get(c["profile_id"], {}).get("judge") is True else None
            fake = {"deck_id": c["deck_id"], "profile_id": c["profile_id"], "provided_slide_ids": None,
                    "output": {"facts": [{"text": c["text"], "claim_en": c["claim_en"], "evidence": c["evidence"]}]}}
            c["verifier"] = verify_record(fake, by_id, titles.get(c["deck_id"], ""), scorer, use_judge)["output"]["facts"][0]["evidence_status"]
    all_items = items + corrupt
    write_items(args.items, all_items)
    out = build_fact_html(all_items, by_id, titles, args.extracted, args.html, args.set_name, args.seed)
    by = {}
    for it in all_items:
        by[it["condition"]] = by.get(it["condition"], 0) + 1
    print(f"{len(all_items)} items {by} → {args.items}\nHTML → {out}")
    return 0


def cmd_fact_eval(args) -> int:
    from .factlabel import fact_metrics, read_fact_labels, read_items, write_fact_metrics

    items = read_items(args.items)
    labels = read_fact_labels(args.files)
    adjudicated = read_fact_labels(args.adjudicated) if args.adjudicated else None
    known = {it["item_id"] for it in items}
    stray = [i for i in (adjudicated or {}) if i not in known]
    if stray:
        print(f"{len(stray)} adjudicated ids not in {args.items}", file=sys.stderr)
        return 2
    unknown = [i for i in labels if i not in {it["item_id"] for it in items}]
    if unknown:
        print(f"{len(unknown)} labeled ids not in {args.items} (wrong item file?)", file=sys.stderr)
        return 2
    rows, summary = fact_metrics(items, labels, adjudicated)
    if summary["unresolved_disagreements"]:
        print(f"note: {summary['unresolved_disagreements']} items have disagreeing labels and no adjudication "
              "(left out; discuss and pass the result with --adjudicated)", file=sys.stderr)

    def pct(m):
        return "-" if m.get("rate") is None else f"{m['rate']:.0%} [{m['lo']:.0%},{m['hi']:.0%}] n={m['n']}"

    for r in rows:
        print(f"{r['condition']:8s} claims={r['n_claims']:3d} support={pct(r['support_strict'])} "
              f"lenient={'-' if r['support_lenient']['rate'] is None else format(r['support_lenient']['rate'], '.0%')} "
              f"misattr={pct(r['misattributed'])} uncited={pct(r['uncited'])} cite_rec={pct(r['citation_recall'])} "
              f"cite_prec={pct(r['citation_precision'])} num={pct(r['numeric_match'])} "
              f"insufficient={pct(r['insufficient'])}")
    print(json.dumps(summary, ensure_ascii=False))
    write_fact_metrics(args.out, rows, summary)
    print(f"→ {args.out}")
    return 0


def cmd_prefs(args) -> int:
    from .prefs import build_prefs_html, make_pairs, write_map

    profiles = _profiles(args.profiles)
    if profiles is None:
        return 2
    recs = _all_records(args, verified_for=("ours_a", "ours_b"))  # B1은 검증 없음 조건 → 원본
    _, titles, _ = _slides_titles(args, {k[1] for k in recs})
    for p in profiles:
        pid = p["profile_id"]
        pairs = make_pairs(recs, pid, p.get("decks") or [], ours=args.ours, sample=args.sample, seed=args.seed)
        if not pairs:
            print(f"{pid}: no pairs (run analyze/verify)")
            continue
        html_out = build_prefs_html(p, pairs, titles, args.html_dir / f"prefs_{pid}.html")
        write_map(args.map_dir / f"prefs_map_{pid}.json", pairs)
        print(f"{pid}: {len(pairs)} pairs → {html_out} (map: {args.map_dir / f'prefs_map_{pid}.json'})")
    return 0


def cmd_prefs_eval(args) -> int:
    from .prefs import prefs_metrics

    mapping = {}
    for m in args.maps or sorted(args.map_dir.glob("prefs_map_*.json")):
        mapping.update(json.loads(Path(m).read_text(encoding="utf-8")))
    res = prefs_metrics(args.files, mapping)
    for base, v in res["vs"].items():
        wr = "-" if v["win_rate"] is None else f"{v['win_rate']:.0%} [{v['lo']:.0%},{v['hi']:.0%}]"
        print(f"ours vs {base}: wins {v['ours_wins']}/{v['decided']} (ties {v['ties']}) win rate {wr}")
    for cond, sc in res["scores"].items():
        print(f"  {cond:7s} " + " ".join(f"{k}={v}" for k, v in sc.items()))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"→ {args.out}")
    return 0


def cmd_report(args) -> int:
    from .report import build_analysis_report

    profiles = _profiles(args.profiles)
    if profiles is None:
        return 2
    recs = _all_records(args)
    _, titles, by_id = _slides_titles(args, {k[1] for k in recs})
    for p in profiles:
        mine = [r for k, r in recs.items() if k[0] == p["profile_id"]]
        if not mine:
            continue
        out = build_analysis_report(p, mine, by_id, titles, args.extracted, args.html_dir / f"analysis_{p['profile_id']}.html", REAL_NOTE)
        print(f"{p['profile_id']}: {len(mine)} results → {out}")
    return 0


def cmd_worked_example(args) -> int:
    from .report import build_worked_example, pick_fact
    from .retrieve import read_runs

    profiles = {p["profile_id"]: p for p in (_profiles(args.profiles) or [])}
    if args.profile not in profiles:
        print(f"unknown profile {args.profile}", file=sys.stderr)
        return 2
    recs = _all_records(args)
    rec = recs.get((args.profile, args.deck, args.condition, args.sample))
    if rec is None:
        print(f"no result for {args.profile} {args.deck} {args.condition} s{args.sample}", file=sys.stderr)
        return 2
    picked = pick_fact(rec, args.fact)
    if picked is None:
        print("no facts in this result", file=sys.stderr)
        return 2
    i, fact = picked
    _, titles, by_id = _slides_titles(args, {args.deck})
    runs = read_runs(paths.RETRIEVAL_RUNS, paths.LOCAL_RUNS)
    cpath = paths.DATA_DIR / "worked_example" / f"{args.profile}_{args.deck}.md"
    comment = cpath.read_text(encoding="utf-8") if cpath.exists() else None
    out = build_worked_example(profiles[args.profile], rec, i, by_id, titles, runs, args.extracted, comment,
                               args.html_dir / f"worked_example_{args.profile}_{args.deck}.html", REAL_NOTE)
    print(f"fact {i} ({fact.get('evidence_status')}) → {out}")
    return 0


BURDEN_COLUMNS = ["profile_id", "condition", "phase", "actions", "chars_typed", "turns", "seconds"]
# chatbot = 범용 챗봇에 맥락 직접 입력 (§10 조건 A), conflab = Conference Lab, b2_<제품> = B2 고정 스크립트 (b2-kit protocol.md)
BURDEN_CONDITIONS = ("chatbot", "conflab", "b2_notebooklm", "b2_chatgpt")
BURDEN_PHASES = ("first", "nth")


def cmd_burden(args) -> int:
    """재입력 부담 walkthrough 기록 집계 (§10.1). --template이면 빈 기록 파일을 만든다."""
    import csv

    if args.template:
        if args.file.exists():
            print(f"{args.file} exists", file=sys.stderr)
            return 2
        args.file.parent.mkdir(parents=True, exist_ok=True)
        args.file.write_text("\t".join(BURDEN_COLUMNS) + "\n", encoding="utf-8")
        print(f"template → {args.file} (phase = {' | '.join(BURDEN_PHASES)}; condition = {' | '.join(BURDEN_CONDITIONS)})")
        return 0
    with open(args.file, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    bad = [r for r in rows if r["condition"] not in BURDEN_CONDITIONS or r["phase"] not in BURDEN_PHASES]
    if bad:
        print(f"{args.file}: unknown condition/phase in {len(bad)} row(s), e.g. {bad[0]['condition']!r}/{bad[0]['phase']!r} "
              f"(condition = {' | '.join(BURDEN_CONDITIONS)}; phase = {' | '.join(BURDEN_PHASES)})", file=sys.stderr)
        return 2
    groups: dict[tuple[str, str], list[dict]] = {}
    for r in rows:
        groups.setdefault((r["condition"], r["phase"]), []).append(r)
    print(f"{'condition':14s} {'phase':6s} {'n':>3s} " + " ".join(f"{c:>12s}" for c in BURDEN_COLUMNS[3:]))
    for (cond, phase), rs in sorted(groups.items()):
        means = [sum(float(r[c]) for r in rs) / len(rs) for c in BURDEN_COLUMNS[3:]]
        print(f"{cond:14s} {phase:6s} {len(rs):3d} " + " ".join(f"{m:12.1f}" for m in means))
    return 0


def add_eval_parsers(sub) -> None:
    def common(p):
        p.add_argument("--analyses", type=Path, default=paths.ANALYSES_DIR)
        p.add_argument("--verified", type=Path, default=paths.VERIFIED_DIR)
        p.add_argument("--extracted", type=Path, default=paths.EXTRACTED_DIR)
        p.add_argument("--decks", type=Path, default=paths.DECKS_TSV)

    labels_local = paths.DATA_DIR / "labels"
    fp = sub.add_parser("fact-pool", help="사실 근거 라벨 묶음 (B0·B1·ours fact + 망가뜨린 fact) + 블라인드 HTML")
    common(fp)
    fp.add_argument("--samples", type=int, nargs="+", default=[0], help="평가할 표본 번호 (미리 정함, 기본 s0)")
    fp.add_argument("--corrupt", type=int, default=40, help="망가뜨린 fact 수 (30–50)")
    fp.add_argument("--seed", type=int, default=20261110)
    fp.add_argument("--set-name", default="all")
    fp.add_argument("--items", type=Path, default=labels_local / "fact_items.jsonl")
    fp.add_argument("--html", type=Path, default=paths.REPORT_DIR / "facts_all.html")
    fp.add_argument("--llm-cache", type=Path, default=paths.LLM_CACHE)
    fp.add_argument("--llm-log", type=Path, default=paths.LLM_LOG)
    fp.add_argument("--no-judge", action="store_true")
    fp.add_argument("--device")
    fp.set_defaults(func=cmd_fact_pool)

    fe = sub.add_parser("fact-eval", help="사실 근거 라벨 CSV → 지지율·오귀속·인용 정밀도 등 (Wilson 95%%) + 검증기 정확도 + κ")
    fe.add_argument("files", type=Path, nargs="+")
    fe.add_argument("--items", type=Path, default=labels_local / "fact_items.jsonl")
    fe.add_argument("--adjudicated", type=Path, nargs="+", help="불일치를 토론으로 확정한 라벨 CSV (κ에는 쓰지 않음)")
    fe.add_argument("--out", type=Path, default=paths.RUNS_DIR / "fact_metrics.tsv")
    fe.set_defaults(func=cmd_fact_eval)

    pr = sub.add_parser("prefs", help="프로필 주인용 블라인드 비교 HTML (ours vs B1·B0)")
    common(pr)
    pr.add_argument("--profiles", type=Path, nargs="+")
    pr.add_argument("--ours", default="ours_b", choices=("ours_a", "ours_b"))
    pr.add_argument("--sample", type=int, default=0)
    pr.add_argument("--seed", type=int, default=20261110)
    pr.add_argument("--html-dir", type=Path, default=paths.REPORT_DIR)
    pr.add_argument("--map-dir", type=Path, default=labels_local)
    pr.set_defaults(func=cmd_prefs)

    pe = sub.add_parser("prefs-eval", help="비교 평가 CSV → ours 승률 (Wilson 95%%) + 평균 점수")
    pe.add_argument("files", type=Path, nargs="+")
    pe.add_argument("--maps", type=Path, nargs="+")
    pe.add_argument("--map-dir", type=Path, default=labels_local)
    pe.add_argument("--out", type=Path, default=paths.RUNS_DIR / "prefs_metrics.json")
    pe.set_defaults(func=cmd_prefs_eval)

    rp = sub.add_parser("report", help="프로필별 결과 리포트 HTML (조건별, 근거 상태·근거 슬라이드)")
    common(rp)
    rp.add_argument("--profiles", type=Path, nargs="+")
    rp.add_argument("--html-dir", type=Path, default=paths.REPORT_DIR)
    rp.set_defaults(func=cmd_report)

    we = sub.add_parser("worked-example", help="슬라이드 한 장을 끝까지 따라가는 HTML (중간보고 R3)")
    common(we)
    we.add_argument("--profiles", type=Path, nargs="+")
    we.add_argument("--profile", default="p00")
    we.add_argument("--deck", default="cacheslide-fast26")
    we.add_argument("--condition", default="ours_b", choices=("B1", "ours_a", "ours_b"))
    we.add_argument("--sample", type=int, default=0)
    we.add_argument("--fact", type=int, help="fact 번호 (기본: 처음으로 근거 확인된 것)")
    we.add_argument("--html-dir", type=Path, default=paths.REPORT_DIR)
    we.set_defaults(func=cmd_worked_example)

    bu = sub.add_parser("burden", help="재입력 부담 walkthrough 기록 집계 (--template으로 빈 파일)")
    bu.add_argument("--file", type=Path, default=paths.EVAL_DIR / "labels" / "burden.tsv")
    bu.add_argument("--template", action="store_true")
    bu.set_defaults(func=cmd_burden)


def build_demo_pack(profile: dict | None, record: dict | None, deck, slides: list[dict], abstract: str, manifest_rec: dict | None,
                    extracted: Path, label: str) -> dict:
    """백엔드(conflab_api.real_demo)가 읽는 데모 묶음. 페이지 번호 기준."""
    page_of = {s["slide_id"]: s["index"] for s in slides}
    pack_slides = []
    for s in sorted(slides, key=lambda x: x["index"]):
        fields = s.get("fields") or {}
        parts = [{"source": n, "text": fields[n]["text"]} for n in ("text_layer", "pptx", "notes", "ocr")
                 if n in fields and (fields[n].get("text") or "").strip()]
        pack_slides.append({"page_no": s["index"], "extraction_failed": s.get("status") == "extraction_failed",
                            "image_path": str((extracted / s["deck_id"] / s["image"]).resolve()) if s.get("image") else None,
                            "parts": parts})
    slides_info = (manifest_rec or {}).get("slides", {})
    pack = {
        "label": label,
        "talk": {"title": deck.title, "subtitle": f"{deck.venue} '{str(deck.year)[-2:]} 공개 발표", "abstract": abstract,
                 "speaker_name": deck.speaker_name or f"{deck.venue} '{str(deck.year)[-2:]} 발표", "source_url": deck.slides_url,
                 "sha256": slides_info.get("sha256") or "0" * 64},
        "slides": pack_slides,
        "ai_processing": deck.ai_processing,
    }
    if record is None:
        return pack
    out = record["output"]
    items = []
    for f in out.get("facts", []):
        items.append({"kind": "fact", "text": f["text"], "evidence_status": f.get("evidence_status", "insufficient"),
                      "evidence": [{"page_no": page_of[e["slide_id"]], "quote": e["quote"]}
                                   for e in f.get("evidence", []) if e.get("slide_id") in page_of]})
    for key, kind in (("ideas", "idea"), ("conditions", "condition"), ("follow_ups", "follow_up")):
        for x in out.get(key, []):
            items.append({"kind": kind, "text": x["text"], "pages": [page_of[s] for s in x.get("slide_ids", []) if s in page_of]})
    pack["analysis"] = {
        "model_id": record["model"], "model_version": record.get("model_version"), "created_at": record["created_at"],
        "prompt_sha": record["prompt_sha"], "condition": record["condition"], "sample": record["sample"],
        "gen_mode": "a" if record["condition"] == "ours_a" else "b", "profile_id": profile["profile_id"],
        "profile": {k: profile[k] for k in ("topic", "problem", "keywords")},
        "verification": record.get("verification"), "items": items,
    }
    return pack


def cmd_export_demo(args) -> int:
    from .collect import load_decks, load_manifest
    from .extract import load_slides

    decks = {d.deck_id: d for d in load_decks(args.decks)}
    deck = decks[args.deck]
    manifest = load_manifest(args.manifest).get(args.deck)
    slides = load_slides(args.extracted, [args.deck])
    if args.slides_only or args.without_analysis:
        source = (manifest or {}).get("slides", {})
        metadata_path = args.extracted / args.deck / "deck.json"
        meta = json.loads(metadata_path.read_text(encoding="utf-8")) if metadata_path.exists() else {}
        digest = source.get("sha256")
        if (source.get("status") != "ok" or source.get("url") != deck.slides_url or not digest or not slides
                or meta.get("sources", {}).get(f"{args.deck}.pdf") != digest or meta.get("slides") != len(slides)):
            print(f"{args.deck}: collect and extract the registered slides first", file=sys.stderr)
            return 2
        abstract = ""
        if args.without_analysis and deck.abstract_url:
            info = manifest.get("abstract", {})
            path = args.abstracts / f"{args.deck}.txt"
            abstract = path.read_text(encoding="utf-8").strip() if path.exists() else ""
            if (not abstract or info.get("status") != "ok" or info.get("url") != deck.abstract_url
                    or info.get("sha256") != hashlib.sha256(abstract.encode("utf-8")).hexdigest()):
                print(f"{args.deck}: collect the matching abstract first", file=sys.stderr)
                return 2
        pack = build_demo_pack(None, None, deck, slides, abstract, manifest, args.extracted, "실제 공개 발표자료")
        _write_demo_pack(args.out, pack)
        print(f"pack: {deck.title} · {len(slides)} slides → {args.out}")
        return 0

    profiles = {p["profile_id"]: p for p in (_profiles(args.profiles) or [])}
    if args.profile not in profiles:
        print(f"unknown profile {args.profile}", file=sys.stderr)
        return 2
    recs = _all_records(args)
    rec = recs.get((args.profile, args.deck, args.condition, args.sample))
    if rec is None or "verification" not in rec:
        print(f"no verified result for {args.profile} {args.deck} {args.condition} s{args.sample} (run analyze + verify)", file=sys.stderr)
        return 2
    if deck.ai_processing != "allowed":
        print(f"{args.deck}: ai_processing is not allowed", file=sys.stderr)
        return 2
    ab = args.abstracts / f"{args.deck}.txt"
    pack = build_demo_pack(profiles[args.profile], rec, deck, slides,
                           ab.read_text(encoding="utf-8").strip() if ab.exists() else "", manifest,
                           args.extracted, REAL_NOTE.split(" (")[0])
    summary_path = args.summaries / f"{args.deck}.json"
    if summary_path.exists():  # 자료 기반 요약 (summarize 결과)이 있으면 함께
        sm = json.loads(summary_path.read_text(encoding="utf-8"))
        page_of = {s["slide_id"]: s["index"] for s in slides}
        pack["analysis"]["summary"] = {
            "note": sm["note"], "model_id": sm["model"], "created_at": sm["created_at"],
            "sentences": [{"text": x["text"], "evidence_status": x["evidence_status"],
                           "pages": [page_of[e["slide_id"]] for e in x["evidence"] if e["slide_id"] in page_of]}
                          for x in sm["sentences"]]}
    _write_demo_pack(args.out, pack)
    n_f = sum(1 for i in pack["analysis"]["items"] if i["kind"] == "fact")
    print(f"pack: {deck.title} · {len(pack['slides'])} slides · {n_f} facts · model {rec['model']} → {args.out}")
    print("next: cd ../backend && UV_PROJECT_ENVIRONMENT=.venv.nosync uv run python -m conflab_api.real_demo data.nosync/conflab.db "
          f"{args.out}")
    return 0


def _write_demo_pack(path: Path, pack: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(pack, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def add_demo_parser(sub) -> None:
    ex = sub.add_parser("export-demo", help="실제 공개 발표 1건 + 검증된 결과 → 백엔드 데모 묶음 (backend/data.nosync)")
    ex.add_argument("--profiles", type=Path, nargs="+")
    ex.add_argument("--profile", default="p00")
    ex.add_argument("--deck", default="cacheslide-fast26")
    ex.add_argument("--condition", default="ours_b", choices=("ours_a", "ours_b"))
    ex.add_argument("--sample", type=int, default=0)
    ex.add_argument("--analyses", type=Path, default=paths.ANALYSES_DIR)
    ex.add_argument("--verified", type=Path, default=paths.VERIFIED_DIR)
    ex.add_argument("--extracted", type=Path, default=paths.EXTRACTED_DIR)
    ex.add_argument("--decks", type=Path, default=paths.DECKS_TSV)
    ex.add_argument("--manifest", type=Path, default=paths.MANIFEST)
    ex.add_argument("--abstracts", type=Path, default=paths.ABSTRACT_DIR)
    modes = ex.add_mutually_exclusive_group()
    modes.add_argument("--slides-only", action="store_true", help="분석·초록 없이 발표 슬라이드만 묶기")
    modes.add_argument("--without-analysis", action="store_true", help="분석 없이 발표 슬라이드와 수집한 초록을 묶기")
    ex.add_argument("--summaries", type=Path, default=paths.ANALYSES_DIR.parent / "summaries")
    ex.add_argument("--out", type=Path, default=paths.LAB_DIR / "backend" / "data.nosync" / "real_demo_pack.json")
    ex.set_defaults(func=cmd_export_demo)


def cmd_summarize(args) -> int:
    from .extract import load_slides
    from .llm import LLMError, QuotaExceeded
    from .stage3 import summarize

    _smoke_dirs(args, "out")
    deck_ids = args.deck or sorted({d for p in (_profiles(None) or []) for d in p.get("decks", [])})
    decks, inputs = _decks_inputs(args, deck_ids)
    client = _client(args, list(decks.values()), [])
    by_id = {s["slide_id"]: s for s in load_slides(args.extracted, deck_ids)}
    args.out.mkdir(parents=True, exist_ok=True)
    failed = 0
    for deck_id in deck_ids:
        try:
            out = summarize(client, inputs[deck_id], by_id)
        except QuotaExceeded as e:
            print(f"stopping: {e}", file=sys.stderr)
            return 3
        except LLMError as e:
            failed += 1
            print(f"{deck_id}: FAILED {e}", file=sys.stderr)
            continue
        (args.out / f"{deck_id}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        ok = sum(1 for s in out["sentences"] if s["evidence_status"] == "verified")
        print(f"{deck_id}: {len(out['sentences'])} sentences, {ok} with checked quotes")
    return 1 if failed else 0


def cmd_recommend(args) -> int:
    from .extract import load_slides
    from .llm import LLMError, QuotaExceeded
    from .retrieve import RERANK_SYSTEM, read_runs
    from .stage3 import recommend

    _smoke_dirs(args, "out")
    profiles = _profiles(args.profiles)
    if profiles is None:
        return 2
    runs = read_runs(paths.RETRIEVAL_RUNS, paths.LOCAL_RUNS)
    args.out.mkdir(parents=True, exist_ok=True)
    failed = 0
    for p in profiles:
        pid = p["profile_id"]
        if (p.get("consent") or {}).get("llm") is not True:
            print(f"{pid}: skipped (no consent.llm)")
            continue
        qtype = next((q for q in ("llm", "raw", "kw") if ("talk", RERANK_SYSTEM, q, pid) in runs), None)
        if qtype is None:
            print(f"{pid}: no talk ranking (run search)", file=sys.stderr)
            continue
        order = [d for d, _ in runs[("talk", RERANK_SYSTEM, qtype, pid)]][: args.top]
        top_slides: dict[str, list[str]] = {}
        for uid, _ in runs.get(("slide", RERANK_SYSTEM, qtype, pid), []):
            top_slides.setdefault(uid.split("/")[0], []).append(uid)
        decks, inputs = _decks_inputs(args, order)
        client = _client(args, list(decks.values()), profiles)
        by_id = {s["slide_id"]: s for s in load_slides(args.extracted, order)}
        try:
            out = recommend(client, p, order, inputs, top_slides, by_id, n=args.top)
        except QuotaExceeded as e:
            print(f"stopping: {e}", file=sys.stderr)
            return 3
        except LLMError as e:
            failed += 1
            print(f"{pid}: FAILED {e}", file=sys.stderr)
            continue
        out.update(query_type=qtype, system=RERANK_SYSTEM)
        (args.out / f"{pid}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        for it in out["items"]:
            print(f"{pid} #{it['rank']} {it['deck_id']:24s} {it['reason'][:70]}")
    return 1 if failed else 0


def add_stage3_parsers(sub) -> None:
    from .llm import GEMINI_MODEL

    def llm_opts(p):
        p.add_argument("--decks", type=Path, default=paths.DECKS_TSV)
        p.add_argument("--extracted", type=Path, default=paths.EXTRACTED_DIR)
        p.add_argument("--abstracts", type=Path, default=paths.ABSTRACT_DIR)
        p.add_argument("--llm-cache", type=Path, default=paths.LLM_CACHE)
        p.add_argument("--llm-log", type=Path, default=paths.LLM_LOG)
        p.add_argument("--offline", action="store_true")
        p.add_argument("--min-interval", type=float, default=4.0)
        p.add_argument("--model", default=GEMINI_MODEL)
        p.add_argument("--queries", type=Path, default=paths.QUERIES_DIR)

    sm = sub.add_parser("summarize", help="자료 기반 요약 (슬라이드·초록만, 문장마다 근거 슬라이드, 인용 코드 검사)")
    sm.add_argument("--deck", nargs="+", help="기본: 프로필들의 decks")
    sm.add_argument("--out", type=Path, default=paths.ANALYSES_DIR.parent / "summaries")
    llm_opts(sm)
    sm.set_defaults(func=cmd_summarize)

    rc = sub.add_parser("recommend", help="발표 추천 상위 N개 + 추천 이유 한 문장 (검색의 발표 순위 사용)")
    rc.add_argument("--profiles", type=Path, nargs="+")
    rc.add_argument("--top", type=int, default=5)
    rc.add_argument("--out", type=Path, default=paths.ANALYSES_DIR.parent / "recommendations")
    llm_opts(rc)
    rc.set_defaults(func=cmd_recommend)


def cmd_extract_compare(args) -> int:
    from .compare_extract import (compare_deck, docling_pages, merge_summaries, read_summary, summarize_rows,
                                  transcript_recall, write_summary)
    from .extract import load_slides

    engines = {"docling": docling_pages, "docling-noocr": lambda pdf: docling_pages(pdf, ocr=False)}
    extractor = engines[args.engine]
    deck_ids = args.deck or sorted(p.stem for p in args.raw.glob("*.pdf"))
    out_dir = args.out_dir / args.engine
    out_dir.mkdir(parents=True, exist_ok=True)
    summaries, all_rows = [], {}
    for deck_id in deck_ids:
        slides = load_slides(args.extracted, [deck_id])
        pdf = args.raw / f"{deck_id}.pdf"
        if not slides or not pdf.exists():
            print(f"{deck_id}: skipped (no pdf or no extraction)")
            continue
        try:
            rows, seconds = compare_deck(deck_id, pdf, slides, extractor)
        except Exception as e:  # 한 덱이 실패해도 계속
            print(f"{deck_id}: FAILED {type(e).__name__}: {e}", file=sys.stderr)
            continue
        with open(out_dir / f"{deck_id}.jsonl", "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        sm = summarize_rows(deck_id, rows, seconds)
        summaries.append(sm)
        all_rows.update({r["slide_id"]: r for r in rows})
        print(f"{deck_id:24s} {sm['slides']:3d} slides {sm['seconds']:6.1f}s  words ours={sm['ours_words']:.1f} "
              f"{args.engine}={sm['other_words']:.1f}  ours∈{args.engine}={sm['ours_in_other'] or 0:.2f} "
              f"{args.engine}∈ours={sm['other_in_ours'] or 0:.2f}")
    if summaries:
        target = args.summary or paths.RUNS_DIR / f"extract_compare_{args.engine}.tsv"
        merged = merge_summaries(read_summary(target), summaries)
        write_summary(target, args.engine, merged)
        print(f"→ {target} ({len(summaries)} decks updated, {len(merged)} total)")
    if args.transcripts:
        by_id = {s["slide_id"]: s for s in load_slides(args.extracted)}
        tr = transcript_recall(args.transcripts, all_rows, by_id)
        print(f"word recall vs human transcripts (n={tr['n']}): ours={tr['ours']} {args.engine}={tr['other']}")
    return 0 if summaries else 1


def add_compare_parser(sub) -> None:
    c = sub.add_parser("extract-compare", help="추출 비교: 우리(PyMuPDF+OCR) vs Docling, 슬라이드별 단어 겹침·시간 (+ 전사 재현율)")
    c.add_argument("--engine", choices=("docling", "docling-noocr"), default="docling-noocr",
                   help="docling-noocr: 레이아웃·읽기 순서만 (빠름). docling: 이미지 영역 OCR까지 (느림: 27장에 약 86분)")
    c.add_argument("--deck", nargs="+")
    c.add_argument("--raw", type=Path, default=paths.RAW_DIR)
    c.add_argument("--extracted", type=Path, default=paths.EXTRACTED_DIR)
    c.add_argument("--out-dir", type=Path, default=paths.DATA_DIR / "compare")
    c.add_argument("--summary", type=Path, help="집계 파일 (기본 eval/runs/extract_compare_<engine>.tsv). 같은 파일의 다른 덱 결과는 남긴다")
    c.add_argument("--transcripts", type=Path, help="손 전사 JSONL (review 페이지에서 내보낸 것)")
    c.set_defaults(func=cmd_extract_compare)


B2_PROTOCOL = """# B2 고정 스크립트 — {product} ({profile} · {deck})

목적: 범용 제품을 실제 사용자처럼 쓸 때의 결과와 재입력 부담 (AGENTS §10.1 B2). 모델·숨은 프롬프트가 달라 원인은 특정할 수 없다.

주의: 이 절차는 프로필과 발표자료를 {product}(외부 서비스)에 올린다. 공개 슬라이드만, 팀 계정으로, 프로필 주인이 동의 1번·5번에 "예"라고 한 경우에만 한다 (b2-kit이 확인함).

1. 타이머를 켠다. 아래 2–6단계에서 한 행동(클릭·업로드·붙여 넣기·전송) 수와 직접 친 글자 수를 센다.
2. {product}에서 새 노트북/프로젝트를 만든다.
3. 자료로 `{pdf}`를 올린다 (PDF 그대로).
4. `prompt.txt` 내용을 그대로 붙여 넣어 보낸다. 고치지 않는다.
5. 답을 받으면 추가 질문 없이 끝낸다 (턴 수 1). 답 전체를 `answer.md`에 그대로 붙여 넣는다.
6. 타이머를 멈춘다. `{burden}`에 한 줄을 적는다:
   `{profile}	b2_{product_key}	first	<행동 수>	<직접 친 글자 수>	1	<초>`
   (같은 제품으로 두 번째 발표를 할 때는 phase를 nth로)
7. `python -m conflab b2-import --profile {profile} --deck {deck_id} --product {product_key}`로 결과를 들여온다.
"""


def cmd_b2_kit(args) -> int:
    from .llm import Gate, GateDenied
    from .prompts import B0_REQUEST, profile_block, talk_block

    profiles = {p["profile_id"]: p for p in (_profiles(args.profiles) or [])}
    if args.profile not in profiles:
        print(f"unknown profile {args.profile}", file=sys.stderr)
        return 2
    p = profiles[args.profile]
    decks, inputs = _decks_inputs(args, args.deck or p.get("decks") or [])
    # 외부 제품에 프로필과 PDF를 올리는 절차라 LLM 호출과 같은 게이트를 거친다 (동의 1번 + 5번, 덱 AI 허용)
    try:
        Gate.from_sources(list(decks.values()), [p]).check_b2(list(inputs), args.profile)
    except GateDenied as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    names = {"notebooklm": "NotebookLM", "chatgpt": "ChatGPT Projects"}
    burden = (paths.EVAL_DIR / "labels" / "burden.tsv").resolve()
    for deck_id, d in inputs.items():
        out = args.out / f"{args.profile}_{deck_id}_{args.product}"
        out.mkdir(parents=True, exist_ok=True)
        # B0와 같은 요청 (자료는 제품에 PDF로 올리므로 프롬프트에는 프로필과 요청만)
        (out / "prompt.txt").write_text(f"{profile_block(p)}\n\n{talk_block(d.title, '(올린 자료 참고)')}\n\n{B0_REQUEST}\n", encoding="utf-8")
        pdf = (paths.RAW_DIR / f"{deck_id}.pdf").resolve()
        (out / "protocol.md").write_text(B2_PROTOCOL.format(product=names[args.product], product_key=args.product, profile=args.profile,
                                                            deck=d.title, deck_id=deck_id, pdf=pdf, burden=burden), encoding="utf-8")
        if not (out / "answer.md").exists():
            (out / "answer.md").write_text("", encoding="utf-8")
        print(f"{deck_id}: kit → {out}")
    return 0


def cmd_b2_import(args) -> int:
    import datetime

    from .collect import load_decks
    from .report import result_path, save

    if args.deck not in {d.deck_id for d in load_decks(args.decks)}:
        print(f"unknown deck {args.deck} (not in {args.decks})", file=sys.stderr)
        return 2
    kit = args.kits / f"{args.profile}_{args.deck}_{args.product}"
    if not kit.is_dir():
        print(f"no kit at {kit} (run b2-kit --product {args.product} first)", file=sys.stderr)
        return 2
    answer = (kit / "answer.md").read_text(encoding="utf-8").strip() if (kit / "answer.md").exists() else ""
    if not answer:
        print(f"{kit / 'answer.md'} is empty (paste the product's answer first)", file=sys.stderr)
        return 2
    condition = f"B2_{args.product}"  # 제품마다 다른 조건 (NotebookLM과 ChatGPT 결과가 서로 덮어쓰지 않게)
    target = result_path(args.analyses, args.profile, args.deck, condition, args.sample)
    if target.exists() and not args.force:
        print(f"{target} exists (already imported); pass --force to replace it", file=sys.stderr)
        return 2
    rec = {"profile_id": args.profile, "deck_id": args.deck, "condition": condition, "sample": args.sample, "retrieved": [],
           "provided_slide_ids": [], "output": {"free_text": answer}, "model": f"product:{args.product}", "model_version": None,
           "params": {"product": args.product}, "usage": {}, "finish_reason": None,
           "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
           "request_hash": "", "prompt_sha": "b2-fixed-script", "cached": False}
    path = save(rec, args.analyses)
    print(f"B2 answer ({len(answer)} chars) → {path}")
    return 0


def add_b2_parsers(sub) -> None:
    k = sub.add_parser("b2-kit", help="B2(NotebookLM·ChatGPT Projects) 고정 스크립트 키트: 업로드 자료·요청문·절차·기록 칸")
    k.add_argument("--profiles", type=Path, nargs="+")
    k.add_argument("--profile", default="p00")
    k.add_argument("--deck", nargs="+")
    k.add_argument("--product", choices=("notebooklm", "chatgpt"), default="notebooklm")
    k.add_argument("--decks", type=Path, default=paths.DECKS_TSV)
    k.add_argument("--extracted", type=Path, default=paths.EXTRACTED_DIR)
    k.add_argument("--abstracts", type=Path, default=paths.ABSTRACT_DIR)
    k.add_argument("--out", type=Path, default=paths.DATA_DIR / "b2")
    k.set_defaults(func=cmd_b2_kit)
    i = sub.add_parser("b2-import", help="B2 답(answer.md)을 조건 B2 결과로 들여오기 (사실 근거 라벨에 포함)")
    i.add_argument("--profile", default="p00")
    i.add_argument("--deck", required=True)
    i.add_argument("--product", choices=("notebooklm", "chatgpt"), default="notebooklm")
    i.add_argument("--sample", type=int, default=0)
    i.add_argument("--force", action="store_true", help="이미 들여온 결과를 바꾼다")
    i.add_argument("--decks", type=Path, default=paths.DECKS_TSV)
    i.add_argument("--kits", type=Path, default=paths.DATA_DIR / "b2")
    i.add_argument("--analyses", type=Path, default=paths.ANALYSES_DIR)
    i.set_defaults(func=cmd_b2_import)


# ---------- 웹 실시간 작업자 ----------

def cmd_worker(args) -> int:
    import logging

    from .live import LexicalRetriever, NeuralRetriever, Worker, serve
    from .llm import GEMINI_MODEL

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if not args.db.exists():
        print(f"{args.db} not found (create it with: cd ../backend && uv run python -m conflab_db.seed {args.db})", file=sys.stderr)
        return 2
    if args.model != GEMINI_MODEL:
        print(f"note: model {args.model} is not the experiment model {GEMINI_MODEL}")
    retriever = LexicalRetriever() if args.lexical else NeuralRetriever(device=args.device)
    scorer_box: list = []

    def scorer():
        if args.no_minicheck:
            return None
        if not scorer_box:
            from .verify import MiniCheckFT5
            scorer_box.append(MiniCheckFT5(device=args.device))
        return scorer_box[0]

    def warm():
        if not args.lexical:
            retriever.warm()
        s = scorer()
        if s is not None:
            s.score(["warm up"], ["warm"])
        print("models loaded")

    worker = Worker(args.db, retriever=retriever, scorer=scorer, cache_dir=args.llm_cache, log_path=args.llm_log,
                    model=args.model, gen_mode=args.gen_mode, top_k=args.top_k, min_interval=args.min_interval)
    print(f"worker {worker.name} · db {args.db} · gen_mode {args.gen_mode} · "
          f"{'BM25' if args.lexical else 'rrf_all+rerank'} · {'no MiniCheck' if args.no_minicheck else 'MiniCheck'}")
    done = serve(worker, poll=args.poll, once=args.once, warm=None if args.no_warm else warm)
    print(f"processed {done} job(s)")
    return 0


def add_worker_parser(sub) -> None:
    from .live import DEFAULT_DB, LIVE_DIR
    from .llm import GEMINI_MODEL

    w = sub.add_parser("worker", help="웹 실시간 AI 작업자: 분석·요약·추천 작업을 처리 (GEMINI_API_KEY 필요)")
    w.add_argument("--db", type=Path, default=Path(os.environ.get("CONFLAB_DB") or DEFAULT_DB), help="백엔드 SQLite (API 서버와 같은 파일)")
    w.add_argument("--gen-mode", choices=("a", "b"), default="b",
                   help="a = 검색한 슬라이드만, b = 덱 전체 + 검색 힌트 (기본, 중간보고 데모와 같음)")
    w.add_argument("--top-k", type=int, default=8, help="검색 상위 슬라이드 수 (a: 넣을 슬라이드, b: 인용 후보 힌트)")
    w.add_argument("--lexical", action="store_true", help="bge-m3·리랭커 대신 BM25만 (모델 없이 가볍게)")
    w.add_argument("--no-minicheck", action="store_true", help="MiniCheck 없이 (모든 사실이 '근거 부족'으로 남는다)")
    w.add_argument("--no-warm", action="store_true", help="모델을 첫 작업 때 올린다")
    w.add_argument("--device")
    w.add_argument("--once", action="store_true", help="기다리는 작업을 모두 처리하고 끝냄")
    w.add_argument("--poll", type=float, default=1.0)
    w.add_argument("--llm-cache", type=Path, default=LIVE_DIR / "llm_cache")
    w.add_argument("--llm-log", type=Path, default=LIVE_DIR / "llm_log.jsonl")
    w.add_argument("--min-interval", type=float, default=0.5, help="Gemini 요청 사이 최소 초 (유료 구간)")
    w.add_argument("--model", default=GEMINI_MODEL)
    w.set_defaults(func=cmd_worker)
