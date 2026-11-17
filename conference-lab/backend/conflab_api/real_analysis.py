"""Serve the offline pipeline result for the real demo talk (prepared_analysis).

The prototype pipeline (prototype/conflab: retrieval → Gemini generation → quote check +
MiniCheck) ran offline; its verified result is stored per talk. When the user asks for an
analysis of that talk, we save it like a fresh one. The AI gate still applies: if the
material is not allowed for AI or a cited slide is not usable, that evidence is dropped,
and a fact left without evidence is not shown as a fact.
"""
import sqlite3

from conflab_db import analysis, demo, material, personal

from . import mock_analysis

KINDS = {"fact", "idea", "condition", "follow_up"}


PROFILE_NOTICE = "이 결과는 지금의 연구 프로필이 아니라 테스트 프로필로 미리 만든 것임. 프로필에 맞춘 결과는 다시 생성해야 함."
LIVE_NOTICE = "이 결과는 지금과 다른 연구 프로필로 만든 것임. 다시 분석하면 지금 프로필로 만든다."


def profile_notice(conn: sqlite3.Connection, user_id: int, talk_id: int) -> str | None:
    """미리 만든 결과를 만든 프로필과 지금 사용자의 프로필이 다르면 안내 문구 (화면 맨 위에 표시)."""
    prep = demo.prepared(conn, talk_id)
    snap = (prep or {}).get("profile")
    if not snap:
        return None
    mine = personal.get_profile(conn, user_id, user_id)
    return None if personal.same_profile(mine, snap) else PROFILE_NOTICE


def source_of(a: dict) -> str:
    """live = 작업자가 지금 프로필로 만든 결과, prepared = 오프라인 파이프라인 결과, example = 목업 예시 (가상)."""
    if a.get("profile") is not None:
        return "live"
    return "example" if a.get("model_id") == mock_analysis.MODEL_ID else "prepared"


def result_notice(conn: sqlite3.Connection, user_id: int, a: dict) -> str | None:
    """결과 맨 위 안내: 결과를 만든 프로필이 지금 프로필과 다르면."""
    src = source_of(a)
    if src == "live":
        mine = personal.get_profile(conn, user_id, user_id)
        return None if personal.same_profile(mine, a["profile"]) else LIVE_NOTICE
    if src == "prepared":
        return profile_notice(conn, user_id, a["talk_id"])
    return None


def run(conn: sqlite3.Connection, user_id: int, talk: dict, *, include_notes: bool):
    """Analysis id, None if the AI gate refuses, or NotImplemented if this talk has no prepared result."""
    prep = demo.prepared(conn, talk["id"])
    if prep is None:
        return NotImplemented
    gate = material.ai_usable_material(conn, talk["id"], viewer_id=user_id)  # 화면이 보여 주는 자료와 같은 자료
    if gate["reason"] is not None:
        return None
    by_page = {s["page_no"]: s["slide_id"] for s in gate["slides"]}
    items = []
    for it in prep.get("items", []):
        if it.get("kind") not in KINDS:
            continue
        if it["kind"] == "fact":
            cited = [e for e in it.get("evidence", []) if e.get("quote")]
            evidence = [{"slide_id": by_page[e["page_no"]], "quote": e["quote"]} for e in cited if e.get("page_no") in by_page]
            if not evidence:
                continue
            status = it.get("evidence_status") if it.get("evidence_status") in ("verified", "insufficient") else "insufficient"
            if len(evidence) < len(cited):  # 게이트가 근거 일부를 뺐으면 남은 근거만으로는 확인되지 않은 것
                status = "insufficient"
            items.append({"kind": "fact", "text": it["text"], "evidence": evidence, "evidence_status": status})
        else:
            pages = [p for p in dict.fromkeys(it.get("pages", [])) if p in by_page]
            items.append({"kind": it["kind"], "text": it["text"], "evidence_status": "unverified",
                          "slide_ids": [by_page[p] for p in pages]})
    # 미리 만든 결과는 슬라이드 노트를 쓰지 않았다. 사용자가 노트 포함을 골라도 기록은 사실대로 "제외"로 남긴다.
    return analysis.save_analysis(conn, user_id, talk["id"], gen_mode=prep["gen_mode"], model_id=prep["model_id"],
                                  items=items, included_notes=False)
