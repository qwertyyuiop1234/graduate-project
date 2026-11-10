"""연구 프로필 → 검색 질의 3종 (AGENTS.md §5).

- kw: 영어 키워드 (프로필의 관심 키워드를 쉼표로 이음)
- raw: 원문 (연구 주제 + 해결하려는 문제 + 키워드, 한·영 혼합 그대로)
- llm: LLM이 정리한 영어 문장. LLM 호출 모듈이 생기기 전까지는 프로필 파일의
  `queries.llm`에 값이 있을 때만 쓴다. 없으면 이 질의 유형은 건너뛴다.

`queries`에 kw·raw를 직접 적으면 자동으로 만든 값 대신 그 값을 쓴다
(예: 키워드가 한국어라 영어 키워드를 따로 적어야 할 때).

동의 (`docs/profile-consent.md`):
- `consent.llm` (1번): 프로필을 Gemini로 보내도 된다. 없으면 LLM 질의 정리·생성에 이 프로필을 쓰지 않는다 (게이트).
- `consent.judge` (2번): 결과 판정에 다른 회사 모델을 써도 된다. 판정 호출에는 프로필을 넣지 않는다.
- `consent.commit_labels` (4번): 검색 순위·라벨을 git에 올려도 된다. 아니면 data.nosync/에만 쓴다.
- `consent.b2` (5번): B2 비교용으로 프로필과 공개 자료를 범용 AI 제품(NotebookLM·ChatGPT)에 올려도 된다. 없으면 b2-kit을 만들지 않는다.

`decks`: 프로필 주인이 고른 관심 발표 3개 (prototype-spec §3.2). 생성·평가는 이 덱들로 한다.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

QTYPES = ("kw", "raw", "llm")
TEXT_FIELDS = ("topic", "problem")
_PROFILE_ID = re.compile(r"[A-Za-z0-9_-]+")
_HANGUL = re.compile(r"[가-힣]")


def load_profiles(paths: list[Path]) -> list[dict]:
    profiles: list[dict] = []
    seen: set[str] = set()
    for path in paths:
        with open(path, encoding="utf-8") as f:
            p = json.load(f)
        if not isinstance(p, dict):
            raise ValueError(f"{path}: profile must be a JSON object")
        pid = p.get("profile_id")
        if not isinstance(pid, str) or not _PROFILE_ID.fullmatch(pid):
            raise ValueError(f"{path}: profile_id must match [A-Za-z0-9_-]+, got {pid!r}")
        for key in TEXT_FIELDS:
            if not isinstance(p.get(key), str) or not p[key].strip():
                raise ValueError(f"{path}: {key} must be a non-empty string")
        kws = p.get("keywords")
        if not isinstance(kws, list) or not kws or not all(isinstance(k, str) for k in kws):
            raise ValueError(f"{path}: keywords must be a non-empty list of strings")
        queries = p.get("queries", {})
        if not isinstance(queries, dict) or not all(q in QTYPES and isinstance(v, str) for q, v in queries.items()):
            raise ValueError(f"{path}: queries must map {QTYPES} to strings")
        consent = p.get("consent", {})
        if not isinstance(consent, dict) or not all(isinstance(v, bool) for v in consent.values()):
            raise ValueError(f"{path}: consent must map names to true/false")
        decks = p.get("decks", [])
        if not isinstance(decks, list) or not all(isinstance(d, str) for d in decks):
            raise ValueError(f"{path}: decks must be a list of deck ids")
        if pid in seen:
            raise ValueError(f"duplicate profile_id: {pid}")
        seen.add(pid)
        profiles.append(p)
    return profiles


def can_commit(profile: dict) -> bool:
    """검색 순위·관련도 라벨을 git에 올려도 되는가 (동의 4번)."""
    return (profile.get("consent") or {}).get("commit_labels") is True


def build_queries(profile: dict) -> dict[str, str]:
    """질의 유형 → 질의 문장. 만들 수 없는 유형(llm 미생성)은 빠진다."""
    given = profile.get("queries") or {}
    keywords = ", ".join(k.strip() for k in profile["keywords"] if k.strip())
    queries = {
        "kw": (given.get("kw") or keywords).strip(),
        "raw": (given.get("raw") or "\n".join([profile["topic"].strip(), profile["problem"].strip(), keywords])).strip(),
    }
    if (given.get("llm") or "").strip():
        queries["llm"] = given["llm"].strip()
    return {q: queries[q] for q in QTYPES if queries.get(q)}


def attach_generated(profile: dict, queries_dir: Path) -> dict:
    """LLM이 정리한 질의(`<queries_dir>/<profile_id>.json`의 llm)가 있으면 queries.llm으로 붙인 사본.
    프로필 파일에 queries.llm을 직접 적었으면 그 값을 우선한다."""
    path = queries_dir / f"{profile['profile_id']}.json"
    given = dict(profile.get("queries") or {})
    if not given.get("llm") and path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        if (data.get("llm") or "").strip():
            given["llm"] = data["llm"].strip()
    return {**profile, "queries": given}


def kw_has_hangul(queries: dict[str, str]) -> bool:
    """영어 키워드 질의에 한글이 섞였는지 (queries.kw를 따로 적으라는 경고용)."""
    return bool(_HANGUL.search(queries.get("kw", "")))
