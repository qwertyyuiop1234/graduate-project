"""외부 LLM 호출 한 곳 (AGENTS.md §4.2, §6, §10.1, §11).

게이트: 모든 호출은 보낼 덱(deck_ids)과 프로필(profile_ids)을 밝히고, `Gate.check`를 통과해야만 나간다.
- 덱: decks.tsv `ai_processing == allowed`. 열이 없으면 not_allowed로 본다.
- 프로필: `consent.llm is True` (docs/profile-consent.md 동의 1번). 판정용 다른 계열 모델로 보내는 호출은
  프로필을 넣지 않는다 (판정에는 사실 문장과 슬라이드만 필요).

캐시: 요청 본문 + 표본 번호(sample)의 sha256 → `<cache_dir>/<hash>.json`. 같은 요청은 다시 보내지 않는다
(무료 한도 절약, 재실행 재현). 캐시에는 덱 텍스트가 들어 있으므로 data.nosync/에만 둔다.

기록: `<log_path>` (JSONL)에 시간·목적·모델·모델 버전·토큰 수·지연·상태만 쓴다. 프롬프트와 응답 본문은 쓰지 않는다.

재시도: 429(분당 한도)·500·503·504·네트워크 오류는 지수 백오프로 다시 보낸다. 일일 한도 초과(quota)는 바로 멈춘다.
같은 공급자에 보내는 요청 사이에는 최소 간격을 둔다.
"""

from __future__ import annotations

import base64
import datetime
import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

GEMINI_MODEL = "gemini-3.8-flash"  # 2026-11-10 결정 (AGENTS §6). 비교 실험 동안 바꾸지 않는다
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
RETRYABLE = {429, 500, 502, 503, 504}
MAX_RETRY_DELAY = 300.0


class LLMError(Exception):
    pass


class GateDenied(LLMError):
    pass


class QuotaExceeded(LLMError):
    pass


class Blocked(LLMError):
    pass


@dataclass
class Gate:
    """AI 처리 허용 검사. 호출하는 쪽은 이 객체 없이 LLM 클라이언트를 만들 수 없다."""

    deck_ai: dict[str, str]  # deck_id → allowed | not_allowed
    profile_consent: dict[str, dict] = field(default_factory=dict)  # profile_id → consent dict

    @classmethod
    def from_sources(cls, decks: list, profiles: list[dict]) -> "Gate":
        return cls({d.deck_id: d.ai_processing for d in decks}, {p["profile_id"]: (p.get("consent") or {}) for p in profiles})

    def check(self, deck_ids: list[str], profile_ids: list[str], purpose: str) -> None:
        if not deck_ids and purpose != "query":
            raise GateDenied(f"{purpose}: every call must declare the decks it sends (only query rewriting sends no deck)")
        for d in deck_ids:
            if self.deck_ai.get(d) != "allowed":
                raise GateDenied(f"{purpose}: deck {d} is not allowed for AI processing (ai_processing={self.deck_ai.get(d)!r})")
        for p in profile_ids:
            if (self.profile_consent.get(p) or {}).get("llm") is not True:
                raise GateDenied(f"{purpose}: profile {p} has no consent.llm (profile-consent 동의 1번)")

    def check_b2(self, deck_ids: list[str], profile_id: str) -> None:
        """B2 키트: 범용 AI 제품(NotebookLM·ChatGPT)에 프로필과 발표자료를 올려도 되는가 (동의 1번 + 5번, 덱 AI 허용)."""
        self.check(deck_ids, [profile_id], "b2")
        if (self.profile_consent.get(profile_id) or {}).get("b2") is not True:
            raise GateDenied(f"b2: profile {profile_id} has no consent.b2 (profile-consent 동의 5번)")

    def check_judge(self, profile_id: str) -> None:
        """판정용 다른 회사 모델에 이 프로필의 결과(사실 문장)를 보내도 되는가 (동의 2번)."""
        if (self.profile_consent.get(profile_id) or {}).get("judge") is not True:
            raise GateDenied(f"judge: profile {profile_id} has no consent.judge (profile-consent 동의 2번)")


def text_part(text: str) -> dict:
    return {"text": text}


def image_part(png: bytes, mime: str = "image/png") -> dict:
    return {"inlineData": {"mimeType": mime, "data": base64.b64encode(png).decode("ascii")}}


@dataclass
class LLMResult:
    text: str
    data: Any  # 스키마를 줬으면 파싱한 JSON, 아니면 None
    model: str
    model_version: str | None
    usage: dict
    finish_reason: str | None
    cached: bool
    request_hash: str
    created_at: str
    params: dict


Transport = Callable[[str, dict, bytes, float], tuple[int, bytes]]


def urllib_transport(url: str, headers: dict, body: bytes, timeout: float) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def _error_info(raw: bytes) -> tuple[str, str, list]:
    try:
        err = json.loads(raw.decode("utf-8", "replace")).get("error", {})
        return str(err.get("status") or err.get("code") or ""), str(err.get("message") or ""), list(err.get("details") or [])
    except (ValueError, AttributeError):
        return "", raw[:200].decode("utf-8", "replace"), []


def _is_daily_quota(status: str, message: str, details: list) -> bool:
    """Google 오류 형식: details[].violations[].quotaId에 "...PerDay..."가 들어 있으면 일일 한도."""
    for d in details:
        for v in (d.get("violations") or []) if isinstance(d, dict) else []:
            if "perday" in str(v.get("quotaId", "")).lower():
                return True
    m = message.lower()
    return "per day" in m or "perday" in m or status == "quota_exceeded"


def _retry_delay(details: list) -> float | None:
    """RetryInfo.retryDelay ("37s")가 있으면 초로."""
    for d in details:
        if isinstance(d, dict) and str(d.get("retryDelay", "")).endswith("s"):
            try:
                return float(d["retryDelay"][:-1])
            except ValueError:
                return None
    return None


class GeminiClient:
    """Gemini REST generateContent. JSON 스키마 출력, 이미지 입력, 캐시, 게이트, 재시도."""

    vendor = "google"

    def __init__(self, gate: Gate, cache_dir: Path, log_path: Path, model: str = GEMINI_MODEL, api_key: str | None = None,
                 transport: Transport = urllib_transport, min_interval: float = 4.0, max_retries: int = 6,
                 timeout: float = 300.0, sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic, offline: bool = False):
        if not isinstance(gate, Gate):
            raise TypeError("an AI gate is required")
        self.gate = gate
        self.model = model
        self.api_key = api_key if api_key is not None else os.environ.get("GEMINI_API_KEY", "")
        self.cache_dir = cache_dir
        self.log_path = log_path
        self.transport = transport
        self.min_interval = min_interval
        self.max_retries = max_retries
        self.timeout = timeout
        self.sleep = sleep
        self.clock = clock
        self.offline = offline  # True면 캐시에 없는 요청은 보내지 않고 오류
        self.schema_style = "responseFormat"  # REST 문서의 형식. 400이면 예전 형식(responseJsonSchema)으로 바꾼다
        self._last_call: float | None = None
        self.calls = 0

    def _body(self, system: str | None, parts: list[dict], schema: dict | None, temperature: float,
              max_output_tokens: int, thinking_level: str | None) -> dict:
        cfg: dict[str, Any] = {"temperature": temperature, "maxOutputTokens": max_output_tokens}
        if thinking_level:
            cfg["thinkingConfig"] = {"thinkingLevel": thinking_level}
        if schema is not None:
            if self.schema_style == "responseFormat":
                cfg["responseFormat"] = {"text": {"mimeType": "APPLICATION_JSON", "schema": schema}}
            else:
                cfg["responseMimeType"] = "application/json"
                cfg["responseJsonSchema"] = schema
        body: dict[str, Any] = {"contents": [{"role": "user", "parts": parts}], "generationConfig": cfg}
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        return body

    def _log(self, entry: dict) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def _throttle(self) -> None:
        if self._last_call is not None:
            wait = self.min_interval - (self.clock() - self._last_call)
            if wait > 0:
                self.sleep(wait)

    def generate(self, *, purpose: str, deck_ids: list[str], profile_ids: list[str], parts: list[dict],
                 system: str | None = None, schema: dict | None = None, temperature: float = 1.0,
                 max_output_tokens: int = 8192, thinking_level: str | None = None, sample: int = 0,
                 precheck: Callable[[], None] | None = None) -> LLMResult:
        """precheck: 실제로 보내기 직전마다(재시도 포함) 부르는 추가 검사. 막으려면 GateDenied를 던진다."""
        self.gate.check(deck_ids, profile_ids, purpose)  # 보내기 직전 한 곳
        params = {"model": self.model, "temperature": temperature, "max_output_tokens": max_output_tokens,
                  "thinking_level": thinking_level or "default", "sample": sample, "schema": schema is not None}
        # 캐시 키는 스키마 형식과 무관하게 같은 내용이면 같아야 한다
        key_body = self._body(system, parts, schema, temperature, max_output_tokens, thinking_level)
        key_body["generationConfig"].pop("responseFormat", None)
        key_body["generationConfig"].pop("responseMimeType", None)
        key_body["generationConfig"].pop("responseJsonSchema", None)
        req_hash = hashlib.sha256(json.dumps({"model": self.model, "body": key_body, "schema": schema, "sample": sample},
                                             sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        cache_path = self.cache_dir / f"{req_hash}.json"
        if cache_path.exists():
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            result = self._parse(cached["response"], schema, req_hash, cached["created_at"], params, cached=True)
            self._log({"at": _now(), "purpose": purpose, "model": self.model, "request": req_hash[:16], "status": "cache_hit"})
            return result
        if self.offline:
            raise LLMError(f"{purpose}: not in cache and offline mode is on")
        if not self.api_key:
            raise LLMError("GEMINI_API_KEY is not set (configure it in the private .env and use run.py, or export it)")

        url = GEMINI_URL.format(model=self.model)
        attempt = 0
        while True:
            body = json.dumps(self._body(system, parts, schema, temperature, max_output_tokens, thinking_level)).encode()
            headers = {"Content-Type": "application/json", "x-goog-api-key": self.api_key}
            self._throttle()
            if precheck is not None:  # 재시도는 몇 분 뒤일 수 있다: 보낼 때마다 다시 확인
                precheck()
            t0 = self.clock()
            try:
                status, raw = self.transport(url, headers, body, self.timeout)
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
                status, raw = 0, str(e).encode()
            self._last_call = self.clock()
            self.calls += 1
            latency = round(self._last_call - t0, 2)
            if status == 200:
                try:
                    data = json.loads(raw.decode("utf-8"))
                except ValueError as e:
                    raise LLMError(f"{purpose}: response body is not JSON: {raw[:120]!r}") from e
                created = _now()
                result = self._parse(data, schema, req_hash, created, params, cached=False)
                self.cache_dir.mkdir(parents=True, exist_ok=True)
                tmp = cache_path.with_suffix(".tmp")
                tmp.write_text(json.dumps({"created_at": created, "model": self.model, "response": data}, ensure_ascii=False), encoding="utf-8")
                tmp.replace(cache_path)
                self._log({"at": created, "purpose": purpose, "model": self.model, "model_version": result.model_version,
                           "request": req_hash[:16], "status": 200, "latency_s": latency, "usage": result.usage,
                           "finish": result.finish_reason, "attempt": attempt})
                return result
            err_status, message, details = _error_info(raw)
            self._log({"at": _now(), "purpose": purpose, "model": self.model, "request": req_hash[:16], "status": status,
                       "error": err_status, "latency_s": latency, "attempt": attempt})
            if status == 400 and schema is not None and self.schema_style == "responseFormat" and "responseFormat" in message:
                self.schema_style = "legacy"
                continue
            if status == 429 and _is_daily_quota(err_status, message, details):
                raise QuotaExceeded(f"{purpose}: daily quota exceeded: {message[:200]}")
            if (status in RETRYABLE or status == 0) and attempt < self.max_retries:
                delay = min(120.0, 5.0 * (2 ** attempt))
                hint = _retry_delay(details)
                if hint is not None and hint > MAX_RETRY_DELAY:  # 서버가 오래 기다리라고 하면 한도로 보고 멈춘다
                    raise QuotaExceeded(f"{purpose}: server asked to wait {hint:.0f}s")
                self.sleep(max(delay, hint) if hint is not None else delay)
                attempt += 1
                continue
            if status == 429:  # 재시도해도 계속 한도 초과 → 더 보내지 않는다
                raise QuotaExceeded(f"{purpose}: still rate limited after {attempt + 1} attempts: {message[:200]}")
            raise LLMError(f"{purpose}: HTTP {status} {err_status}: {message[:300]}")

    def _parse(self, data: dict, schema: dict | None, req_hash: str, created: str, params: dict, cached: bool) -> LLMResult:
        feedback = data.get("promptFeedback") or {}
        if feedback.get("blockReason"):
            raise Blocked(f"prompt blocked: {feedback['blockReason']}")
        cands = data.get("candidates") or []
        if not cands:
            raise LLMError("no candidates in response")
        cand = cands[0]
        parts = (cand.get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        finish = cand.get("finishReason")
        parsed = None
        if finish not in (None, "STOP"):  # 잘리거나(MAX_TOKENS) 막힌(SAFETY, RECITATION) 응답은 저장하지 않는다
            raise LLMError(f"response finished with {finish} (not cached)")
        if schema is not None:
            try:
                parsed = json.loads(text)
            except ValueError as e:
                raise LLMError(f"response is not valid JSON: {e}: {text[:200]}") from e
        usage = data.get("usageMetadata") or {}
        keep = ("promptTokenCount", "candidatesTokenCount", "thoughtsTokenCount", "totalTokenCount")
        return LLMResult(text, parsed, self.model, data.get("modelVersion"), {k: usage[k] for k in keep if k in usage},
                         finish, cached, req_hash, created, params)
