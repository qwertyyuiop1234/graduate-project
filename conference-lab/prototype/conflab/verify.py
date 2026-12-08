"""근거 검증 (AGENTS.md §4.5): 코드 검사 → 로컬 검증기(MiniCheck) → 다른 계열 LLM 판정.

이 모듈의 구현은 졸업프로젝트 핵심 로직이라 공개 저장소에서 제외했다.
"""

from __future__ import annotations


class MiniCheckFT5:
    def __init__(self, *args, **kwargs):
        raise NotImplementedError("비공개 모듈: verify")


def verify_record(*args, **kwargs):
    raise NotImplementedError("비공개 모듈: verify")


def status_counts(*args, **kwargs):
    raise NotImplementedError("비공개 모듈: verify")
