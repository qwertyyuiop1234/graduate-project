"""Stand-in for the research-connection pipeline until the real one exists.

It returns the fixed example from the mockup (fictional data, AGENTS.md §11) and
saves it through conflab_db like a real result would be saved. It still obeys the
data rules: slide text comes only from material.ai_usable_slides (the AI gate),
and a fact is marked verified only if its quote really appears in the cited slide.
"""
import sqlite3

from conflab_db import analysis, material

MODEL_ID = "mock-fixture"

# Keyed by talk title. Pages are slide numbers in the talk's material.
FIXTURES: dict[str, list[dict]] = {
    "Prefix 공유 에이전트를 위한 KV cache 재사용 스케줄링": [
        {"kind": "fact", "text": "공유 prefix가 길수록 TTFT가 크게 줄어든다 (0 → 8K에서 820ms → 270ms, 가상).",
         "evidence": [(6, "0: 820, 1K: 610, 4K: 370, 8K: 270")]},
        {"kind": "fact", "text": "요청마다 prefix 순서가 다르면 캐시 적중에 실패한다.",
         "evidence": [(3, "요청마다 prefix 순서가 달라 캐시 적중에 실패")]},
        {"kind": "fact", "text": "측정 환경은 vLLM 기반, 단일 A100 80GB다.",
         "evidence": [(5, "vLLM 기반 구현, 단일 A100 80GB")]},
        {"kind": "idea", "pages": [3, 4],
         "text": "skill schema에서 모든 skill이 공유하는 지시문·도구 설명을 앞쪽에 고정된 순서로 두고, "
                 "skill별 내용은 뒤에 붙이면 prefix 적중률을 높일 수 있다."},
        {"kind": "condition", "pages": [5, 8],
         "text": "발표는 단일 GPU·vLLM 기준이다. 멀티 GPU나 다른 서빙 엔진에서는 수치를 그대로 옮길 수 없다."},
        {"kind": "condition", "pages": [7],
         "text": "skill마다 공통 부분이 짧으면 효과가 작을 수 있다 (짧은 prefix에서 효과가 작다는 결과)."},
        {"kind": "follow_up", "pages": [],
         "text": "skill 2–3개로 schema 필드 순서만 바꾼 두 버전을 만들어, 같은 엔진에서 TTFT와 적중률을 비교한다."},
        {"kind": "condition", "pages": [], "gap": True,
         "text": "메모리 사용량 수치는 자료에 없음 → 메모리 측면 판단은 근거 부족"},
    ],
}


def run(conn: sqlite3.Connection, user_id: int, talk: dict, *, include_notes: bool) -> int | None:
    """Create an analysis for this user and talk. Returns None if the AI gate refuses the talk."""
    gate = material.ai_usable_material(conn, talk["id"], viewer_id=user_id)  # 화면이 보여 주는 자료와 같은 자료
    if gate["reason"] is not None:
        return None
    by_page = {s["page_no"]: s for s in gate["slides"]}
    items = []
    for f in FIXTURES.get(talk["title"], []):
        if f["kind"] == "fact":
            evidence, verified = [], True
            for page, quote in f["evidence"]:
                s = by_page.get(page)
                if s is None:
                    continue
                evidence.append({"slide_id": s["slide_id"], "quote": quote})
                verified &= any(quote in p["text"] for p in s["parts"])
            if not evidence:
                continue
            items.append({"kind": "fact", "text": f["text"], "evidence": evidence,
                          "evidence_status": "verified" if verified else "insufficient"})
        else:
            items.append({"kind": f["kind"], "text": f["text"],
                          "evidence_status": "insufficient" if f.get("gap") else "unverified",
                          "slide_ids": [by_page[p]["slide_id"] for p in f["pages"] if p in by_page]})
    return analysis.save_analysis(conn, user_id, talk["id"], gen_mode="a", model_id=MODEL_ID,
                                  items=items, included_notes=include_notes)
