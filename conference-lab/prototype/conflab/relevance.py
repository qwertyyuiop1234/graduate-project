"""검색 관련도 라벨 (prototype-spec §5): 풀링 → 라벨링 HTML → 지표.

- 풀: 프로필마다 모든 시스템·질의 유형의 상위 10개를 합친다. 순서는 시드로 섞어서
  어느 시스템이 찾았는지, 몇 위였는지 보이지 않게 한다 (블라인드).
- 척도: 0–3 (TREC DL 정의를 연구 프로필에 맞게 옮김). 관련도는 프로필 주인이 판정한다 (§3.2).
- 지표: nDCG@5·10 (이득 = 등급), Recall@10·MRR@10 (등급 2 이상을 관련으로 봄, TREC DL 관행).
  풀 밖 문서는 0점으로 본다. 깊이 10 풀이므로 @10까지는 모든 문서가 판정돼 있다.
- 판정자가 여럿이면 등급을 평균한다 (예: 2와 1 → 1.5 → "관련" 아님). 일치도는 κ(정확·이진)와 이차 가중 κ로 본다.
- 라벨링 페이지는 판정자 이름을 넣어야 선택할 수 있다. 이름은 브라우저에 기억해 두고, 라벨은 이름별로 저장한다.
"""

from __future__ import annotations

import csv
import html
import math
import os
import random
from pathlib import Path

from .retrieve import Ranked

GRADES = [
    (3, "3 매우 관련", "이 슬라이드의 방법·결과·수치를 프로필의 문제에 바로 가져다 쓸 수 있다"),
    (2, "2 관련", "프로필의 문제와 직접 관련된 내용이다. 다만 바로 쓰려면 해석이나 추가 작업이 필요하다"),
    (1, "1 약간 관련", "분야나 용어는 겹치지만 프로필의 문제에는 도움이 거의 안 된다"),
    (0, "0 무관", "관련 없다. 또는 표지·목차·감사 인사처럼 내용이 없다"),
]
REL_MIN = 2


def make_pool(runs: dict[tuple[str, str, str, str], Ranked], kind: str = "slide", depth: int = 10, seed: int = 20261110) -> dict[str, list[str]]:
    pool: dict[str, set[str]] = {}
    for (k, _system, _qtype, pid), ranked in runs.items():
        if k != kind:
            continue
        pool.setdefault(pid, set()).update(uid for uid, _ in ranked[:depth])
    out: dict[str, list[str]] = {}
    for pid in sorted(pool):
        items = sorted(pool[pid])
        random.Random(f"{seed}:{pid}").shuffle(items)
        out[pid] = items
    return out


def write_pool(path: Path, pool: dict[str, list[str]], depth: int, seed: int, n_runs: dict[str, int], runs_sha256: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    counts = " ".join(f"{pid}={n_runs.get(pid, 0)}" for pid in pool)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(f"# relevance pool: union of top-{depth} per profile (runs: {counts}), shuffled (seed={seed}). ids only.\n")
        f.write(f"# runs sha256: {runs_sha256}\n")
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(["profile_id", "unit_id"])
        for pid, ids in pool.items():
            for uid in ids:
                w.writerow([pid, uid])


def read_qrels(paths: list[Path]) -> tuple[dict[str, dict[str, float]], dict[tuple[str, str], dict[str, int]]]:
    """라벨 CSV 여러 개 → (profile → unit → 평균 등급, (profile, unit) → 판정자별 등급)."""
    by_judge: dict[tuple[str, str], dict[str, int]] = {}
    for path in paths:
        with open(path, encoding="utf-8-sig", newline="") as f:  # 엑셀로 다시 저장하면 BOM이 붙는다
            for row in csv.DictReader(f):
                grade = int(row["grade"])
                if grade not in (0, 1, 2, 3):
                    raise ValueError(f"{path}: grade must be 0-3, got {grade}")
                judge = (row.get("annotator") or "").strip()
                if not judge or judge.lower() == "anon":
                    raise ValueError(f"{path}: annotator name is missing (two unnamed judges would merge)")
                slot = by_judge.setdefault((row["profile_id"], row["unit_id"]), {})
                if judge in slot and slot[judge] != grade:
                    raise ValueError(f"{path}: {judge} gave {row['unit_id']} two different grades ({slot[judge]}, {grade})")
                slot[judge] = grade
    qrels: dict[str, dict[str, float]] = {}
    for (pid, uid), judges in by_judge.items():
        qrels.setdefault(pid, {})[uid] = sum(judges.values()) / len(judges)
    return qrels, by_judge


def ndcg_at(ranked: list[str], grades: dict[str, float], k: int) -> float | None:
    ideal = sorted((g for g in grades.values() if g > 0), reverse=True)[:k]
    idcg = sum(g / math.log2(i + 2) for i, g in enumerate(ideal))
    if idcg == 0:
        return None
    dcg = sum(grades.get(uid, 0.0) / math.log2(i + 2) for i, uid in enumerate(ranked[:k]))
    return dcg / idcg


def recall_at(ranked: list[str], grades: dict[str, float], k: int, rel_min: float = REL_MIN) -> float | None:
    relevant = {u for u, g in grades.items() if g >= rel_min}
    if not relevant:
        return None
    return len(relevant & set(ranked[:k])) / len(relevant)


def mrr_at(ranked: list[str], grades: dict[str, float], k: int, rel_min: float = REL_MIN) -> float | None:
    if not any(g >= rel_min for g in grades.values()):
        return None
    for i, uid in enumerate(ranked[:k]):
        if grades.get(uid, 0.0) >= rel_min:
            return 1.0 / (i + 1)
    return 0.0


METRICS = {
    "ndcg@5": lambda r, g: ndcg_at(r, g, 5),
    "ndcg@10": lambda r, g: ndcg_at(r, g, 10),
    "recall@10": lambda r, g: recall_at(r, g, 10),
    "mrr@10": lambda r, g: mrr_at(r, g, 10),
}


def evaluate(runs: dict[tuple[str, str, str, str], Ranked], qrels: dict[str, dict[str, float]], kind: str = "slide") -> list[dict]:
    """(system, qtype)마다 프로필 평균. 판정이 없는 프로필은 뺀다. n은 평균에 들어간 프로필 수."""
    acc: dict[tuple[str, str], dict[str, list[float]]] = {}
    for (k, system, qtype, pid), ranked in runs.items():
        if k != kind or pid not in qrels:
            continue
        ids = [uid for uid, _ in ranked]
        slot = acc.setdefault((system, qtype), {m: [] for m in METRICS})
        for name, fn in METRICS.items():
            v = fn(ids, qrels[pid])
            if v is not None:
                slot[name].append(v)
    rows = []
    for (system, qtype), vals in sorted(acc.items()):
        row = {"system": system, "qtype": qtype}
        for name, xs in vals.items():
            row[name] = sum(xs) / len(xs) if xs else None
            row[f"n_{name}"] = len(xs)
        rows.append(row)
    return rows


# ---------- 라벨링 HTML ----------

_CSS = """
:root { --bg:#fafaf9; --fg:#1c1917; --muted:#57534e; --line:#d6d3d1; --card:#ffffff; --accent:#1d4ed8; }
@media (prefers-color-scheme: dark) { :root { --bg:#1c1917; --fg:#f5f5f4; --muted:#a8a29e; --line:#44403c; --card:#292524; --accent:#93c5fd; } }
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--fg); font:15px/1.5 -apple-system, "Apple SD Gothic Neo", "Noto Sans KR", sans-serif; }
header { position:sticky; top:0; z-index:2; background:var(--bg); border-bottom:1px solid var(--line); padding:10px 16px; display:flex; flex-wrap:wrap; gap:8px 16px; align-items:center; }
header h1 { font-size:16px; margin:0; }
header input { font:inherit; padding:4px 8px; border:1px solid var(--line); border-radius:6px; background:var(--card); color:var(--fg); width:9em; }
button { font:inherit; padding:5px 12px; border:1px solid var(--accent); color:var(--accent); background:transparent; border-radius:6px; cursor:pointer; }
main { padding:16px; max-width:1400px; margin:0 auto; }
.profile { background:var(--card); border:1px solid var(--line); border-radius:10px; padding:12px 16px; margin-bottom:16px; }
.profile dt { font-weight:600; color:var(--muted); font-size:13px; } .profile dd { margin:0 0 6px; white-space:pre-wrap; }
details.guide { margin-bottom:16px; color:var(--muted); }
.card { background:var(--card); border:1px solid var(--line); border-radius:10px; padding:12px; margin-bottom:16px; display:grid; grid-template-columns: minmax(0,1.1fr) minmax(0,1fr); gap:12px; }
@media (max-width: 800px) { .card { grid-template-columns: 1fr; } }
.card img { width:100%; height:auto; border:1px solid var(--line); border-radius:6px; background:#fff; }
.meta { font-size:13px; color:var(--muted); margin-bottom:6px; }
pre { white-space:pre-wrap; word-break:break-word; margin:0; padding:8px; border:1px solid var(--line); border-radius:6px; max-height:320px; overflow:auto; font:13px/1.45 ui-monospace, Menlo, monospace; }
.grades { display:flex; gap:12px; flex-wrap:wrap; margin:10px 0 6px; } .grades label { cursor:pointer; }
.done { outline:2px solid var(--accent); outline-offset:-2px; }
.status { color:#b45309; font-size:13px; }
"""

_JS = r"""
(function () {
  const PID = document.body.dataset.profile;
  const PREFIX = "conflab-relevance:v1:" + PID + ":";
  const LAST = "conflab-last-annotator";
  const who = document.getElementById("annotator");
  const progress = document.getElementById("progress");
  const status = document.getElementById("status");
  const cards = Array.from(document.querySelectorAll(".card"));
  let state = {};
  function name() { return who.value.trim(); }
  function named() { return name() !== "" && name().toLowerCase() !== "anon"; }
  function key() { return PREFIX + name(); }
  function lock() {
    cards.forEach(function (c) { c.querySelectorAll("input").forEach(function (e) { e.disabled = !named(); }); });
    status.textContent = named() ? "" : "판정자 이름을 먼저 입력하세요 (이름별로 따로 저장됩니다)";
  }
  function load() {
    state = {};
    if (named()) { try { state = JSON.parse(localStorage.getItem(key()) || "{}"); } catch (e) { state = {}; } }
    cards.forEach(function (c) {
      const s = state[c.dataset.unit] || {};
      c.querySelectorAll("input[type=radio]").forEach(function (r) { r.checked = (s.grade !== undefined && r.value === String(s.grade)); });
      c.classList.toggle("done", s.grade !== undefined);
    });
    lock();
    count();
  }
  function save() {
    try { localStorage.setItem(key(), JSON.stringify(state)); }
    catch (e) { status.textContent = "브라우저에 저장하지 못했습니다. 페이지를 닫기 전에 CSV를 저장하세요"; }
    count();
  }
  function count() {
    const n = cards.filter(function (c) { return (state[c.dataset.unit] || {}).grade !== undefined; }).length;
    progress.textContent = n + " / " + cards.length + " 판정";
  }
  cards.forEach(function (c) {
    c.querySelectorAll("input[type=radio]").forEach(function (r) {
      r.addEventListener("change", function () {
        if (!named()) { lock(); return; }
        state[c.dataset.unit] = { grade: Number(r.value), at: new Date().toISOString() };
        c.classList.add("done");
        save();
      });
    });
  });
  try { who.value = localStorage.getItem(LAST) || ""; } catch (e) {}
  who.addEventListener("change", function () { try { localStorage.setItem(LAST, name()); } catch (e) {} load(); });
  function csvCell(v) { v = String(v == null ? "" : v); return /[",\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; }
  document.getElementById("export").addEventListener("click", function () {
    if (!named()) { lock(); who.focus(); return; }
    const rows = [["profile_id", "unit_id", "grade", "annotator", "labeled_at"]];
    cards.forEach(function (c) { const s = state[c.dataset.unit]; if (s && s.grade !== undefined) rows.push([PID, c.dataset.unit, s.grade, name(), s.at || ""]); });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([rows.map(function (r) { return r.map(csvCell).join(","); }).join("\n") + "\n"], { type: "text/csv" }));
    a.download = "relevance_" + PID + "_" + name() + ".csv"; document.body.appendChild(a); a.click(); a.remove();
  });
  load();
})();
"""


def _card(unit_id: str, slide: dict, members: list[str], talk_title: str, img_src: str | None, text: str) -> str:
    uid = html.escape(unit_id)
    img = f'<img loading="lazy" src="{html.escape(img_src)}" alt="{uid}">' if img_src else "<p>(이미지 없음)</p>"
    extra = f" · 애니메이션 단계 {len(members)}장 중 대표" if len(members) > 1 else ""
    ocr = " · OCR 포함" if "ocr" in (slide.get("fields") or {}) else ""
    radios = "".join(
        f'<label title="{html.escape(desc)}"><input type="radio" name="g-{uid}" value="{g}"> {html.escape(label)}</label>'
        for g, label, desc in GRADES
    )
    return (
        f'<section class="card" data-unit="{uid}"><div>{img}</div><div>'
        f'<div class="meta"><b>{html.escape(talk_title)}</b><br>{uid}{html.escape(extra)}{html.escape(ocr)}</div>'
        f"<pre>{html.escape(text) or '(비어 있음)'}</pre>"
        f'<div class="grades">{radios}</div></div></section>'
    )


def build_relevance_html(profile: dict, unit_ids: list[str], slides_by_id: dict[str, dict], members: dict[str, list[str]],
                         titles: dict[str, str], texts: dict[str, str], extracted_dir: Path, out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cards = []
    for uid in unit_ids:
        s = slides_by_id[uid]
        src = None
        if s.get("image"):
            src = Path(os.path.relpath(extracted_dir / s["deck_id"] / s["image"], out_path.parent)).as_posix()
        cards.append(_card(uid, s, members.get(uid, [uid]), titles.get(s["deck_id"], s["deck_id"]), src, texts.get(uid, "")))
    pid = html.escape(profile["profile_id"])
    guide = "".join(f"<li><b>{html.escape(l)}</b>: {html.escape(d)}</li>" for _, l, d in GRADES)
    prof = (
        f"<dl class=\"profile\"><dt>연구 주제</dt><dd>{html.escape(profile['topic'])}</dd>"
        f"<dt>현재 해결하려는 문제</dt><dd>{html.escape(profile['problem'])}</dd>"
        f"<dt>관심 키워드</dt><dd>{html.escape(', '.join(profile['keywords']))}</dd></dl>"
    )
    doc = f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>검색 관련도 라벨 {pid}</title><style>{_CSS}</style></head>
<body data-profile="{pid}"><header><h1>검색 관련도 라벨 · {pid}</h1>
<label>판정자 <input id="annotator" placeholder="이름"></label><span id="progress"></span>
<button id="export">라벨 CSV 저장</button><span id="status" class="status"></span></header>
<main>{prof}<details class="guide" open><summary>판정 기준 (슬라이드 {len(unit_ids)}장, 순서는 무작위, 어느 검색 방식이 찾았는지는 숨김)</summary>
<p>질문: "위 연구 프로필을 가진 사람에게 이 슬라이드가 얼마나 도움이 되는가?" 슬라이드 한 장만 보고 판단합니다.</p><ul>{guide}</ul>
<p>CSV는 <code>eval/labels/</code>에 커밋합니다 (슬라이드 ID와 등급만 들어감). 이 HTML은 슬라이드 내용을 담고 있어 커밋하지 않습니다.</p></details>
{''.join(cards)}</main><script>{_JS}</script></body></html>
"""
    out_path.write_text(doc, encoding="utf-8")
    return out_path
