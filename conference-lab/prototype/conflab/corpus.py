"""검색 단위 만들기 (AGENTS.md §5: 검색 단위는 슬라이드 1장, 초록은 별도 단위).

- 추출 실패 슬라이드(`extraction_failed`)는 넣지 않는다. 근거로 쓸 수 없기 때문이다.
- 검색 텍스트는 T1·T2 필드(text_layer, pptx, notes, ocr)만 쓴다. T3(VLM 설명)는 아직 없다.
- 애니메이션 단계처럼 앞 페이지와 거의 같은 슬라이드(`near_dup_prev`)는 하나의 단위로 합친다.
  대표는 단어가 가장 많은 슬라이드(같으면 뒤 페이지, 애니메이션의 완성 단계)다.
  합치지 않으면 같은 내용이 상위 10개를 여러 칸 차지해 관련도 라벨 풀이 낭비된다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .textutil import word_count

SLIDE_FIELDS = ("text_layer", "pptx", "notes", "ocr")  # T1, T1, T1, T2
CONTEXTS = ("none", "title")


@dataclass(frozen=True)
class Unit:
    unit_id: str  # 슬라이드는 대표 slide_id, 초록은 "<deck_id>/abstract"
    deck_id: str
    kind: str  # "slide" | "abstract"
    text: str  # 검색에 쓰는 텍스트
    members: tuple[str, ...] = field(default=())  # 합친 슬라이드 ID (대표 포함, 페이지 순)


def slide_body(slide: dict) -> str:
    fields = slide.get("fields") or {}
    return "\n".join(fields[n]["text"] for n in SLIDE_FIELDS if n in fields and (fields[n].get("text") or "").strip())


def group_near_dups(slides: list[dict]) -> list[list[dict]]:
    """덱·페이지 순으로 정렬한 뒤, near_dup_prev가 있는 슬라이드를 바로 앞 슬라이드의 묶음에 붙인다."""
    ordered = sorted(slides, key=lambda s: (s["deck_id"], s["index"]))
    groups: list[list[dict]] = []
    for s in ordered:
        prev = groups[-1][-1] if groups else None
        joins = (
            s.get("near_dup_prev") is not None
            and prev is not None
            and prev["deck_id"] == s["deck_id"]
            and prev["index"] == s["index"] - 1
        )
        if joins:
            groups[-1].append(s)
        else:
            groups.append([s])
    return groups


def load_vlm(extracted_dir: Path, deck_ids: list[str], filename: str = "vlm.jsonl") -> dict[str, str]:
    """extracted/<deck>/vlm.jsonl → slide_id → 그림 설명 (T3). 검색에만 쓰고 fact 근거로는 쓰지 않는다."""
    import json

    out: dict[str, str] = {}
    for d in deck_ids:
        path = extracted_dir / d / filename
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    row = json.loads(line)
                    if (row.get("text") or "").strip() and not row["text"].strip().lower().startswith("no figure"):
                        out[row["slide_id"]] = row["text"].strip()
    return out


def slide_units(slides: list[dict], titles: dict[str, str] | None = None, context: str = "none",
                vlm: dict[str, str] | None = None) -> list[Unit]:
    if context not in CONTEXTS:
        raise ValueError(f"context must be one of {CONTEXTS}, got {context!r}")
    usable = [s for s in slides if s.get("status") != "extraction_failed" and slide_body(s).strip()]
    units: list[Unit] = []
    for group in group_near_dups(usable):
        rep = max(group, key=lambda s: (word_count(slide_body(s)), s["index"]))
        body = slide_body(rep)
        if vlm:  # 검색 변형: 그림 설명(T3)을 덧붙인다. 묶음 안 어느 슬라이드의 설명이든 쓴다
            extra = [vlm[s["slide_id"]] for s in group if s["slide_id"] in vlm]
            if extra:
                body = body + "\n[figure] " + " ".join(extra)
        if context == "title" and titles and titles.get(rep["deck_id"]):
            body = f"{titles[rep['deck_id']]}\n{body}"
        units.append(Unit(rep["slide_id"], rep["deck_id"], "slide", body, tuple(s["slide_id"] for s in group)))
    return units


def abstract_units(deck_ids: list[str], titles: dict[str, str], abstract_dir: Path) -> list[Unit]:
    """초록 단위 = 발표 제목 + 초록. 초록 파일이 없거나 비어 있으면 건너뛴다."""
    units: list[Unit] = []
    for deck_id in deck_ids:
        path = abstract_dir / f"{deck_id}.txt"
        text = path.read_text(encoding="utf-8").strip() if path.exists() else ""
        if not text:
            continue
        title = titles.get(deck_id, "")
        units.append(Unit(f"{deck_id}/abstract", deck_id, "abstract", f"{title}\n{text}" if title else text, (f"{deck_id}/abstract",)))
    return units
