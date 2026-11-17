"""사실 근거 라벨 (AGENTS.md §10.1, prototype-spec §4·§5, midterm-plan R4).

판정 대상(item):
- B1·ours_a·ours_b의 facts (검증 결과를 붙인 것)
- B0 자유형 응답의 문장 (사실 주장이 아니면 판정자가 "사실 주장 아님"으로 고른다)
- 일부러 망가뜨린 fact 30–50개: 검증된 ours fact의 숫자를 바꾸거나(number) 근거 슬라이드를 다른 슬라이드로 바꾼 것
  (slide_swap). 검증기가 실제로 오류를 잡는지 본다. 판정자에게는 다른 item과 똑같이 보인다.

블라인드: 조건 이름·검증 결과를 HTML에 넣지 않고, 순서를 시드로 섞는다. item_id는 해시라 내용이 드러나지 않는다.
item 목록(문장 포함)은 data.nosync/labels/에만 둔다. 라벨 CSV는 item_id·라벨만 있어 커밋 동의가 있으면 eval/labels/에 둔다.

라벨: supported(지지) / partial(부분) / not_supported(지지 안 됨) / contradicted(모순) / not_a_claim(사실 주장 아님)
+ 인용 슬라이드마다 "근거가 됨" 체크 (인용 정밀도) + 덱의 다른 슬라이드에 근거가 있으면 그 번호 (오귀속).
"""

from __future__ import annotations

import csv
import hashlib
import html
import json
import os
import random
import re
from pathlib import Path

from .stats import cohen_kappa, wilson
from .verify import _NUM, b0_claims, missing_numbers, numbers, slide_fields

LABELS = [
    ("supported", "지지", "인용한 슬라이드가 문장 전체를 뒷받침한다"),
    ("partial", "부분 지지", "일부만 뒷받침한다 (빠진 내용이나 과장이 있다)"),
    ("not_supported", "지지 안 됨", "인용한 슬라이드에 이 내용이 없다"),
    ("contradicted", "모순", "슬라이드 내용과 맞지 않는다 (숫자·방향이 다르다)"),
    ("not_a_claim", "사실 주장 아님", "제안·일반론·질문처럼 발표 내용을 사실로 말하는 문장이 아니다 (B0 문장용)"),
]
CONDITION_ORDER = ("B0", "B2_notebooklm", "B2_chatgpt", "B1", "ours_a", "ours_b", "corrupt")


def is_free_text(condition: str) -> bool:
    """자유형 응답 조건 (문장 단위로 나눠 라벨). B0와 B2_<제품> (b2-import)."""
    return condition == "B0" or condition.startswith("B2_")


def _item_id(*parts) -> str:
    return "f" + hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:12]


def items_from_records(verified: list[dict], b0: list[dict], slides_by_id: dict[str, dict]) -> list[dict]:
    items = []
    for rec in verified:
        for i, fact in enumerate(rec["output"].get("facts", [])):
            ev = fact.get("evidence") or []
            items.append({
                "item_id": _item_id(rec["profile_id"], rec["deck_id"], rec["condition"], rec["sample"], i),
                "profile_id": rec["profile_id"], "deck_id": rec["deck_id"], "condition": rec["condition"],
                "sample": rec["sample"], "index": i, "kind": "fact", "text": fact.get("text", ""),
                "claim_en": fact.get("claim_en", ""), "evidence": ev, "slide_ids": [e.get("slide_id") for e in ev],
                "verifier": fact.get("evidence_status"),
                "has_numbers": bool(numbers(fact.get("text", ""), True) | numbers(fact.get("claim_en", ""), True)),
                "number_ok": not any(r.startswith("number_mismatch") for r in (fact.get("verification") or {}).get("code", {}).get("reasons", [])),
            })
    for rec in b0:
        for i, c in enumerate(b0_claims(rec["output"].get("free_text", ""), rec["deck_id"], slides_by_id)):
            has_num = bool(numbers(c["text"], True))
            cited_text = ["\n".join(slide_fields(slides_by_id[sid]).values()) for sid in c["slide_ids"]]
            items.append({
                # 문장 내용으로 ID를 만든다 (응답을 다시 나눠도 같은 문장이면 같은 ID)
                "item_id": _item_id(rec["profile_id"], rec["deck_id"], rec["condition"], rec["sample"], c["text"]),
                "profile_id": rec["profile_id"], "deck_id": rec["deck_id"], "condition": rec["condition"], "sample": rec["sample"],
                "index": i, "kind": "b0_sentence", "text": c["text"], "claim_en": "", "evidence": [],
                "slide_ids": c["slide_ids"], "verifier": None, "has_numbers": has_num,
                "number_ok": (not missing_numbers([c["text"]], cited_text)) if has_num and c["slide_ids"] else None,
            })
    return items


_SIG = re.compile(r"(\d+(?:\.\d+)?)")


def _bump(value: str) -> str:
    """숫자를 확실히 다른 값으로: 정수는 두 배+1, 소수는 두 배."""
    if "." in value:
        return f"{float(value) * 2:.{len(value.split('.')[1])}f}"
    return str(int(value) * 2 + 1)


def _replace_significant(text: str, target: str, new: str) -> tuple[str, bool]:
    """text에서 값이 target인 '의미 있는' 숫자(소수·단위·두 자리 이상) 하나를 new로 바꾼다."""
    for m in _NUM.finditer(text):
        whole, dec, unit = m.group(1).replace(",", ""), m.group(2) or "", m.group(3)
        value = (whole.lstrip("0") or "0") + (dec.rstrip("0").rstrip(".") if dec else "")
        if value == target and (dec or unit or len(whole) >= 2):
            num_end = m.start() + len(m.group(1)) + len(dec)
            return text[: m.start()] + new + text[num_end:], True
    return text, False


def corrupt_fact(item: dict, deck_slides: list[str], rng: random.Random) -> dict | None:
    """숫자 바꾸기(가능하면, 한국어·영어 둘 다) 또는 근거 슬라이드 바꾸기. 바꿀 수 없으면 None."""
    sig = sorted(numbers(item["claim_en"], True) & numbers(item["text"], True))
    if sig and rng.random() < 0.5:
        target = sig[0]
        new = _bump(target)
        text, ok1 = _replace_significant(item["text"], target, new)
        claim, ok2 = _replace_significant(item["claim_en"], target, new)
        if ok1 and ok2:
            return {**item, "text": text, "claim_en": claim, "corrupt_type": "number", "corrupt_detail": f"{target}->{new}"}
    cited = set(item["slide_ids"])
    others = [s for s in deck_slides if s not in cited]
    if not item["evidence"] or not others:
        return None
    swap_to = rng.choice(others)
    ev = [{**item["evidence"][0], "slide_id": swap_to}] + item["evidence"][1:]
    return {**item, "evidence": ev, "slide_ids": [e["slide_id"] for e in ev], "corrupt_type": "slide_swap",
            "corrupt_detail": f"{item['evidence'][0]['slide_id']}->{swap_to}"}


def make_corruptions(items: list[dict], slides_by_id: dict[str, dict], n: int, seed: int) -> list[dict]:
    rng = random.Random(seed)
    pool = [it for it in items if it["kind"] == "fact" and it["condition"] in ("ours_a", "ours_b") and it["verifier"] == "verified"]
    rng.shuffle(pool)
    out = []
    for it in pool:
        if len(out) >= n:
            break
        deck_slides = sorted(s for s, v in slides_by_id.items() if v["deck_id"] == it["deck_id"] and v.get("status") != "extraction_failed")
        c = corrupt_fact(it, deck_slides, rng)
        if c is None:
            continue
        cited_text = ["\n".join(slide_fields(slides_by_id[s]).values()) for s in c["slide_ids"] if s in slides_by_id]
        has_num = bool(numbers(c["text"], True) | numbers(c["claim_en"], True))
        c.update(item_id=_item_id("corrupt", it["item_id"], c["corrupt_type"], c["corrupt_detail"]), condition="corrupt",
                 kind="corrupt", source_item=it["item_id"], verifier=None, has_numbers=has_num,
                 number_ok=(not missing_numbers([c["text"], c["claim_en"]], cited_text)) if has_num else None)
        out.append(c)
    return out


def write_items(path: Path, items: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")


def read_items(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


# ---------- HTML ----------

_CSS = """
:root { --bg:#fafaf9; --fg:#1c1917; --muted:#57534e; --line:#d6d3d1; --card:#ffffff; --accent:#1d4ed8; --mark:#fde68a; }
@media (prefers-color-scheme: dark) { :root { --bg:#1c1917; --fg:#f5f5f4; --muted:#a8a29e; --line:#44403c; --card:#292524; --accent:#93c5fd; --mark:#854d0e; } }
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--fg); font:15px/1.5 -apple-system, "Apple SD Gothic Neo", "Noto Sans KR", sans-serif; }
header { position:sticky; top:0; z-index:2; background:var(--bg); border-bottom:1px solid var(--line); padding:10px 16px; display:flex; flex-wrap:wrap; gap:8px 16px; align-items:center; }
header h1 { font-size:16px; margin:0; } header input { font:inherit; padding:4px 8px; border:1px solid var(--line); border-radius:6px; background:var(--card); color:var(--fg); width:9em; }
button { font:inherit; padding:5px 12px; border:1px solid var(--accent); color:var(--accent); background:transparent; border-radius:6px; cursor:pointer; }
main { padding:16px; max-width:1400px; margin:0 auto; }
.card { background:var(--card); border:1px solid var(--line); border-radius:10px; padding:12px; margin-bottom:16px; }
.claim { font-size:16px; font-weight:600; margin-bottom:4px; } .claim-en { color:var(--muted); margin-bottom:8px; }
.slides { display:grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap:10px; }
.slide img { width:100%; border:1px solid var(--line); border-radius:6px; background:#fff; }
pre { white-space:pre-wrap; word-break:break-word; margin:4px 0; padding:8px; border:1px solid var(--line); border-radius:6px; max-height:260px; overflow:auto; font:13px/1.45 ui-monospace, Menlo, monospace; }
mark { background:var(--mark); color:inherit; }
.labels { display:flex; gap:12px; flex-wrap:wrap; margin:10px 0 6px; } .labels label { cursor:pointer; }
.other { width:100%; font:inherit; padding:4px 8px; border:1px solid var(--line); border-radius:6px; background:var(--card); color:var(--fg); }
.done { outline:2px solid var(--accent); outline-offset:-2px; } .status { color:#b45309; font-size:13px; } .muted { color:var(--muted); font-size:13px; }
details.deck { margin:16px 0; }
"""

_JS = r"""
(function () {
  const PREFIX = "conflab-fact-labels:v1:" + document.body.dataset.set + ":";
  const LAST = "conflab-last-annotator";
  const who = document.getElementById("annotator"), progress = document.getElementById("progress"), status = document.getElementById("status");
  const cards = Array.from(document.querySelectorAll(".card"));
  let state = {};
  function name() { return who.value.trim(); }
  function named() { return name() !== "" && name().toLowerCase() !== "anon"; }
  function lock() {
    cards.forEach(function (c) { c.querySelectorAll("input").forEach(function (e) { e.disabled = !named(); }); });
    status.textContent = named() ? "" : "판정자 이름을 먼저 입력하세요 (이름별로 따로 저장됩니다)";
  }
  function load() {
    state = {};
    if (named()) { try { state = JSON.parse(localStorage.getItem(PREFIX + name()) || "{}"); } catch (e) { state = {}; } }
    cards.forEach(function (c) {
      const s = state[c.dataset.item] || {};
      c.querySelectorAll("input[type=radio]").forEach(function (r) { r.checked = r.value === s.label; });
      c.querySelectorAll("input.cite").forEach(function (b) { b.checked = (s.cites || []).indexOf(b.value) >= 0; });
      c.querySelector(".other").value = s.other || "";
      c.classList.toggle("done", !!s.label);
    });
    lock(); count();
  }
  function save() {
    try { localStorage.setItem(PREFIX + name(), JSON.stringify(state)); }
    catch (e) { status.textContent = "브라우저에 저장하지 못했습니다. 페이지를 닫기 전에 CSV를 저장하세요"; }
    count();
  }
  function count() { progress.textContent = cards.filter(function (c) { return (state[c.dataset.item] || {}).label; }).length + " / " + cards.length + " 판정"; }
  cards.forEach(function (c) {
    const id = c.dataset.item;
    function upd() {
      if (!named()) { lock(); return; }
      const r = c.querySelector("input[type=radio]:checked");
      state[id] = { label: r ? r.value : "", cites: Array.from(c.querySelectorAll("input.cite:checked")).map(function (b) { return b.value; }),
                    other: c.querySelector(".other").value, at: new Date().toISOString() };
      c.classList.toggle("done", !!state[id].label); save();
    }
    c.querySelectorAll("input").forEach(function (e) { e.addEventListener("change", upd); });
    c.querySelector(".other").addEventListener("input", upd);
  });
  try { who.value = localStorage.getItem(LAST) || ""; } catch (e) {}
  who.addEventListener("change", function () { try { localStorage.setItem(LAST, name()); } catch (e) {} load(); });
  function cell(v) { v = String(v == null ? "" : v); return /[",\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; }
  document.getElementById("export").addEventListener("click", function () {
    if (!named()) { lock(); who.focus(); return; }
    const rows = [["item_id", "label", "cited_support", "other_slides", "annotator", "labeled_at"]];
    cards.forEach(function (c) { const s = state[c.dataset.item]; if (s && s.label) rows.push([c.dataset.item, s.label, (s.cites || []).join(";"), s.other || "", name(), s.at || ""]); });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([rows.map(function (r) { return r.map(cell).join(","); }).join("\n") + "\n"], { type: "text/csv" }));
    a.download = "facts_" + document.body.dataset.set + "_" + name() + ".csv"; document.body.appendChild(a); a.click(); a.remove();
  });
  load();
})();
"""


def highlight(text: str, quote: str) -> str:
    """slide 텍스트에서 quote의 첫 단어~끝 단어 구간을 <mark>로. 못 찾으면 그대로 (escape)."""
    words = [w for w in re.findall(r"[^\W_]+", quote or "")]
    if len(words) < 3:
        return html.escape(text)
    pat = r"[^\w]+".join(re.escape(w) for w in words)
    m = re.search(pat, text, flags=re.IGNORECASE)
    if not m:
        return html.escape(text)
    return html.escape(text[: m.start()]) + "<mark>" + html.escape(text[m.start(): m.end()]) + "</mark>" + html.escape(text[m.end():])


def _rel(path: Path, out_path: Path) -> str:
    return Path(os.path.relpath(path, out_path.parent)).as_posix()


def build_fact_html(items: list[dict], slides_by_id: dict[str, dict], titles: dict[str, str], extracted_dir: Path,
                    out_path: Path, set_name: str, seed: int) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    order = sorted(items, key=lambda it: it["item_id"])
    random.Random(seed).shuffle(order)
    radios_tpl = [(c, l, d) for c, l, d in LABELS]
    cards = []
    for it in order:
        iid = html.escape(it["item_id"])
        slides_html = []
        for sid in it["slide_ids"]:
            s = slides_by_id.get(sid)
            if not s:
                slides_html.append(f'<div class="slide"><b>{html.escape(sid)}</b> (없는 슬라이드)</div>')
                continue
            img = f'<img loading="lazy" src="{html.escape(_rel(extracted_dir / s["deck_id"] / s["image"], out_path))}" alt="">' if s.get("image") else ""
            body = "\n".join(slide_fields(s).values())
            slides_html.append(
                f'<div class="slide"><label><input type="checkbox" class="cite" value="{html.escape(sid)}"> '
                f'<b>{html.escape(sid)}</b> 이 슬라이드가 근거가 됨</label>{img}<pre>{html.escape(body)}</pre></div>')
        if not it["slide_ids"]:
            slides_html.append('<p class="muted">인용한 슬라이드 없음. 아래 덱 전체에서 근거가 있는지 보고, 있으면 번호를 적어 주세요.</p>')
        radios = "".join(f'<label title="{html.escape(d)}"><input type="radio" name="l-{iid}" value="{c}"> {html.escape(l)}</label>'
                         for c, l, d in radios_tpl)
        cards.append(
            f'<section class="card" data-item="{iid}"><div class="muted">{html.escape(titles.get(it["deck_id"], it["deck_id"]))}</div>'
            f'<div class="claim">{html.escape(it["text"])}</div><div class="slides">{"".join(slides_html)}</div>'
            f'<div class="labels">{radios}</div>'
            f'<input class="other" placeholder="근거가 덱의 다른 슬라이드에 있으면 slide_id (예: {html.escape(it["deck_id"])}/s012)"></section>')
    decks = sorted({it["deck_id"] for it in items})
    deck_index = []
    for d in decks:
        rows = [f"<pre><b>{html.escape(sid)}</b>\n{html.escape(chr(10).join(slide_fields(s).values()))}</pre>"
                for sid, s in sorted(slides_by_id.items()) if s["deck_id"] == d and s.get("status") != "extraction_failed"]
        deck_index.append(f'<details class="deck"><summary>덱 전체 텍스트: {html.escape(titles.get(d, d))}</summary>{"".join(rows)}</details>')
    guide = "".join(f"<li><b>{html.escape(l)}</b>: {html.escape(d)}</li>" for _, l, d in LABELS)
    doc = f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>사실 근거 라벨</title><style>{_CSS}</style></head>
<body data-set="{html.escape(set_name)}"><header><h1>사실 근거 라벨 · {html.escape(set_name)}</h1>
<label>판정자 <input id="annotator" placeholder="이름"></label><span id="progress"></span>
<button id="export">라벨 CSV 저장</button><span id="status" class="status"></span></header>
<main><details open><summary>판정 기준 ({len(order)}문장, 순서 무작위, 어느 시스템의 문장인지 숨김)</summary><ul>{guide}</ul>
<p>문장과, 그 문장이 근거로 든 슬라이드를 읽고 판정합니다. 인용 슬라이드가 문장을 뒷받침하면 "근거가 됨"에 체크합니다.
근거가 덱의 다른 슬라이드에 있으면 그 slide_id를 적습니다 (오귀속). 숫자는 정확히 같아야 지지입니다.</p>
<p>CSV에는 item_id와 라벨만 들어갑니다. 이 HTML은 슬라이드 내용을 담고 있어 커밋하지 않습니다.</p></details>
{"".join(cards)}{"".join(deck_index)}</main><script>{_JS}</script></body></html>
"""
    out_path.write_text(doc, encoding="utf-8")
    return out_path


# ---------- 지표 ----------

def read_fact_labels(paths: list[Path]) -> dict[str, dict[str, dict]]:
    """item_id → annotator → {label, cites, other}."""
    out: dict[str, dict[str, dict]] = {}
    valid = {c for c, _, _ in LABELS}
    for path in paths:
        with open(path, encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                judge = (row.get("annotator") or "").strip()
                if not judge or judge.lower() == "anon":
                    raise ValueError(f"{path}: annotator name is missing")
                if row["label"] not in valid:
                    raise ValueError(f"{path}: unknown label {row['label']!r}")
                prev = out.setdefault(row["item_id"], {}).get(judge)
                cur = {"label": row["label"], "cites": [c for c in (row.get("cited_support") or "").split(";") if c],
                       "other": (row.get("other_slides") or "").strip()}
                if prev is not None and prev != cur:
                    raise ValueError(f"{path}: {judge} labeled {row['item_id']} twice differently")
                out[row["item_id"]][judge] = cur
    return out


def final_labels(labels: dict[str, dict[str, dict]], adjudicated: dict[str, dict[str, dict]] | None = None) -> tuple[dict[str, dict], list[str]]:
    """item → 최종 라벨. 확정 파일(토론 결과)이 있으면 그 라벨, 판정자가 한 명이면 그 라벨,
    여럿인데 일치하면 그 라벨. 여럿이 불일치하고 확정이 없으면 빠지고 목록으로 돌려준다 (토론으로 확정할 것)."""
    out: dict[str, dict] = {}
    unresolved: list[str] = []
    for item_id, judges in (adjudicated or {}).items():
        vals = list(judges.values())
        if any(v["label"] != vals[0]["label"] for v in vals):
            raise ValueError(f"adjudicated labels disagree for {item_id}; keep one final label per item")
    for item_id, judges in labels.items():
        if adjudicated and item_id in adjudicated:
            out[item_id] = next(iter(adjudicated[item_id].values()))
            continue
        values = list(judges.values())
        if all(v["label"] == values[0]["label"] for v in values):
            out[item_id] = values[0]
        else:
            unresolved.append(item_id)
    for item_id, judges in (adjudicated or {}).items():
        out.setdefault(item_id, next(iter(judges.values())))
    return out, unresolved


def _rate(k: int, n: int) -> dict:
    lo, hi = wilson(k, n)
    return {"k": k, "n": n, "rate": (k / n) if n else None, "lo": lo, "hi": hi}


def fact_metrics(items: list[dict], labels: dict[str, dict[str, dict]],
                 adjudicated: dict[str, dict[str, dict]] | None = None) -> tuple[list[dict], dict]:
    """조건별 지표 행 + 검증기·일치도 요약. κ는 원래 라벨(labels)로만 계산한다 (확정 라벨로 부풀리지 않음)."""
    final, unresolved = final_labels(labels, adjudicated)
    by_cond: dict[str, list[tuple[dict, dict]]] = {}
    for it in items:
        if it["item_id"] in final:
            by_cond.setdefault(it["condition"], []).append((it, final[it["item_id"]]))
    rows = []
    for cond in [c for c in CONDITION_ORDER if c in by_cond]:
        pairs = [(it, lab) for it, lab in by_cond[cond] if lab["label"] != "not_a_claim"]
        n = len(pairs)
        sup = sum(1 for _, l in pairs if l["label"] == "supported")
        part = sum(1 for _, l in pairs if l["label"] == "partial")
        uns = sum(1 for _, l in pairs if l["label"] == "not_supported")
        con = sum(1 for _, l in pairs if l["label"] == "contradicted")
        cited = [(it, l) for it, l in pairs if it["slide_ids"]]
        # 오귀속: 인용이 있는데 그 슬라이드로는 지지되지 않고, 내용은 덱의 다른 슬라이드에 있음
        mis = sum(1 for _, l in cited if l["label"] in ("not_supported", "partial") and l["other"])
        n_cites = sum(len(it["slide_ids"]) for it, _ in cited)
        good_cites = sum(len(set(l["cites"]) & set(it["slide_ids"])) for it, l in cited)
        nums = [it for it, _ in pairs if it.get("has_numbers") and it.get("number_ok") is not None]
        verified = [it for it, _ in pairs if it.get("verifier") is not None]
        rows.append({
            "condition": cond, "n_items": len(by_cond[cond]), "n_claims": n,
            "support_strict": _rate(sup, n), "support_lenient": {"rate": ((sup + 0.5 * part) / n) if n else None, "n": n},
            "unsupported": _rate(uns, n), "contradicted": _rate(con, n), "misattributed": _rate(mis, n),
            "uncited": _rate(n - len(cited), n),
            # ALCE: 인용이 없는 주장은 재현율 0 (분모에 넣는다)
            "citation_recall": _rate(sum(1 for _, l in cited if l["label"] == "supported"), n),
            "citation_precision": _rate(good_cites, n_cites),
            "numeric_match": _rate(sum(1 for it in nums if it["number_ok"]), len(nums)),
            "insufficient": _rate(sum(1 for it in verified if it["verifier"] == "insufficient"), len(verified)),
        })
    # 검증기: 사람 "지지" = 양성, 검증기 "verified" = 양성. 망가뜨린 fact는 검증기 판정을 따로 붙여 둔다
    tp = fp = fn = tn = 0
    for it in items:
        lab = final.get(it["item_id"])
        if lab is None or it.get("verifier") is None or lab["label"] == "not_a_claim":
            continue
        human = lab["label"] == "supported"
        machine = it["verifier"] == "verified"
        tp += human and machine
        fp += (not human) and machine
        fn += human and not machine
        tn += (not human) and not machine
    corrupt = [it for it in items if it["condition"] == "corrupt" and it.get("verifier") is not None]
    summary = {
        "verifier": {"tp": tp, "fp": fp, "fn": fn, "tn": tn,
                     "precision": tp / (tp + fp) if tp + fp else None, "recall": tp / (tp + fn) if tp + fn else None,
                     "accuracy": (tp + tn) / (tp + fp + fn + tn) if tp + fp + fn + tn else None},
        "corrupt_caught": _rate(sum(1 for it in corrupt if it["verifier"] == "insufficient"), len(corrupt)),
        "unresolved_disagreements": len(unresolved),
    }
    judges = sorted({j for v in labels.values() for j in v})
    if len(judges) >= 2:
        pair_k = {}
        for i, a_name in enumerate(judges):
            for b_name in judges[i + 1:]:
                both = [v for v in labels.values() if a_name in v and b_name in v]
                a = [v[a_name]["label"] for v in both]
                b = [v[b_name]["label"] for v in both]
                pair_k[f"{a_name}|{b_name}"] = {"n": len(both), "exact": cohen_kappa(a, b),
                                                "binary": cohen_kappa([x == "supported" for x in a], [x == "supported" for x in b]),
                                                "disagreements": sum(1 for x, y in zip(a, b) if x != y)}
        summary["kappa"] = pair_k
    return rows, summary


def write_fact_metrics(path: Path, rows: list[dict], summary: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    keys = ["support_strict", "unsupported", "contradicted", "misattributed", "uncited", "citation_recall",
            "citation_precision", "numeric_match", "insufficient"]
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(["condition", "n_claims", "support_lenient"] + [f"{k}{s}" for k in keys for s in ("", "_lo", "_hi", "_n")])
        for r in rows:
            cells = [r["condition"], r["n_claims"], "" if r["support_lenient"]["rate"] is None else f"{r['support_lenient']['rate']:.4f}"]
            for k in keys:
                m = r[k]
                cells += ["" if m["rate"] is None else f"{m['rate']:.4f}", f"{m['lo']:.4f}", f"{m['hi']:.4f}", m["n"]]
            w.writerow(cells)
    path.with_suffix(".summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
