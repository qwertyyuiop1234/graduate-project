"""단어 세기, 정규화, 비교용 작은 함수들."""

from __future__ import annotations

import html
import re
import unicodedata
from collections import Counter

# 글자·숫자 연속 구간을 단어로 본다 (한글 포함). 밑줄은 구분자로 취급한다.
WORD_RE = re.compile(r"[^\W_]+")


def normalize(text: str) -> str:
    """NFKC 정규화. PDF의 합자(ﬁ)와 전각 문자를 일반 문자로 바꾼다."""
    return unicodedata.normalize("NFKC", text or "")


def tokens(text: str) -> list[str]:
    return [m.group(0).lower() for m in WORD_RE.finditer(normalize(text))]


def word_count(text: str) -> int:
    return len(tokens(text))


_SPACES = re.compile(r"[ \t ]+")


def clean_text(text: str) -> str:
    """공백만 정리한다: 줄 안의 연속 공백은 하나로(레이아웃 정렬용 공백 제거), 빈 줄은 최대 하나.
    글자는 바꾸지 않는다 (인용 검사는 이 텍스트를 기준으로 한다)."""
    lines = [_SPACES.sub(" ", line).strip() for line in (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    out: list[str] = []
    blank = 0
    for line in lines:
        if line.strip():
            blank = 0
            out.append(line)
        else:
            blank += 1
            if blank == 1:
                out.append("")
    return "\n".join(out).strip()


def jaccard(a: str, b: str) -> float | None:
    """단어 집합의 자카드 유사도. 한쪽이라도 비어 있으면 None."""
    sa, sb = set(tokens(a)), set(tokens(b))
    if not sa or not sb:
        return None
    return len(sa & sb) / len(sa | sb)


def word_recall(reference: str, hypothesis: str) -> float | None:
    """사람 전사(reference)의 단어 중 추출 결과(hypothesis)에 있는 비율. 중복은 개수만큼 센다."""
    ref = Counter(tokens(reference))
    total = sum(ref.values())
    if total == 0:
        return None
    hyp = Counter(tokens(hypothesis))
    hit = sum(min(count, hyp[word]) for word, count in ref.items())
    return hit / total


def slide_fields(slide: dict) -> dict[str, str]:
    """슬라이드의 T1(text_layer·pptx·notes)·T2(ocr) 필드 텍스트."""
    fields = slide.get("fields") or {}
    return {n: fields[n].get("text", "") for n in ("text_layer", "pptx", "notes", "ocr") if n in fields}


def highlight(text: str, quote: str) -> str:
    """slide 텍스트에서 quote의 첫 단어~끝 단어 구간을 <mark>로. 못 찾으면 그대로 (escape)."""
    words = [w for w in re.findall(r"[^\W_]+", quote or "")]
    if len(words) < 3:
        return html.escape(text)
    pat = r"[^\w]+".join(re.escape(w) for w in words)
    m = re.search(pat, text, flags=re.IGNORECASE)
    if not m:
        return html.escape(text)
    return html.escape(text[: m.start()]) + "<mark>" + html.escape(text[m.start(): m.end()]) + "</mark>" + html.escape(text[m.end():])
