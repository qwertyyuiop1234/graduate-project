"""웹 실시간 AI 작업자: 연구 연결 분석 · 자료 기반 요약 · 발표 추천 (AGENTS.md §4, §5, §6).

이 모듈의 구현은 졸업프로젝트 핵심 로직이라 공개 저장소에서 제외했다.
"""

from __future__ import annotations

from . import paths

DEFAULT_DB = paths.LAB_DIR / "backend" / "data.nosync" / "conflab.db"
LIVE_DIR = paths.DATA_DIR / "live"


class NeuralRetriever:
    def __init__(self, *args, **kwargs):
        raise NotImplementedError("비공개 모듈: live")


class LexicalRetriever:
    def __init__(self, *args, **kwargs):
        raise NotImplementedError("비공개 모듈: live")


class Worker:
    def __init__(self, *args, **kwargs):
        raise NotImplementedError("비공개 모듈: live")


def serve(*args, **kwargs):
    raise NotImplementedError("비공개 모듈: live")
