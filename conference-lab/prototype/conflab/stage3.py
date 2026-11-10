"""기획 3단계 기능 둘 (AGENTS.md §1 사용 흐름 1·3단계, §4.8, §5 추천).

- summarize: 자료 기반 요약. 슬라이드 + 초록만 근거로 3–5문장, 문장마다 근거 슬라이드와 인용.
  인용은 코드 검사(verify.code_check)로 확인하고, 실패한 문장은 "근거 부족"으로 둔다.
  실제 발언·질의응답은 포함하지 않는다 (§4.8, 화면에 명시).
- recommend: 발표 순위(검색 결과의 kind=talk) 상위 N개에 추천 이유 한 문장. 이유가 든 slide_id는 그 덱에 있는지 확인한다.

모든 호출은 llm.GeminiClient(게이트·캐시)를 거친다.
"""

from __future__ import annotations

from .analyze import DeckInput
from .llm import GeminiClient, text_part
from .prompts import (RECOMMEND_SCHEMA, RECOMMEND_SYSTEM, SUMMARY_SCHEMA, SUMMARY_SYSTEM, profile_block, prompt_sha,
                      slides_block, talk_block)
from .verify import clean_slide_ids, code_check


def summarize(client: GeminiClient, deck: DeckInput, slides_by_id: dict[str, dict]) -> dict:
    user = "\n\n".join([talk_block(deck.title, deck.abstract), slides_block(deck.usable())])
    res = client.generate(purpose="summary", deck_ids=[deck.deck_id], profile_ids=[], parts=[text_part(user)],
                          system=SUMMARY_SYSTEM, schema=SUMMARY_SCHEMA, max_output_tokens=8192)
    sentences = []
    for s in (res.data or {}).get("sentences", []):
        ev = [{**e, "slide_id": str(e.get("slide_id") or "").strip()} for e in s.get("evidence") or []]
        check = code_check({"text": s.get("text", ""), "claim_en": "", "evidence": ev}, deck.deck_id, slides_by_id)
        sentences.append({"text": s.get("text", ""), "evidence": ev,
                          "evidence_status": "verified" if check.ok else "insufficient", "reasons": check.reasons})
    return {"deck_id": deck.deck_id, "sentences": sentences, "model": res.model, "model_version": res.model_version,
            "created_at": res.created_at, "prompt_sha": prompt_sha("summary"), "cached": res.cached,
            "note": "업로드된 발표자료와 초록만 근거로 요약함. 실제 발언·질의응답은 포함하지 않음."}


def recommend(client: GeminiClient, profile: dict, talk_order: list[str], decks: dict[str, DeckInput],
              top_slides: dict[str, list[str]], slides_by_id: dict[str, dict], n: int = 5) -> dict:
    """talk_order: 발표 순위(deck_id). top_slides: 덱마다 이 프로필 질의로 순위가 높은 slide_id."""
    items = []
    for rank, deck_id in enumerate(talk_order[:n], start=1):
        deck = decks[deck_id]
        text = dict(deck.usable())
        picked = [(sid, text[sid]) for sid in top_slides.get(deck_id, [])[:3] if sid in text]
        user = "\n\n".join([profile_block(profile), talk_block(deck.title, deck.abstract), slides_block(picked)])
        res = client.generate(purpose="recommend", deck_ids=[deck_id], profile_ids=[profile["profile_id"]],
                              parts=[text_part(user)], system=RECOMMEND_SYSTEM, schema=RECOMMEND_SCHEMA, max_output_tokens=4096)
        keep, dropped = clean_slide_ids([str(x).strip() for x in (res.data or {}).get("slide_ids", [])], deck_id, slides_by_id)
        items.append({"rank": rank, "deck_id": deck_id, "title": deck.title, "reason": (res.data or {}).get("reason", "").strip(),
                      "slide_ids": keep, "dropped_slide_ids": dropped, "label": "AI 생성", "model": res.model,
                      "model_version": res.model_version, "created_at": res.created_at})
    return {"profile_id": profile["profile_id"], "items": items, "prompt_sha": prompt_sha("recommend")}
