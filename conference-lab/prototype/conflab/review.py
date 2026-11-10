"""추출 품질 라벨링용 로컬 HTML (슬라이드 PNG와 추출 텍스트를 나란히).

- 라벨은 브라우저 localStorage에 판정자 이름별로 임시 저장하고, CSV로 내보낸다.
  이름을 넣어야 입력할 수 있고, 마지막 이름은 브라우저에 기억한다 (새로고침해도 라벨이 갈라지지 않게).
  라벨 CSV(slide_id, label, note)는 eval/labels/에 커밋한다. 그래서 메모 칸에는 문제 유형만 적고
  슬라이드 문장은 옮기지 않는다 (화면에도 안내).
- 손 전사는 슬라이드 내용 그대로라 커밋하지 않는다. JSONL로 따로 내보내 data.nosync/에 둔다.
- 이 HTML은 슬라이드 이미지·텍스트를 담으므로 data.nosync/reports/에만 만든다.
"""

from __future__ import annotations

import html
import os
from pathlib import Path

LABEL_GUIDE = [
    ("ok", "OK", "화면의 글자(제목·본문·표·그림 속 글자 중 내용 전달에 필요한 것)가 빠짐없이, 읽을 수 있는 순서로 추출됨"),
    ("partial", "부분", "일부가 빠졌거나 순서가 섞였거나 OCR 오탈자가 있지만, 핵심 내용은 남아 있음"),
    ("fail", "실패", "핵심 내용이 빠졌거나 읽을 수 없음"),
]

_CSS = """
:root { --bg:#fafaf9; --fg:#1c1917; --muted:#57534e; --line:#d6d3d1; --card:#ffffff; --accent:#1d4ed8; --warn:#b45309; --bad:#b91c1c; }
@media (prefers-color-scheme: dark) { :root { --bg:#1c1917; --fg:#f5f5f4; --muted:#a8a29e; --line:#44403c; --card:#292524; --accent:#93c5fd; --warn:#fbbf24; --bad:#fca5a5; } }
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--fg); font:15px/1.5 -apple-system, "Apple SD Gothic Neo", "Noto Sans KR", sans-serif; }
header { position:sticky; top:0; z-index:2; background:var(--bg); border-bottom:1px solid var(--line); padding:10px 16px; display:flex; flex-wrap:wrap; gap:8px 16px; align-items:center; }
header h1 { font-size:16px; margin:0; }
header input { font:inherit; padding:4px 8px; border:1px solid var(--line); border-radius:6px; background:var(--card); color:var(--fg); width:9em; }
button { font:inherit; padding:5px 12px; border:1px solid var(--accent); color:var(--accent); background:transparent; border-radius:6px; cursor:pointer; }
main { padding:16px; max-width:1400px; margin:0 auto; }
details.guide { margin-bottom:16px; color:var(--muted); }
.card { background:var(--card); border:1px solid var(--line); border-radius:10px; padding:12px; margin-bottom:16px; display:grid; grid-template-columns: minmax(0,1.1fr) minmax(0,1fr); gap:12px; }
@media (max-width: 800px) { .card { grid-template-columns: 1fr; } }
.card img { width:100%; height:auto; border:1px solid var(--line); border-radius:6px; background:#fff; }
.meta { font-size:13px; color:var(--muted); margin-bottom:6px; }
.status-low_text { color:var(--warn); } .status-extraction_failed { color:var(--bad); }
.field h3 { font-size:13px; margin:8px 0 2px; color:var(--muted); font-weight:600; }
.field pre { white-space:pre-wrap; word-break:break-word; margin:0; padding:8px; border:1px solid var(--line); border-radius:6px; max-height:320px; overflow:auto; font:13px/1.45 ui-monospace, Menlo, monospace; }
.labels { display:flex; gap:12px; flex-wrap:wrap; margin:10px 0 6px; }
.labels label { cursor:pointer; }
.note { width:100%; font:inherit; padding:4px 8px; border:1px solid var(--line); border-radius:6px; background:var(--card); color:var(--fg); }
textarea { width:100%; min-height:120px; font:13px/1.45 ui-monospace, Menlo, monospace; padding:6px; border:1px solid var(--line); border-radius:6px; background:var(--card); color:var(--fg); }
.done { outline:2px solid var(--accent); outline-offset:-2px; }
.status { color:var(--warn); font-size:13px; }
"""

_JS = r"""
(function () {
  const PREFIX = "conflab-extraction-labels:v1:";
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
    cards.forEach(function (c) { c.querySelectorAll("input, textarea").forEach(function (e) { e.disabled = !named(); }); });
    status.textContent = named() ? "" : "판정자 이름을 먼저 입력하세요 (이름별로 따로 저장됩니다)";
  }
  function load() {
    state = {};
    if (named()) { try { state = JSON.parse(localStorage.getItem(key()) || "{}"); } catch (e) { state = {}; } }
    cards.forEach(function (c) {
      const id = c.dataset.slide, s = state[id] || {};
      c.querySelectorAll("input[type=radio]").forEach(function (r) { r.checked = (r.value === s.label); });
      c.querySelector(".note").value = s.note || "";
      c.querySelector("textarea").value = s.transcript || "";
      c.classList.toggle("done", !!s.label);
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
    const n = cards.filter(function (c) { return (state[c.dataset.slide] || {}).label; }).length;
    progress.textContent = n + " / " + cards.length + " 라벨";
  }
  cards.forEach(function (c) {
    const id = c.dataset.slide;
    function upd(field, value) {
      if (!named()) { lock(); return; }
      state[id] = Object.assign({}, state[id] || {}, { [field]: value, at: new Date().toISOString() });
      c.classList.toggle("done", !!state[id].label);
      save();
    }
    c.querySelectorAll("input[type=radio]").forEach(function (r) { r.addEventListener("change", function () { upd("label", r.value); }); });
    c.querySelector(".note").addEventListener("input", function (e) { upd("note", e.target.value); });
    c.querySelector("textarea").addEventListener("input", function (e) { upd("transcript", e.target.value); });
  });
  try { who.value = localStorage.getItem(LAST) || ""; } catch (e) {}
  who.addEventListener("change", function () { try { localStorage.setItem(LAST, name()); } catch (e) {} load(); });
  function download(name, text, type) {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([text], { type: type }));
    a.download = name; document.body.appendChild(a); a.click(); a.remove();
  }
  function csvCell(v) { v = String(v == null ? "" : v); return /[",\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; }
  document.getElementById("export-labels").addEventListener("click", function () {
    if (!named()) { lock(); who.focus(); return; }
    const name = who.value.trim();
    const rows = [["slide_id", "label", "note", "annotator", "labeled_at"]];
    cards.forEach(function (c) { const s = state[c.dataset.slide]; if (s && s.label) rows.push([c.dataset.slide, s.label, s.note || "", name, s.at || ""]); });
    download("extraction_labels_" + name + ".csv", rows.map(function (r) { return r.map(csvCell).join(","); }).join("\n") + "\n", "text/csv");
  });
  document.getElementById("export-transcripts").addEventListener("click", function () {
    if (!named()) { lock(); who.focus(); return; }
    const name = who.value.trim();
    const lines = [];
    cards.forEach(function (c) { const s = state[c.dataset.slide]; if (s && s.transcript && s.transcript.trim()) lines.push(JSON.stringify({ slide_id: c.dataset.slide, annotator: name, text: s.transcript })); });
    download("extraction_transcripts_" + name + ".jsonl", lines.join("\n") + (lines.length ? "\n" : ""), "application/x-ndjson");
  });
  load();
})();
"""


def _field_html(name: str, f: dict) -> str:
    extra = []
    if name == "ocr" and f.get("mean_conf") is not None:
        extra.append(f"평균 신뢰도 {f['mean_conf']}")
    head = f"{name} · {f.get('tier', '')} · {f.get('words', 0)}단어" + (" · " + ", ".join(extra) if extra else "")
    return f'<div class="field"><h3>{html.escape(head)}</h3><pre>{html.escape(f.get("text", "")) or "(비어 있음)"}</pre></div>'


def _card(slide: dict, img_src: str | None) -> str:
    sid = html.escape(slide["slide_id"])
    title = html.escape((slide.get("title") or {}).get("text") or "(제목 추정 없음)")
    flags = ", ".join(slide.get("flags", [])) or "-"
    status = html.escape(slide["status"])
    img = f'<img loading="lazy" src="{html.escape(img_src)}" alt="{sid}">' if img_src else "<p>(이미지 없음)</p>"
    fields = "".join(_field_html(n, slide["fields"][n]) for n in ("text_layer", "pptx", "ocr", "notes") if n in slide["fields"])
    radios = "".join(
        f'<label title="{html.escape(desc)}"><input type="radio" name="l-{sid}" value="{code}"> {html.escape(text)}</label>'
        for code, text, desc in LABEL_GUIDE
    )
    return (
        f'<section class="card" data-slide="{sid}"><div>{img}</div><div>'
        f'<div class="meta"><b>{sid}</b> · <span class="status-{status}">{status}</span> · flags: {html.escape(flags)}</div>'
        f"<div><b>{title}</b></div>{fields}"
        f'<div class="labels">{radios}</div>'
        f'<input class="note" type="text" placeholder="메모: 문제 유형만 (예: 순서 섞임, 표 누락, OCR 오탈자). 슬라이드 문장은 적지 않음">'
        f'<details><summary>전사 (선택, 단어 재현율용)</summary><textarea placeholder="슬라이드 화면의 글자를 그대로 입력"></textarea></details>'
        f"</div></section>"
    )


def build_review(slides: list[dict], extracted_dir: Path, out_path: Path, title: str = "추출 품질 라벨") -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cards = []
    for s in slides:
        src = None
        if s.get("image"):
            img = extracted_dir / s["deck_id"] / s["image"]
            src = Path(os.path.relpath(img, out_path.parent)).as_posix()
        cards.append(_card(s, src))
    guide = "".join(f"<li><b>{html.escape(t)}</b>: {html.escape(d)}</li>" for _, t, d in LABEL_GUIDE)
    doc = f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title><style>{_CSS}</style></head>
<body><header><h1>{html.escape(title)}</h1>
<label>판정자 <input id="annotator" placeholder="이름"></label><span id="progress"></span>
<button id="export-labels">라벨 CSV 저장</button><button id="export-transcripts">전사 JSONL 저장</button><span id="status" class="status"></span></header>
<main><details class="guide"><summary>판정 기준 (슬라이드 {len(slides)}장, 시스템 정보 없이 화면과 추출 텍스트만 비교)</summary><ul>{guide}</ul>
<p>라벨 CSV는 <code>eval/labels/</code>에 커밋합니다. 그래서 메모에는 문제 유형만 적고 슬라이드 문장은 옮기지 않습니다. 전사 JSONL은 슬라이드 내용이라 <code>prototype/data.nosync/labels/</code>에만 둡니다.</p></details>
{''.join(cards)}</main><script>{_JS}</script></body></html>
"""
    out_path.write_text(doc, encoding="utf-8")
    return out_path
