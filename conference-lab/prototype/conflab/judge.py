"""근거 판정용 다른 계열 LLM (AGENTS.md §4.5: 생성 모델과 다른 회사).

생성은 Gemini이므로 판정은 Anthropic Claude를 쓴다. 판정 모델은 아직 사용자 결정 전이라
- `anthropic` SDK는 선택 의존성 그룹(`uv sync --group judge`)이고,
- 키(`ANTHROPIC_API_KEY` 또는 `ant auth login`)가 없으면 판정 없이 MiniCheck 결과만 쓴다.
모델은 `CONFLAB_JUDGE_MODEL` (기본 claude-opus-5-5). 비교 실험 동안 바꾸지 않는다.

- 프로필은 보내지 않는다 (사실 문장 + 인용 슬라이드 텍스트만). 덱은 게이트를 거친다.
- 서버 측 대체 모델(fallbacks: "default")을 켠다: 안전 분류기가 거절하면 같은 요청을 다른 모델이 이어서 처리한다.
  실제로 답한 모델(response.model)을 결과에 남긴다. 대체 모델이 답한 판정은 `fallback: true`로 표시한다.
- 응답은 요청 해시로 캐시하고, 기록에는 메타데이터만 남긴다.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
from pathlib import Path

from .llm import Gate
from .prompts import JUDGE_SCHEMA, JUDGE_SYSTEM

DEFAULT_JUDGE_MODEL = "claude-opus-5-5"


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def judge_message(text: str, claim_en: str, slides: list[tuple[str, str]]) -> str:
    body = "\n\n".join(f"[slide_id: {sid}]\n{t}" for sid, t in slides)
    return f"Claim (Korean): {text}\nClaim (English): {claim_en}\n\nSlides:\n{body}"


def _schema_strict(schema: dict) -> dict:
    return {**schema, "additionalProperties": False}


class AnthropicJudge:
    vendor = "anthropic"

    def __init__(self, gate: Gate, cache_dir: Path, log_path: Path, model: str | None = None, client=None):
        if not isinstance(gate, Gate):
            raise TypeError("an AI gate is required")
        self.gate = gate
        self.model = model or os.environ.get("CONFLAB_JUDGE_MODEL") or DEFAULT_JUDGE_MODEL
        self.cache_dir = cache_dir
        self.log_path = log_path
        if client is None:
            import anthropic  # 선택 의존성: uv sync --group judge

            client = anthropic.Anthropic()
        self.client = client
        self.model_id = self.model

    def _log(self, entry: dict) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def __call__(self, text: str, claim_en: str, slides: list[tuple[str, str]], profile_id: str) -> dict:
        decks = sorted({sid.split("/")[0] for sid, _ in slides})
        self.gate.check(decks, [], "judge")  # 프로필 원문은 보내지 않는다
        self.gate.check_judge(profile_id)  # 그 프로필로 만든 결과를 다른 회사 모델에 보내도 되는가 (동의 2번)
        user = judge_message(text, claim_en, slides)
        key = hashlib.sha256(json.dumps({"model": self.model, "system": JUDGE_SYSTEM, "user": user, "schema": JUDGE_SCHEMA},
                                        sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        path = self.cache_dir / f"judge-{key}.json"
        if path.exists():
            self._log({"at": _now(), "purpose": "judge", "model": self.model, "request": key[:16], "status": "cache_hit"})
            return json.loads(path.read_text(encoding="utf-8"))
        response = self.client.beta.messages.create(
            model=self.model,
            max_tokens=16000,
            system=JUDGE_SYSTEM,
            messages=[{"role": "user", "content": user}],
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": _schema_strict(JUDGE_SCHEMA)}},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        served_by = getattr(response, "model", self.model)
        if response.stop_reason == "refusal":
            result = {"verdict": None, "slide_id": "", "quote": "", "reason": "refused", "model": served_by}
        elif response.stop_reason == "max_tokens":
            result = {"verdict": None, "slide_id": "", "quote": "", "reason": "max_tokens", "model": served_by}
        else:
            raw = next(b.text for b in response.content if b.type == "text")
            result = {**json.loads(raw), "model": served_by}
        result["fallback"] = not str(served_by).startswith(self.model)
        usage = getattr(response, "usage", None)
        self._log({"at": _now(), "purpose": "judge", "model": self.model, "served_by": served_by, "request": key[:16],
                   "status": response.stop_reason,
                   "usage": {"input": getattr(usage, "input_tokens", None), "output": getattr(usage, "output_tokens", None)}})
        if result.get("verdict") is not None:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        return result


def available_judge(gate: Gate, cache_dir: Path, log_path: Path):
    """판정 모델을 쓸 수 있으면 AnthropicJudge, 아니면 (None, 이유)."""
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return None, "anthropic SDK not installed (uv sync --group judge)"
    has_cred = (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
                or (Path.home() / ".config" / "anthropic").is_dir())
    if not has_cred:
        return None, "no Anthropic credentials (ANTHROPIC_API_KEY or `ant auth login`)"
    try:
        return AnthropicJudge(gate, cache_dir, log_path), None
    except Exception as e:  # 자격 증명 없음 등
        return None, f"{type(e).__name__}: {e}"
