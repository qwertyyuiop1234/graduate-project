"""연구 연결 생성 (AGENTS.md §5, §10.1): B0 · B1 · ours_a · ours_b, 조건마다 k번.

이 모듈의 구현은 졸업프로젝트 핵심 로직이라 공개 저장소에서 제외했다.
"""

from __future__ import annotations

CONDITIONS = ()
STRUCTURED = ()


class DeckInput:
    def __init__(self, *args, **kwargs):
        raise NotImplementedError("비공개 모듈: analyze")


def run_one(*args, **kwargs):
    raise NotImplementedError("비공개 모듈: analyze")
