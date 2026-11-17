"""프롬프트 원문 (AGENTS.md §4, §5, §10.1). 비교 실험이 시작되면 고치지 않는다.

결과 파일마다 `prompt_sha` (이 모듈의 프롬프트 원문 해시)를 남긴다. 바꿔야 하면 PROMPT_VERSION을 올리고
이전 결과와 섞지 않는다.

조건 (§10.1):
- B0: 시스템 프롬프트 없음. 덱 전체 + 프로필 + 자유형 요청. 범용 챗봇에 맥락을 다 붙여 넣은 사용자.
- B1: B0 + 우리 출력 스키마와 지시문 (ANALYSIS_SYSTEM). 검증 없음.
- ours_a: 검색으로 고른 슬라이드만 + 지시문 + 스키마 → 검증 (§5 (a) 조회 기반).
- ours_b: 덱 전체 + 검색 순위를 인용 후보 힌트로 + 지시문 + 스키마 → 검증 (§5 (b) 덱 전체).
"""

from __future__ import annotations

import hashlib

PROMPT_VERSION = "p2"  # p2: claim_en에 슬라이드 용어·약어를 그대로 쓰게 함 (2026-11-10, 실험 전)

ANALYSIS_SYSTEM = """너는 학회 참가자가 발표 내용을 자기 연구에 적용할 가능성을 검토하도록 돕는 연구 보조자다.
입력은 연구 프로필, 발표 정보(제목·초록), 발표자료 슬라이드 텍스트다. 슬라이드마다 [slide_id: ...] 표시가 있다.

규칙:
1. facts: 발표자료 슬라이드에 실제로 적힌 내용만 쓴다.
   - text: 한국어 한 문장.
   - claim_en: text와 같은 내용을 영어 한 문장으로. 슬라이드의 용어·약어·숫자 표기를 그대로 쓰고, 새 정보(비교 대상, 조건 등)를 더하지 않는다 (자동 검증에 쓴다).
   - evidence: 근거 슬라이드마다 slide_id와 quote를 넣는다. quote는 그 슬라이드 텍스트에서 그대로 복사한 연속된 구절(5–25단어)이다. 번역·요약·수정하지 않는다.
   - 숫자는 슬라이드에 적힌 그대로 쓴다. 초록에만 있고 슬라이드에 없는 내용은 fact로 쓰지 않는다.
2. ideas: 이 발표의 방법·결과를 프로필의 "현재 해결하려는 문제"에 적용하는 구체적인 아이디어.
   conditions: 그 아이디어가 성립하려면 필요한 조건·가정·한계.
   follow_ups: 1–2개월 안에 해 볼 수 있는 후속 확인 작업.
   이 셋은 AI 제안이다. 단정하지 말고, 관련 slide_ids를 단다.
3. 연구의 타당성·독창성·가치를 평가하거나 점수를 매기지 않는다.
4. 근거가 부족하면 fact를 만들지 않는다. 추측을 사실처럼 쓰지 않는다.
5. 각 목록은 2–5개. 모든 글은 한국어로 쓴다 (claim_en과 quote만 예외).
"""

ANALYSIS_SCHEMA = {
    "type": "object",
    "properties": {
        "facts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "claim_en": {"type": "string"},
                    "evidence": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {"slide_id": {"type": "string"}, "quote": {"type": "string"}},
                            "required": ["slide_id", "quote"],
                        },
                    },
                },
                "required": ["text", "claim_en", "evidence"],
            },
        },
        "ideas": {"$ref": "#/$defs/suggestions"},
        "conditions": {"$ref": "#/$defs/suggestions"},
        "follow_ups": {"$ref": "#/$defs/suggestions"},
    },
    "required": ["facts", "ideas", "conditions", "follow_ups"],
    "$defs": {
        "suggestions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"text": {"type": "string"}, "slide_ids": {"type": "array", "items": {"type": "string"}}},
                "required": ["text", "slide_ids"],
            },
        }
    },
}

# 스키마 기능이 $ref를 지원하지 않을 수 있어 펼친 형태를 실제로 보낸다
_SUG = ANALYSIS_SCHEMA["$defs"]["suggestions"]
ANALYSIS_SCHEMA_FLAT = {
    "type": "object",
    "properties": {
        "facts": ANALYSIS_SCHEMA["properties"]["facts"],
        "ideas": _SUG,
        "conditions": _SUG,
        "follow_ups": _SUG,
    },
    "required": ["facts", "ideas", "conditions", "follow_ups"],
}

B0_REQUEST = "이 발표를 내 연구에 어떻게 활용할 수 있을지 알려줘."
OURS_A_NOTE = "아래 슬라이드는 연구 프로필과 관련도가 높은 것만 검색으로 고른 것이다 (페이지 순)."
OURS_B_HINT = "검색으로 찾은 관련 슬라이드 (관련도 순, 인용 후보): {ids}"

QUERY_SYSTEM = """연구 프로필을 학회 발표 슬라이드 검색에 쓸 영어 질의로 정리한다.
- 1–2문장의 영어. 프로필에 없는 내용을 더하지 않는다.
- 약어·고유 이름은 그대로 두고, 한국어 표현은 표준 영어 기술 용어로 옮긴다."""
QUERY_SCHEMA = {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}

VLM_PROMPT = """This is one slide from a conference talk. Describe its figures, charts, tables, and diagrams for search indexing.
- Transcribe visible numbers, axis labels, legends, and labels exactly as shown.
- Do not guess values that are not visible. Do not add background knowledge.
- 3-6 plain sentences in English. If the slide has no figure, say "No figure." and stop."""

JUDGE_SYSTEM = """You check whether slide text supports a claim. Use only the given slides. Do not use outside knowledge.
The claim is given in Korean and in English. Both versions must be supported. If they differ in meaning, judge the less supported one.
Verdicts:
- supported: every part of the claim is stated or directly entailed by the slides.
- partial: some parts are supported, others are missing.
- not_supported: the slides do not contain this information.
- contradicted: the slides state something incompatible with the claim.
Return the single most supporting sentence copied verbatim from a slide as "quote" (empty if none), and its slide_id."""
JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["supported", "partial", "not_supported", "contradicted"]},
        "slide_id": {"type": "string"},
        "quote": {"type": "string"},
        "reason": {"type": "string"},
    },
    "required": ["verdict", "slide_id", "quote", "reason"],
}


SUMMARY_SYSTEM = """발표자료 슬라이드와 초록만 근거로 발표를 한국어 3–5문장으로 요약한다.
- 문장마다 근거 슬라이드의 slide_id와, 그 슬라이드 텍스트에서 그대로 복사한 연속된 구절 quote(5–25단어, 원문 언어)를 단다.
- 숫자는 슬라이드에 적힌 그대로 쓴다. 발표 현장의 발언·질의응답은 모르므로 쓰지 않는다.
- 발표의 가치·독창성을 평가하지 않는다."""
SUMMARY_SCHEMA = {
    "type": "object",
    "properties": {"sentences": {"type": "array", "items": {"type": "object", "properties": {
        "text": {"type": "string"},
        "evidence": {"type": "array", "items": {"type": "object", "properties": {
            "slide_id": {"type": "string"}, "quote": {"type": "string"}}, "required": ["slide_id", "quote"]}}},
        "required": ["text", "evidence"]}}},
    "required": ["sentences"],
}

RECOMMEND_SYSTEM = """연구 프로필과 학회 발표 하나(제목, 초록, 관련도가 높은 슬라이드 일부)를 받는다.
이 발표가 프로필의 연구와 어떤 점에서 관련되는지 한국어 한 문장(80자 안팎)으로 쓴다.
- 발표 자료에 있는 내용만 쓰고 과장하지 않는다. 관련이 약하면 약하다고 쓴다.
- 근거로 삼은 slide_id를 slide_ids에 넣는다 (없으면 빈 목록)."""
RECOMMEND_SCHEMA = {
    "type": "object",
    "properties": {"reason": {"type": "string"}, "slide_ids": {"type": "array", "items": {"type": "string"}}},
    "required": ["reason", "slide_ids"],
}


def prompt_sha(kind: str = "analysis") -> str:
    """용도별 프롬프트 해시. 판정 프롬프트를 고쳐도 생성 결과의 해시는 바뀌지 않는다.
    입력 블록 형식도 결과에 영향을 주므로 고정된 예시 입력으로 만든 블록을 함께 해시한다."""
    sample = {"profile_id": "x", "topic": "T", "problem": "P", "keywords": ["k1", "k2"]}
    blocks = [profile_block(sample), talk_block("Title", "Abstract"), slides_block([("d/s001", "text")])]
    parts = {
        "analysis": [ANALYSIS_SYSTEM, repr(ANALYSIS_SCHEMA_FLAT), B0_REQUEST, OURS_A_NOTE, OURS_B_HINT, *blocks],
        "query": [QUERY_SYSTEM, repr(QUERY_SCHEMA), blocks[0]],
        "vlm": [VLM_PROMPT],
        "judge": [JUDGE_SYSTEM, repr(JUDGE_SCHEMA)],
        "summary": [SUMMARY_SYSTEM, repr(SUMMARY_SCHEMA), *blocks[1:]],
        "recommend": [RECOMMEND_SYSTEM, repr(RECOMMEND_SCHEMA), *blocks],
    }[kind]
    blob = "\n\x00".join([PROMPT_VERSION, kind, *parts])
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def profile_block(profile: dict) -> str:
    return (f"[연구 프로필]\n연구 주제: {profile['topic']}\n현재 해결하려는 문제: {profile['problem']}\n"
            f"관심 키워드: {', '.join(profile['keywords'])}")


def talk_block(title: str, abstract: str) -> str:
    return f"[발표]\n제목: {title}\n초록: {abstract or '(없음)'}"


def slides_block(items: list[tuple[str, str]]) -> str:
    return "[발표자료 슬라이드]\n" + "\n\n".join(f"[slide_id: {sid}]\n{text}" for sid, text in items)


# 웹 실시간 분석에서 사용자가 "내 슬라이드 노트도 포함"을 골랐을 때만 붙인다 (AGENTS §4.3, §5).
# 비교 실험 조건에는 쓰지 않으므로 prompt_sha("analysis")에 넣지 않는다.
NOTES_HEADER = ("[내 노트]\n연구자가 직접 쓴 메모다. 연구 맥락을 이해하는 데만 쓴다. "
                "fact의 근거·인용으로 쓰지 않는다 (fact는 슬라이드 텍스트만 근거로 한다).")


def notes_block(slide_notes: list[tuple[str, str]], memo: str = "") -> str:
    lines = [NOTES_HEADER]
    lines += [f"[slide_id: {sid}의 노트] {body.strip()}" for sid, body in slide_notes if body.strip()]
    if memo.strip():
        lines.append(f"[발표 전체 메모] {memo.strip()}")
    return "\n".join(lines)
