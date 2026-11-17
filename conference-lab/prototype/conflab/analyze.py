"""연구 연결 생성 (AGENTS.md §5, §10.1): B0 · B1 · ours_a · ours_b, 조건마다 k번.

입력 텍스트는 모든 조건이 같다: 연구 프로필 + 발표 제목·초록 + 슬라이드 텍스트(T1·T2, [slide_id] 표시).
조건마다 다른 것은 시스템 지시문·스키마(B1·ours), 슬라이드 선택(ours_a), 검색 힌트(ours_b)뿐이다.
결과는 `<out_dir>/<profile>/<deck>/<condition>/s<k>.json`에 저장한다 (덱 인용이 들어 있어 data.nosync/에만).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .corpus import slide_body
from .llm import GeminiClient, text_part
from .prompts import (ANALYSIS_SCHEMA_FLAT, ANALYSIS_SYSTEM, B0_REQUEST, OURS_A_NOTE, OURS_B_HINT, profile_block, prompt_sha,
                      slides_block, talk_block)

CONDITIONS = ("B0", "B1", "ours_a", "ours_b")
STRUCTURED = ("B1", "ours_a", "ours_b")
VERIFIED = ("ours_a", "ours_b")


@dataclass
class DeckInput:
    deck_id: str
    title: str
    abstract: str
    slides: list[dict]  # load_slides 결과 중 이 덱 (페이지 순)

    def usable(self) -> list[tuple[str, str]]:
        """(slide_id, T1·T2 텍스트). 추출 실패 슬라이드는 빼고, 같은 덱의 페이지 순."""
        return [(s["slide_id"], slide_body(s)) for s in sorted(self.slides, key=lambda s: s["index"])
                if s.get("status") != "extraction_failed" and slide_body(s).strip()]


def build_prompt(condition: str, profile: dict, deck: DeckInput, retrieved: list[str]) -> tuple[str | None, str, dict | None]:
    """(시스템 지시문, 사용자 메시지, 스키마). retrieved = 이 덱 안에서 검색 순위가 높은 slide_id (관련도 순)."""
    if condition not in CONDITIONS:
        raise ValueError(f"unknown condition {condition!r}")
    items = deck.usable()
    head = [profile_block(profile), talk_block(deck.title, deck.abstract)]
    if condition == "ours_a":
        if not retrieved:
            raise ValueError("ours_a needs retrieved slide ids")
        keep = set(retrieved)
        items = [(sid, t) for sid, t in items if sid in keep]
        head.append(OURS_A_NOTE)
    if condition == "ours_b":
        head.append(OURS_B_HINT.format(ids=", ".join(retrieved)))
    user = "\n\n".join(head + [slides_block(items)])
    if condition == "B0":
        return None, f"{user}\n\n{B0_REQUEST}", None
    return ANALYSIS_SYSTEM, user, ANALYSIS_SCHEMA_FLAT


def result_path(out_dir: Path, pid: str, deck_id: str, condition: str, sample: int) -> Path:
    return out_dir / pid / deck_id / condition / f"s{sample}.json"


def run_one(client: GeminiClient, condition: str, profile: dict, deck: DeckInput, retrieved: list[str], sample: int,
            thinking_level: str | None = None) -> dict:
    system, user, schema = build_prompt(condition, profile, deck, retrieved)
    res = client.generate(purpose=f"analyze:{condition}", deck_ids=[deck.deck_id], profile_ids=[profile["profile_id"]],
                          parts=[text_part(user)], system=system, schema=schema, sample=sample,
                          max_output_tokens=16384, thinking_level=thinking_level)
    output = res.data if schema is not None else {"free_text": res.text}
    if schema is not None:
        for key in ("facts", "ideas", "conditions", "follow_ups"):
            output.setdefault(key, [])
    return {
        "profile_id": profile["profile_id"], "deck_id": deck.deck_id, "condition": condition, "sample": sample,
        "retrieved": retrieved if condition in ("ours_a", "ours_b") else [],
        "provided_slide_ids": [sid for sid, _ in deck.usable()] if condition != "ours_a" else
        [sid for sid, _ in deck.usable() if sid in set(retrieved)],
        "output": output,
        "model": res.model, "model_version": res.model_version, "params": res.params, "usage": res.usage,
        "finish_reason": res.finish_reason, "created_at": res.created_at, "request_hash": res.request_hash,
        "prompt_sha": prompt_sha(), "cached": res.cached,
    }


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
