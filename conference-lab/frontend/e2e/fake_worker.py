"""E2E용 작업자: 실제 작업자(conflab.live)와 같은 코드로 작업을 처리하되, Gemini 대신 가짜 응답을 쓴다.

외부로 아무것도 보내지 않는다. 응답은 요청에 들어 있는 슬라이드 텍스트에서 그대로 인용을 만든다
(그래서 인용 검사를 통과한다). 검색은 BM25, MiniCheck 대신 고정 점수.

실행 (prototype/에서):  PYTHONPATH=. uv run python ../frontend/e2e/fake_worker.py <db> [--delay 초]
"""
import argparse
import json
import re
import sys
import tempfile
import time
from pathlib import Path

from conflab.live import LexicalRetriever, Worker, serve
from conflab.prompts import ANALYSIS_SYSTEM, QUERY_SYSTEM, RECOMMEND_SYSTEM, SUMMARY_SYSTEM

SLIDE = re.compile(r"\[slide_id: ([^\]\s]+)\]\n([^\n]+)")


class FixedScorer:
    model_id = "e2e-fixed-scorer"
    revision = "e2e"

    def score(self, docs, claims):
        return [0.9 for _ in claims]


def reply(body: dict) -> dict:
    system = (body.get("systemInstruction") or {}).get("parts", [{}])[0].get("text", "")
    user = body["contents"][0]["parts"][0]["text"]
    slides = [(sid, text) for sid, text in SLIDE.findall(user) if len(text.split()) >= 6]
    sid, text = slides[min(1, len(slides) - 1)] if slides else ("", "")
    quote = " ".join(text.split()[:6])
    if system == ANALYSIS_SYSTEM:
        return {"facts": [{"text": f"슬라이드에 '{quote}'라고 적혀 있다 (E2E 가짜 응답)", "claim_en": quote,
                           "evidence": [{"slide_id": sid, "quote": quote}]}],
                "ideas": [{"text": "E2E 가짜 아이디어: 이 방법을 내 문제에 적용해 본다", "slide_ids": [sid]}],
                "conditions": [{"text": "E2E 가짜 조건: 같은 환경이어야 한다", "slide_ids": []}],
                "follow_ups": [{"text": "E2E 가짜 후속 실험", "slide_ids": []}]}
    if system == SUMMARY_SYSTEM:
        return {"sentences": [{"text": f"이 발표는 '{quote}'를 다룬다 (E2E 가짜 요약).", "evidence": [{"slide_id": sid, "quote": quote}]}]}
    if system == RECOMMEND_SYSTEM:
        return {"reason": "E2E 가짜 추천 이유: 프로필 키워드와 슬라이드 내용이 겹침", "slide_ids": [sid] if sid else []}
    if system == QUERY_SYSTEM:
        return {"query": "kv cache reuse"}
    raise ValueError("unknown request")


def make_transport(delay: float):
    def transport(url, headers, body, timeout):
        time.sleep(delay)  # 화면이 진행 단계를 보여 줄 시간
        data = json.loads(body)
        text = json.dumps(reply(data), ensure_ascii=False)
        return 200, json.dumps({"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}],
                                "usageMetadata": {}, "modelVersion": "e2e-fake"}).encode()
    return transport


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("db", type=Path)
    p.add_argument("--delay", type=float, default=1.5)
    p.add_argument("--cache", type=Path, help="기본: 실행마다 새 임시 폴더 (지난 실행의 캐시를 쓰지 않게)")
    args = p.parse_args()
    args.cache = args.cache or Path(tempfile.mkdtemp(prefix="conflab-e2e-"))
    w = Worker(args.db, retriever=LexicalRetriever(), scorer=lambda: FixedScorer(), cache_dir=args.cache / "llm",
               log_path=args.cache / "log.jsonl", model="e2e-fake-model", api_key="e2e", transport=make_transport(args.delay),
               min_interval=0, name="e2e-fake-worker")
    print("fake worker ready", flush=True)
    serve(w, poll=0.3)
    return 0


if __name__ == "__main__":
    sys.exit(main())
