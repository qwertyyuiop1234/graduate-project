"""프로필 주인의 블라인드 쌍대 선호 (AGENTS.md §10.1, midterm-plan R5).

- 쌍: 덱마다 (ours s0, B1 s0), (ours s1, B0 s0). ours는 기본 ours_b. 두 쌍에 같은 ours 결과를 쓰면
  B0 쌍에서 형식으로 알아본 ours 문장이 B1 쌍에서도 드러나므로 ours 표본을 다르게 쓴다.
- B1은 "검증 없음" 조건이라 검증 전 원본을 보여 준다. ours만 검증을 통과한 fact를 보여 준다.
- 좌우(A/B)는 시드로 섞고, 어느 쪽이 어느 조건인지는 data.nosync/labels/prefs_map_<profile>.json에만 둔다.
- 화면은 두 결과를 같은 형식으로 보여 준다. ours는 제품처럼 검증을 통과한 fact만 보여 주고(근거 부족은 뺌),
  검증 표시는 붙이지 않는다 (붙이면 어느 쪽이 ours인지 드러난다). B0는 자유형 글이라 형식으로 구분될 수 있다 (한계).
- 질문(주 지표): "내 연구를 다음 단계로 진행하는 데 어느 쪽이 더 도움이 되나" A / B / 비슷함.
  보조 1–5점: 적합도, 구체성, 1–2개월 안 실행 가능성, 유용성, 근거 추적성. 독창성은 묻지 않는다 (AGENTS §4.6).
"""

from __future__ import annotations

import csv
import hashlib
import html
import json
import random
from pathlib import Path

from .stats import wilson

CRITERIA = [("fit", "적합도"), ("specific", "구체성"), ("feasible", "1–2개월 안 실행 가능성"), ("useful", "유용성"),
            ("traceable", "근거 추적성")]


PAIR_SAMPLES = {"B1": (0, 0), "B0": (1, 0)}  # baseline → (ours 표본, baseline 표본)


def make_pairs(records: dict[tuple[str, str, str, int], dict], pid: str, decks: list[str], ours: str = "ours_b",
               baselines: tuple[str, ...] = ("B1", "B0"), sample: int = 0, seed: int = 20261110) -> list[dict]:
    """records: ours는 검증본, B0·B1은 원본. sample은 ours 표본 번호에 더하는 기준값."""
    rng = random.Random(f"{seed}:{pid}")
    pairs = []
    skipped: list[str] = []
    for deck in decks:
        for base in baselines:
            ours_k, base_k = PAIR_SAMPLES.get(base, (0, 0))
            mine = records.get((pid, deck, ours, sample + ours_k))
            other = records.get((pid, deck, base, base_k))
            if mine is None or other is None:  # 대체 표본을 쓰면 같은 ours 결과가 두 쌍에 나와 블라인드가 깨진다
                skipped.append(f"{deck}:{ours}s{sample + ours_k}-vs-{base}s{base_k}")
                continue
            left_is_ours = rng.random() < 0.5
            a, b = (mine, other) if left_is_ours else (other, mine)
            pid_hash = hashlib.sha256(f"{pid}|{deck}|{ours}|{base}|{sample}".encode()).hexdigest()[:10]
            pairs.append({"pair_id": f"q{pid_hash}", "profile_id": pid, "deck_id": deck, "A": a["condition"], "B": b["condition"],
                          "a_record": a, "b_record": b})
    rng.shuffle(pairs)
    if skipped:
        print(f"note: {pid}: skipped pairs without the needed samples (run analyze with --samples 2+): {skipped}")
    return pairs


def _render(record: dict) -> str:
    out = record["output"]
    if "free_text" in out:
        return f"<pre>{html.escape(out['free_text'])}</pre>"
    parts = []
    facts = out.get("facts", [])
    if record["condition"].startswith("ours"):  # 제품처럼 검증을 통과한 fact만. B1은 검증 없음 조건이라 그대로
        facts = [f for f in facts if f.get("evidence_status") == "verified"]
    sections = [("발표 내용 (사실)", [(f["text"], [e.get("slide_id", "") for e in f.get("evidence", [])]) for f in facts]),
                ("적용 아이디어", [(x["text"], x.get("slide_ids", [])) for x in out.get("ideas", [])]),
                ("조건·가정", [(x["text"], x.get("slide_ids", [])) for x in out.get("conditions", [])]),
                ("후속 확인", [(x["text"], x.get("slide_ids", [])) for x in out.get("follow_ups", [])])]
    for title, rows in sections:
        lis = "".join(f"<li>{html.escape(t)} <span class=muted>{html.escape(', '.join(s.split('/')[-1] for s in sids))}</span></li>"
                      for t, sids in rows) or "<li class=muted>(없음)</li>"
        parts.append(f"<h4>{html.escape(title)}</h4><ul>{lis}</ul>")
    return "".join(parts)


_CSS = """
:root { --bg:#fafaf9; --fg:#1c1917; --muted:#57534e; --line:#d6d3d1; --card:#ffffff; --accent:#1d4ed8; }
@media (prefers-color-scheme: dark) { :root { --bg:#1c1917; --fg:#f5f5f4; --muted:#a8a29e; --line:#44403c; --card:#292524; --accent:#93c5fd; } }
* { box-sizing:border-box; } body { margin:0; background:var(--bg); color:var(--fg); font:15px/1.55 -apple-system, "Apple SD Gothic Neo", "Noto Sans KR", sans-serif; }
header { position:sticky; top:0; z-index:2; background:var(--bg); border-bottom:1px solid var(--line); padding:10px 16px; display:flex; flex-wrap:wrap; gap:8px 16px; align-items:center; }
header h1 { font-size:16px; margin:0; } header input { font:inherit; padding:4px 8px; border:1px solid var(--line); border-radius:6px; background:var(--card); color:var(--fg); width:9em; }
button { font:inherit; padding:5px 12px; border:1px solid var(--accent); color:var(--accent); background:transparent; border-radius:6px; cursor:pointer; }
main { padding:16px; max-width:1400px; margin:0 auto; } .pair { border:1px solid var(--line); border-radius:10px; padding:12px; margin-bottom:24px; background:var(--card); }
.cols { display:grid; grid-template-columns:1fr 1fr; gap:12px; } @media (max-width:800px) { .cols { grid-template-columns:1fr; } }
.col { border:1px solid var(--line); border-radius:8px; padding:8px 12px; max-height:520px; overflow:auto; }
pre { white-space:pre-wrap; word-break:break-word; font:14px/1.5 -apple-system, sans-serif; margin:0; }
.muted { color:var(--muted); font-size:12px; } .q { margin:10px 0; font-weight:600; } .choice label { margin-right:14px; cursor:pointer; }
table.r { border-collapse:collapse; margin-top:8px; } table.r td { padding:2px 8px; } .done { outline:2px solid var(--accent); outline-offset:-2px; }
.status { color:#b45309; font-size:13px; }
"""

_JS = r"""
(function () {
  const PID = document.body.dataset.profile, PREFIX = "conflab-prefs:v1:" + PID + ":", LAST = "conflab-last-annotator";
  const who = document.getElementById("annotator"), status = document.getElementById("status"), progress = document.getElementById("progress");
  const pairs = Array.from(document.querySelectorAll(".pair"));
  let state = {};
  function name() { return who.value.trim(); }
  function named() { return name() !== "" && name().toLowerCase() !== "anon"; }
  function lock() { pairs.forEach(function (p) { p.querySelectorAll("input").forEach(function (e) { e.disabled = !named(); }); });
                    status.textContent = named() ? "" : "이름을 먼저 입력하세요"; }
  function load() {
    state = {};
    if (named()) { try { state = JSON.parse(localStorage.getItem(PREFIX + name()) || "{}"); } catch (e) { state = {}; } }
    pairs.forEach(function (p) { const s = state[p.dataset.pair] || {};
      p.querySelectorAll("input[type=radio]").forEach(function (r) { r.checked = s[r.name.split("|")[1]] === r.value; });
      p.classList.toggle("done", !!s.choice); });
    lock(); count();
  }
  function count() { progress.textContent = pairs.filter(function (p) { return (state[p.dataset.pair] || {}).choice; }).length + " / " + pairs.length; }
  pairs.forEach(function (p) {
    p.querySelectorAll("input[type=radio]").forEach(function (r) {
      r.addEventListener("change", function () {
        if (!named()) { lock(); return; }
        const s = state[p.dataset.pair] || {}; s[r.name.split("|")[1]] = r.value; s.at = new Date().toISOString(); state[p.dataset.pair] = s;
        p.classList.toggle("done", !!s.choice);
        try { localStorage.setItem(PREFIX + name(), JSON.stringify(state)); } catch (e) { status.textContent = "브라우저에 저장하지 못했습니다. CSV를 저장하세요"; }
        count();
      });
    });
  });
  try { who.value = localStorage.getItem(LAST) || ""; } catch (e) {}
  who.addEventListener("change", function () { try { localStorage.setItem(LAST, name()); } catch (e) {} load(); });
  const FIELDS = JSON.parse(document.body.dataset.fields);
  document.getElementById("export").addEventListener("click", function () {
    if (!named()) { lock(); who.focus(); return; }
    function cell(v) { v = String(v == null ? "" : v); return /[",\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; }
    const rows = [["pair_id", "choice"].concat(FIELDS).concat(["annotator", "labeled_at"])];
    pairs.forEach(function (p) { const s = state[p.dataset.pair]; if (s && s.choice) rows.push([p.dataset.pair, s.choice].concat(FIELDS.map(function (f) { return s[f] || ""; })).concat([name(), s.at || ""])); });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([rows.map(function (r) { return r.map(cell).join(","); }).join("\n") + "\n"], { type: "text/csv" }));
    a.download = "prefs_" + PID + "_" + name() + ".csv"; document.body.appendChild(a); a.click(); a.remove();
  });
  load();
})();
"""


def rating_fields() -> list[str]:
    return [f"{side}_{key}" for side in ("a", "b") for key, _ in CRITERIA]


def build_prefs_html(profile: dict, pairs: list[dict], titles: dict[str, str], out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    blocks = []
    for pr in pairs:
        pid = html.escape(pr["pair_id"])
        choice = "".join(f'<label><input type="radio" name="{pid}|choice" value="{v}"> {t}</label>'
                         for v, t in (("A", "A가 더 도움됨"), ("B", "B가 더 도움됨"), ("tie", "비슷함")))
        rows = "".join(
            f"<tr><td>{html.escape(label)}</td>" + "".join(
                f'<td>{side.upper()}: ' + "".join(f'<label><input type="radio" name="{pid}|{side}_{key}" value="{n}">{n}</label>' for n in range(1, 6)) + "</td>"
                for side in ("a", "b")) + "</tr>"
            for key, label in CRITERIA)
        blocks.append(
            f'<section class="pair" data-pair="{pid}"><div class="muted">{html.escape(titles.get(pr["deck_id"], pr["deck_id"]))}</div>'
            f'<div class="cols"><div class="col"><h3>A</h3>{_render(pr["a_record"])}</div><div class="col"><h3>B</h3>{_render(pr["b_record"])}</div></div>'
            f'<div class="q">내 연구를 다음 단계로 진행하는 데 어느 쪽이 더 도움이 되나요?</div><div class="choice">{choice}</div>'
            f'<table class="r">{rows}</table></section>')
    doc = f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>결과 비교 평가</title><style>{_CSS}</style></head>
<body data-profile="{html.escape(profile['profile_id'])}" data-fields='{html.escape(json.dumps(rating_fields()))}'>
<header><h1>결과 비교 평가 · {html.escape(profile['profile_id'])}</h1><label>평가자 <input id="annotator" placeholder="이름"></label>
<span id="progress"></span><button id="export">CSV 저장</button><span id="status" class="status"></span></header>
<main><p>같은 발표에 대한 결과 두 개(A, B)를 비교합니다. 어느 쪽이 어떤 방식으로 만들어졌는지는 숨겼습니다.
독창성은 평가하지 않습니다. 점수는 1(낮음)–5(높음)이고, 슬라이드 번호(sNNN)는 근거로 든 슬라이드입니다.</p>{''.join(blocks)}</main>
<script>{_JS}</script></body></html>
"""
    out_path.write_text(doc, encoding="utf-8")
    return out_path


def write_map(path: Path, pairs: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({p["pair_id"]: {"deck_id": p["deck_id"], "A": p["A"], "B": p["B"]} for p in pairs},
                               ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def prefs_metrics(label_paths: list[Path], mapping: dict[str, dict], ours_prefix: str = "ours") -> dict:
    """baseline별 ours 승률 (비긴 쌍 제외, Wilson 95%) + 조건별 평균 점수.
    같은 (쌍, 평가자)가 여러 번 있으면 labeled_at이 가장 늦은 기록만 쓴다."""
    latest: dict[tuple[str, str], dict] = {}
    for path in label_paths:
        with open(path, encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                key = (row["pair_id"], (row.get("annotator") or "").strip())
                if key not in latest or (row.get("labeled_at") or "") >= (latest[key].get("labeled_at") or ""):
                    latest[key] = row
    wins: dict[str, list[int]] = {}
    ties: dict[str, int] = {}
    scores: dict[str, dict[str, list[int]]] = {}
    for row in latest.values():
        m = mapping.get(row["pair_id"])
        if m is None:
            raise ValueError(f"unknown pair {row['pair_id']} (wrong prefs map?)")
        ours_side = "A" if m["A"].startswith(ours_prefix) else "B"
        base = m["B"] if ours_side == "A" else m["A"]
        if row["choice"] == "tie":
            ties[base] = ties.get(base, 0) + 1
        else:
            wins.setdefault(base, []).append(1 if row["choice"] == ours_side else 0)
        for side in ("a", "b"):
            cond = m[side.upper()]
            for key, _ in CRITERIA:
                v = row.get(f"{side}_{key}")
                if v:
                    scores.setdefault(cond, {}).setdefault(key, []).append(int(v))
    out = {"vs": {}, "scores": {}}
    for base, ws in wins.items():
        k, n = sum(ws), len(ws)
        lo, hi = wilson(k, n)
        out["vs"][base] = {"ours_wins": k, "decided": n, "ties": ties.get(base, 0), "win_rate": k / n if n else None, "lo": lo, "hi": hi}
    for base, t in ties.items():
        out["vs"].setdefault(base, {"ours_wins": 0, "decided": 0, "ties": t, "win_rate": None, "lo": 0.0, "hi": 1.0})
    for cond, per in scores.items():
        out["scores"][cond] = {k: round(sum(v) / len(v), 3) for k, v in per.items()}
    return out
