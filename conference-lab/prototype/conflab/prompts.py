"""프롬프트 원문 (AGENTS.md §4, §5, §10.1).

이 모듈의 구현은 졸업프로젝트 핵심 로직이라 공개 저장소에서 제외했다.
"""

from __future__ import annotations

QUERY_SYSTEM = ""
QUERY_SCHEMA = {}
VLM_PROMPT = ""
B0_REQUEST = ""


def prompt_sha(*args, **kwargs):
    raise NotImplementedError("비공개 모듈: prompts")


def profile_block(*args, **kwargs):
    raise NotImplementedError("비공개 모듈: prompts")


def talk_block(*args, **kwargs):
    raise NotImplementedError("비공개 모듈: prompts")
