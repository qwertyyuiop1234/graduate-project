"""결과 리포트 HTML (prototype-spec §1·§5, midterm-plan R3).

- analysis_<profile>.html: 덱마다 조건별 결과. fact는 근거 상태(근거 확인됨 / 근거 부족 / OCR)와 근거 슬라이드
  (이미지 + 인용 표시)를 같이 보여 준다. 제안 항목은 "AI 제안 · 연구자 검토 필요"로 구분한다 (AGENTS §4.4).
- worked_example_<profile>_<deck>.html: 슬라이드 한 장을 끝까지 따라간다.
  ① 슬라이드 이미지 ② 추출 JSON(필드별 출처) ③ 질의별 검색 순위 ④ 근거 문장 표시 ⑤ 생성 JSON
  ⑥ 검증 결과 ⑦ 프로필 주인의 평가 코멘트 (data.nosync/worked_example/<profile>_<deck>.md, 없으면 "아직 없음").
덱 내용이 들어 있으므로 data.nosync/reports/에만 만든다.
"""

from __future__ import annotations

import html
import json
import os
from pathlib import Path

from .textutil import highlight, slide_fields

COND_NAMES = {"B0": "B0 범용 사용 (지시문 없음)", "B2_notebooklm": "B2 NotebookLM (고정 스크립트)",
              "B2_chatgpt": "B2 ChatGPT Projects (고정 스크립트)",
              "B1": "B1 스키마 + 지시문 (검증 없음)",
              "ours_a": "Ours (a) 검색한 슬라이드만", "ours_b": "Ours (b) 덱 전체 + 검색 힌트"}


def result_path(out_dir: Path, pid: str, deck_id: str, condition: str, sample: int) -> Path:
    return out_dir / pid / deck_id / condition / f"s{sample}.json"


def save(record: dict, out_dir: Path) -> Path:
    path = result_path(out_dir, record["profile_id"], record["deck_id"], record["condition"], record["sample"])
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)
    return path


def load_results(out_dir: Path) -> list[dict]:
    if not out_dir.exists():
        return []
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(out_dir.glob("*/*/*/s*.json"))]


_CSS = """
:root { --bg:#fafaf9; --fg:#1c1917; --muted:#57534e; --line:#d6d3d1; --card:#ffffff; --accent:#1d4ed8; --ok:#15803d; --warn:#b45309; --mark:#fde68a; --ai:#6d28d9; }
@media (prefers-color-scheme: dark) { :root { --bg:#1c1917; --fg:#f5f5f4; --muted:#a8a29e; --line:#44403c; --card:#292524; --accent:#93c5fd; --ok:#86efac; --warn:#fbbf24; --mark:#854d0e; --ai:#c4b5fd; } }
* { box-sizing:border-box; } body { margin:0; background:var(--bg); color:var(--fg); font:15px/1.55 -apple-system, "Apple SD Gothic Neo", "Noto Sans KR", sans-serif; }
main { padding:16px; max-width:1200px; margin:0 auto; } h1 { font-size:20px; } h2 { font-size:18px; margin-top:28px; } h3 { font-size:16px; margin:18px 0 6px; }
.card { background:var(--card); border:1px solid var(--line); border-radius:10px; padding:12px 14px; margin:10px 0; }
.chip { display:inline-block; font-size:12px; padding:1px 8px; border-radius:999px; border:1px solid currentColor; margin-right:6px; }
.ok { color:var(--ok); } .warn { color:var(--warn); } .ai { color:var(--ai); } .muted { color:var(--muted); font-size:13px; }
.ev { display:grid; grid-template-columns: 200px 1fr; gap:10px; margin-top:6px; } @media (max-width:700px) { .ev { grid-template-columns:1fr; } }
.ev img { width:100%; border:1px solid var(--line); border-radius:6px; background:#fff; }
pre { white-space:pre-wrap; word-break:break-word; margin:0; padding:8px; border:1px solid var(--line); border-radius:6px; font:13px/1.45 ui-monospace, Menlo, monospace; max-height:340px; overflow:auto; }
mark { background:var(--mark); color:inherit; } table { border-collapse:collapse; } td, th { border:1px solid var(--line); padding:4px 8px; font-size:13px; text-align:left; }
.step { border-left:4px solid var(--accent); padding-left:12px; margin:22px 0; } .big img { max-width:100%; border:1px solid var(--line); border-radius:8px; background:#fff; }
.banner { background:var(--card); border:1px dashed var(--line); padding:8px 12px; border-radius:8px; font-size:13px; }
"""


def _rel(path: Path, out_path: Path) -> str:
    return Path(os.path.relpath(path, out_path.parent)).as_posix()


def _status_chip(fact: dict) -> str:
    st = fact.get("evidence_status")
    chips = []
    if st == "verified":
        chips.append('<span class="chip ok">근거 확인됨</span>')
    elif st == "insufficient":
        chips.append('<span class="chip warn">근거 부족</span>')
    if fact.get("ocr"):
        chips.append('<span class="chip warn">OCR</span>')
    return "".join(chips)


def _evidence_html(fact: dict, slides_by_id: dict[str, dict], extracted: Path, out_path: Path) -> str:
    rows = []
    for ev in fact.get("evidence") or []:
        s = slides_by_id.get(ev.get("slide_id"))
        if not s:
            rows.append(f'<div class="muted">{html.escape(str(ev.get("slide_id")))}: 없는 슬라이드</div>')
            continue
        img = f'<img loading="lazy" src="{html.escape(_rel(extracted / s["deck_id"] / s["image"], out_path))}" alt="">' if s.get("image") else ""
        body = "\n".join(slide_fields(s).values())
        rows.append(f'<div class="ev"><div>{img}<div class="muted">{html.escape(s["slide_id"])}</div></div>'
                    f'<pre>{highlight(body, ev.get("quote", ""))}</pre></div>')
    return "".join(rows)


def _reasons(fact: dict) -> str:
    v = fact.get("verification") or {}
    bits = []
    if v.get("minicheck") is not None:
        bits.append(f"MiniCheck {v['minicheck']:.2f}")
    if (v.get("judge") or {}).get("verdict"):
        bits.append(f"판정 {v['judge']['verdict']}")
    if v.get("reasons"):
        bits.append("사유: " + ", ".join(v["reasons"]))
    return f'<div class="muted">{html.escape(" · ".join(bits))}</div>' if bits else ""


def render_record(rec: dict, slides_by_id: dict[str, dict], extracted: Path, out_path: Path, show_evidence: bool = True) -> str:
    out = rec["output"]
    if "free_text" in out:
        return f"<pre>{html.escape(out['free_text'])}</pre>"
    parts = ["<h3>발표 내용 (사실)</h3>"]
    for f in out.get("facts", []):
        parts.append(f'<div class="card">{_status_chip(f)}<b>{html.escape(f.get("text", ""))}</b>'
                     f'<div class="muted">{html.escape(f.get("claim_en", ""))}</div>{_reasons(f)}'
                     + (_evidence_html(f, slides_by_id, extracted, out_path) if show_evidence else "") + "</div>")
    if not out.get("facts"):
        parts.append('<div class="muted">(근거 있는 사실 없음)</div>')
    for key, title in (("ideas", "적용 아이디어"), ("conditions", "조건·가정"), ("follow_ups", "후속 확인")):
        parts.append(f"<h3>{title} <span class='chip ai'>AI 제안 · 연구자 검토 필요</span></h3><ul>")
        for x in out.get(key, []):
            sids = ", ".join(s.split("/")[-1] for s in x.get("slide_ids", []))
            parts.append(f"<li>{html.escape(x.get('text', ''))} <span class='muted'>{html.escape(sids)}</span></li>")
        parts.append("</ul>")
    return "".join(parts)


def build_analysis_report(profile: dict, records: list[dict], slides_by_id: dict[str, dict], titles: dict[str, str],
                          extracted: Path, out_path: Path, real_data_note: str) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    by_deck: dict[str, list[dict]] = {}
    for r in records:
        by_deck.setdefault(r["deck_id"], []).append(r)
    sections = []
    for deck, recs in sorted(by_deck.items()):
        recs.sort(key=lambda r: (list(COND_NAMES).index(r["condition"]), r["sample"]))
        body = []
        for r in recs:
            meta = f'{r["model"]} {r.get("model_version") or ""} · {r["created_at"]} · prompt {r["prompt_sha"]}'
            note = ('<div class="banner">B1은 사용자 화면에 검증 없이 나가는 조건이다. 아래 근거 표시는 평가용 검증기 결과다.</div>'
                    if r["condition"] == "B1" and "verification" in r else "")
            body.append(f'<details{" open" if r["sample"] == 0 else ""}><summary><b>{html.escape(COND_NAMES[r["condition"]])}</b> · 표본 {r["sample"]}'
                        f' <span class="muted">{html.escape(meta)}</span></summary>{note}{render_record(r, slides_by_id, extracted, out_path)}</details>')
        sections.append(f"<h2>{html.escape(titles.get(deck, deck))}</h2>{''.join(body)}")
    doc = f"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>연구 연결 결과 {html.escape(profile['profile_id'])}</title><style>{_CSS}</style></head><body><main>
<h1>연구 연결 결과 · {html.escape(profile['profile_id'])}</h1><div class="banner">{html.escape(real_data_note)}</div>
<div class="card"><b>연구 주제</b> {html.escape(profile['topic'])}<br><b>해결하려는 문제</b> {html.escape(profile['problem'])}<br>
<b>관심 키워드</b> {html.escape(', '.join(profile['keywords']))}</div>{''.join(sections)}</main></body></html>"""
    out_path.write_text(doc, encoding="utf-8")
    return out_path


def pick_fact(record: dict, index: int | None = None) -> tuple[int, dict] | None:
    facts = record["output"].get("facts", [])
    if index is not None:
        return (index, facts[index]) if 0 <= index < len(facts) else None
    for i, f in enumerate(facts):
        if f.get("evidence_status") == "verified":
            return i, f
    return (0, facts[0]) if facts else None


def build_worked_example(profile: dict, record: dict, fact_index: int, slides_by_id: dict[str, dict], titles: dict[str, str],
                         runs: dict, extracted: Path, comment: str | None, out_path: Path, real_data_note: str) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fact = record["output"]["facts"][fact_index]
    ev = (fact.get("evidence") or [{}])[0]
    sid = ev.get("slide_id")
    s = slides_by_id[sid]
    img = f'<img src="{html.escape(_rel(extracted / s["deck_id"] / s["image"], out_path))}" alt="">' if s.get("image") else ""
    extraction = {k: s[k] for k in ("slide_id", "status", "title", "flags", "near_dup_prev") if k in s}
    extraction["fields"] = {n: {k: v for k, v in f.items()} for n, f in (s.get("fields") or {}).items()}
    # ③ 검색 순위: 전체 덱(20개) 대상 검색 실행에서 이 슬라이드의 순위
    rank_rows = []
    pid = profile["profile_id"]
    for (kind, system, qtype, rp), ranked in sorted(runs.items()):
        if kind != "slide" or rp != pid:
            continue
        ids = [u for u, _ in ranked]
        r = ids.index(sid) + 1 if sid in ids else None
        score = dict(ranked).get(sid)
        rank_rows.append(f"<tr><td>{qtype}</td><td>{system}</td><td>{r if r else f'{len(ids)}위 밖'}</td>"
                         f"<td>{'' if score is None else f'{score:.4f}'}</td></tr>")
    deck_rank = record.get("retrieved") or []
    deck_rank_txt = (f"덱 안 검색(질의 {record.get('retrieval_qtype')}, rrf_all+rerank): "
                     + (f"{deck_rank.index(sid) + 1}위 / 상위 {len(deck_rank)}개에 포함" if sid in deck_rank else "상위 목록 밖"))
    body = "\n".join(slide_fields(s).values())
    v = fact.get("verification") or {}
    other_ideas = [x for k in ("ideas", "conditions", "follow_ups") for x in record["output"].get(k, []) if sid in x.get("slide_ids", [])]
    ideas_html = "".join(f"<li>{html.escape(x['text'])}</li>" for x in other_ideas) or "<li class='muted'>(이 슬라이드를 근거로 든 제안 없음)</li>"
    doc = f"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Worked example {html.escape(sid)}</title><style>{_CSS}</style></head><body><main>
<h1>Worked example · 슬라이드 한 장을 끝까지</h1><div class="banner">{html.escape(real_data_note)}</div>
<p class="muted">프로필 {html.escape(pid)} · {html.escape(titles.get(s['deck_id'], s['deck_id']))} · 조건 {html.escape(COND_NAMES[record['condition']])} · 표본 {record['sample']} · {html.escape(record['model'])}</p>
<div class="step"><h2>① 슬라이드</h2><div class="big">{img}</div><div class="muted">{html.escape(sid)}</div></div>
<div class="step"><h2>② 추출 결과 (필드별 출처·등급)</h2><pre>{html.escape(json.dumps(extraction, ensure_ascii=False, indent=1))}</pre></div>
<div class="step"><h2>③ 프로필 질의별 검색 순위 (전체 {len(set(x['deck_id'] for x in slides_by_id.values()))}개 덱)</h2>
<table><tr><th>질의</th><th>검색 방식</th><th>순위</th><th>점수</th></tr>{''.join(rank_rows) or '<tr><td colspan=4>검색 실행 결과 없음 (make search)</td></tr>'}</table>
<p class="muted">{html.escape(deck_rank_txt)}</p></div>
<div class="step"><h2>④ 근거로 쓰인 문장</h2><pre>{highlight(body, ev.get('quote', ''))}</pre></div>
<div class="step"><h2>⑤ 생성 결과 (JSON)</h2><pre>{html.escape(json.dumps({k: fact[k] for k in ('text', 'claim_en', 'evidence') if k in fact}, ensure_ascii=False, indent=1))}</pre>
<h3>같은 슬라이드를 근거로 든 제안 <span class="chip ai">AI 제안 · 연구자 검토 필요</span></h3><ul>{ideas_html}</ul></div>
<div class="step"><h2>⑥ 검증</h2>{_status_chip(fact)}<pre>{html.escape(json.dumps(v, ensure_ascii=False, indent=1))}</pre></div>
<div class="step"><h2>⑦ 프로필 주인의 평가</h2>{f'<pre>{html.escape(comment)}</pre>' if comment else '<p class="muted">아직 없음. data.nosync/worked_example/' + html.escape(pid + '_' + s['deck_id']) + '.md에 적으면 여기에 나온다.</p>'}</div>
</main></body></html>"""
    out_path.write_text(doc, encoding="utf-8")
    return out_path
