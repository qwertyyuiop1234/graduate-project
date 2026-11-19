"""AI 단계 (게이트·Gemini 클라이언트·생성 프롬프트·검증·라벨·비교·리포트) — 네트워크와 모델 없이."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from conflab.analyze import CONDITIONS, DeckInput, build_prompt, run_one
from conflab.factlabel import (build_fact_html, corrupt_fact, fact_metrics, items_from_records, make_corruptions,
                               read_fact_labels)
from conflab.judge import AnthropicJudge
from conflab.llm import Blocked, GateDenied, Gate, GeminiClient, LLMError, QuotaExceeded, image_part, text_part
from conflab.prefs import build_prefs_html, make_pairs, prefs_metrics, write_map
from conflab.prompts import ANALYSIS_SCHEMA_FLAT, B0_REQUEST, prompt_sha
from conflab.report import build_analysis_report, build_worked_example
from conflab.verify import b0_claims, code_check, numbers, quote_in, verify_record

DECK = "kv"


def slide(i: int, text: str, status: str = "ok", ocr: str | None = None) -> dict:
    fields = {"text_layer": {"text": text, "tier": "T1", "words": len(text.split())}}
    if ocr:
        fields["ocr"] = {"text": ocr, "tier": "T2", "words": len(ocr.split())}
    return {"slide_id": f"{DECK}/s{i:03d}", "deck_id": DECK, "index": i, "status": status, "fields": fields,
            "image": f"pages/s{i:03d}.png", "flags": [], "title": {"text": text.split("\n")[0]}}


SLIDES = [
    slide(1, "CacheSlide\nPosition aware KV cache reuse for agents"),
    slide(2, "Results\nCacheSlide reduces TTFT by 3.11x compared to prefix caching on agent workloads"),
    slide(3, "", status="extraction_failed"),
    slide(4, "Figure", ocr="Throughput improves 1,250 requests per second with 40% less memory"),
]
BY_ID = {s["slide_id"]: s for s in SLIDES}
PROFILE = {"profile_id": "p00", "topic": "kv cache reuse", "problem": "skill schema", "keywords": ["kv cache"],
           "consent": {"llm": True}, "decks": [DECK]}


def test_export_without_analysis_checks_matching_abstract(tmp_path):
    from conflab.__main__ import main

    slides_url = "https://example.org/slides.pdf"
    abstract_url = "https://example.org/talk"
    decks = tmp_path / "decks.tsv"
    decks.write_text("deck_id\tvenue\tyear\trole\tprior_stars\tfetch\tlicense_status\ttitle\tslides_url\tabstract_url\tai_processing\n"
                     f"{DECK}\tFAST\t2026\tcandidate\t3\tauto\tCC-BY-4.0\tCacheSlide\t{slides_url}\t{abstract_url}\tallowed\n")
    manifest = tmp_path / "manifest.jsonl"
    manifest.write_text(json.dumps({
        "deck_id": DECK, "slides": {"status": "ok", "url": slides_url, "sha256": "a" * 64},
        "abstract": {"status": "ok", "url": abstract_url, "sha256": hashlib.sha256(b"An abstract.").hexdigest()},
    }) + "\n")
    extracted = tmp_path / "extracted" / DECK
    extracted.mkdir(parents=True)
    (extracted / "slides.jsonl").write_text(json.dumps(SLIDES[0]) + "\n")
    (extracted / "deck.json").write_text(json.dumps({"sources": {f"{DECK}.pdf": "a" * 64}, "slides": 1}))
    abstract = tmp_path / f"{DECK}.txt"
    abstract.write_text("An abstract.\n")
    out = tmp_path / "pack.json"
    args = ["export-demo", "--without-analysis", "--deck", DECK, "--decks", str(decks), "--manifest", str(manifest),
            "--extracted", str(extracted.parent), "--abstracts", str(tmp_path), "--out", str(out)]
    assert main(args) == 0
    pack = json.loads(out.read_text())
    assert pack["talk"]["abstract"] == "An abstract." and pack["ai_processing"] == "allowed" and "analysis" not in pack
    abstract.write_text("Different content.\n")
    assert main(args) == 2
    assert json.loads(out.read_text()) == pack


class FakeDeck:
    deck_id = DECK
    ai_processing = "allowed"


def gate(allowed: bool = True, consent: bool = True, judge: bool = True) -> Gate:
    return Gate({DECK: "allowed" if allowed else "not_allowed"}, {"p00": {"llm": consent, "judge": judge}})


def ok_response(text: str) -> bytes:
    return json.dumps({"candidates": [{"content": {"parts": [{"text": "thinking...", "thought": True}, {"text": text}]},
                                       "finishReason": "STOP"}],
                       "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5, "thoughtsTokenCount": 7, "totalTokenCount": 22},
                       "modelVersion": "gemini-test-001"}).encode()


class FakeTransport:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def __call__(self, url, headers, body, timeout):
        self.calls.append({"url": url, "headers": headers, "body": json.loads(body)})
        status, raw = self.replies.pop(0)
        return status, raw


def client(tmp_path: Path, replies, **kw) -> tuple[GeminiClient, FakeTransport, list]:
    t = FakeTransport(replies)
    sleeps: list[float] = []
    clock = iter(range(0, 10_000, 1))
    c = GeminiClient(kw.pop("gate", gate()), tmp_path / "cache", tmp_path / "log.jsonl", api_key="test-key", transport=t,
                     sleep=sleeps.append, clock=lambda: float(next(clock)), **kw)
    return c, t, sleeps


# ---------- gate + client ----------

def test_gate_blocks_before_any_request(tmp_path: Path):
    c, t, _ = client(tmp_path, [], gate=gate(allowed=False))
    with pytest.raises(GateDenied):
        c.generate(purpose="x", deck_ids=[DECK], profile_ids=[], parts=[text_part("hi")])
    c2, t2, _ = client(tmp_path, [], gate=gate(consent=False))
    with pytest.raises(GateDenied):
        c2.generate(purpose="x", deck_ids=[DECK], profile_ids=["p00"], parts=[text_part("hi")])
    with pytest.raises(GateDenied):  # 모르는 덱 = 허용 안 됨
        c2.generate(purpose="x", deck_ids=["other"], profile_ids=[], parts=[text_part("hi")])
    with pytest.raises(GateDenied):  # 덱을 밝히지 않은 호출 (질의 정리만 예외)
        c2.generate(purpose="analyze:B1", deck_ids=[], profile_ids=[], parts=[text_part("hi")])
    with pytest.raises(GateDenied):  # 예외는 purpose == "query"일 때만
        c2.generate(purpose="query-but-not-really", deck_ids=[], profile_ids=[], parts=[text_part("hi")])
    assert t.calls == [] and t2.calls == []
    with pytest.raises(TypeError):
        GeminiClient(None, tmp_path, tmp_path / "l")


def test_client_schema_cache_log_and_no_secrets(tmp_path: Path):
    c, t, _ = client(tmp_path, [(200, ok_response('{"query": "kv cache reuse"}'))])
    schema = {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}
    r = c.generate(purpose="query", deck_ids=[], profile_ids=["p00"], parts=[text_part("p")], system="sys", schema=schema)
    assert r.data == {"query": "kv cache reuse"} and r.text == '{"query": "kv cache reuse"}'  # thought 파트는 뺀다
    assert r.model_version == "gemini-test-001" and r.usage["thoughtsTokenCount"] == 7 and not r.cached
    body = t.calls[0]["body"]
    assert body["generationConfig"]["responseFormat"]["text"]["schema"] == schema
    assert body["systemInstruction"] == {"parts": [{"text": "sys"}]}
    assert t.calls[0]["headers"]["x-goog-api-key"] == "test-key"
    # 같은 요청은 캐시에서 (전송 없음)
    r2 = c.generate(purpose="query", deck_ids=[], profile_ids=["p00"], parts=[text_part("p")], system="sys", schema=schema)
    assert r2.cached and r2.data == r.data and len(t.calls) == 1
    # 표본 번호가 다르면 다른 요청
    c.transport = FakeTransport([(200, ok_response('{"query": "other"}'))])
    r3 = c.generate(purpose="query", deck_ids=[], profile_ids=["p00"], parts=[text_part("p")], system="sys", schema=schema, sample=1)
    assert r3.data == {"query": "other"}
    log = (tmp_path / "log.jsonl").read_text(encoding="utf-8")
    assert "test-key" not in log and "kv cache reuse" not in log and '"cache_hit"' in log
    assert "test-key" not in "".join(p.read_text(encoding="utf-8") for p in (tmp_path / "cache").glob("*.json"))


def test_client_retries_then_stops_on_daily_quota(tmp_path: Path):
    err503 = json.dumps({"error": {"code": 503, "status": "UNAVAILABLE", "message": "high demand"}}).encode()
    c, t, sleeps = client(tmp_path, [(503, err503), (0, b"timeout"), (200, ok_response("hello"))])
    r = c.generate(purpose="x", deck_ids=[DECK], profile_ids=[], parts=[text_part("hi")])
    backoff = [x for x in sleeps if x >= 5.0]  # 요청 간 최소 간격 대기(4초 미만)는 빼고
    assert r.text == "hello" and len(t.calls) == 3 and backoff == [5.0, 10.0]
    # 실제 Google 오류 형식: details[].violations[].quotaId에 PerDay
    quota = json.dumps({"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "You exceeded your current quota.",
                                  "details": [{"@type": "type.googleapis.com/google.rpc.QuotaFailure",
                                               "violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]},
                                              {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "37s"}]}}).encode()
    c2, t2, _ = client(tmp_path / "b", [(429, quota)])
    with pytest.raises(QuotaExceeded):
        c2.generate(purpose="x", deck_ids=[DECK], profile_ids=[], parts=[text_part("hi")])
    assert len(t2.calls) == 1
    # 분당 한도: retryDelay를 따르고, 계속 429면 QuotaExceeded로 멈춘다
    per_min = json.dumps({"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "rate",
                                    "details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "37s"}]}}).encode()
    c4, t4, sleeps4 = client(tmp_path / "d", [(429, per_min)] * 3, max_retries=2)
    with pytest.raises(QuotaExceeded):
        c4.generate(purpose="x", deck_ids=[DECK], profile_ids=[], parts=[text_part("hi")])
    assert len(t4.calls) == 3 and [x for x in sleeps4 if x >= 5] == [37.0, 37.0]
    long_wait = json.dumps({"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "rate",
                                      "details": [{"retryDelay": "3600s"}]}}).encode()
    c6, t6, sleeps6 = client(tmp_path / "f", [(429, long_wait)])
    with pytest.raises(QuotaExceeded):  # 한 시간 기다리라면 기다리지 않고 멈춘다
        c6.generate(purpose="x", deck_ids=[DECK], profile_ids=[], parts=[text_part("hi")])
    assert not [x for x in sleeps6 if x >= 5]
    bad = json.dumps({"error": {"code": 400, "status": "INVALID_ARGUMENT", "message": "bad"}}).encode()
    c3, t3, _ = client(tmp_path / "c", [(400, bad)])
    with pytest.raises(LLMError):
        c3.generate(purpose="x", deck_ids=[DECK], profile_ids=[], parts=[text_part("hi")])
    assert len(t3.calls) == 1  # 400은 다시 보내지 않는다


def test_client_falls_back_to_legacy_schema_field(tmp_path: Path):
    bad = json.dumps({"error": {"code": 400, "status": "INVALID_ARGUMENT", "message": "Unknown name \"responseFormat\""}}).encode()
    c, t, _ = client(tmp_path, [(400, bad), (200, ok_response('{"a": 1}'))])
    r = c.generate(purpose="x", deck_ids=[DECK], profile_ids=[], parts=[text_part("hi")], schema={"type": "object"})
    assert r.data == {"a": 1} and "responseJsonSchema" in t.calls[1]["body"]["generationConfig"]


def test_client_rejects_blocked_truncated_and_offline(tmp_path: Path):
    blocked = json.dumps({"promptFeedback": {"blockReason": "SAFETY"}}).encode()
    c, _, _ = client(tmp_path, [(200, blocked)])
    with pytest.raises(Blocked):
        c.generate(purpose="x", deck_ids=[DECK], profile_ids=[], parts=[text_part("hi")])
    cut = json.dumps({"candidates": [{"content": {"parts": [{"text": '{"a":'}]}, "finishReason": "MAX_TOKENS"}]}).encode()
    c2, _, _ = client(tmp_path / "b", [(200, cut)])
    with pytest.raises(LLMError):
        c2.generate(purpose="x", deck_ids=[DECK], profile_ids=[], parts=[text_part("hi")], schema={"type": "object"})
    safety = json.dumps({"candidates": [{"content": {"parts": [{"text": "partial"}]}, "finishReason": "SAFETY"}]}).encode()
    c5, _, _ = client(tmp_path / "e", [(200, safety)])
    with pytest.raises(LLMError):  # 스키마 없는 응답도 정상 종료가 아니면 저장하지 않는다
        c5.generate(purpose="x", deck_ids=[DECK], profile_ids=[], parts=[text_part("hi")])
    assert not list((tmp_path / "e" / "cache").glob("*.json")) if (tmp_path / "e" / "cache").exists() else True
    c3, t3, _ = client(tmp_path / "c", [], offline=True)
    with pytest.raises(LLMError):
        c3.generate(purpose="x", deck_ids=[DECK], profile_ids=[], parts=[text_part("hi")])
    assert image_part(b"\x89PNG")["inlineData"]["mimeType"] == "image/png"


# ---------- prompts / analyze ----------

def deck_input() -> DeckInput:
    return DeckInput(DECK, "CacheSlide talk", "An abstract.", SLIDES)


def test_build_prompt_conditions_share_inputs():
    d = deck_input()
    s0, u0, sch0 = build_prompt("B0", PROFILE, d, [])
    s1, u1, sch1 = build_prompt("B1", PROFILE, d, [])
    assert s0 is None and sch0 is None and u0.endswith(B0_REQUEST)
    assert s1 and sch1 == ANALYSIS_SCHEMA_FLAT and u1 == u0[: -len(B0_REQUEST)].rstrip()  # 같은 입력 텍스트
    assert "[slide_id: kv/s002]" in u1 and "kv/s003" not in u1  # 추출 실패 슬라이드는 빠진다
    _, ua, _ = build_prompt("ours_a", PROFILE, d, ["kv/s002"])
    assert "[slide_id: kv/s002]" in ua and "[slide_id: kv/s001]" not in ua
    _, ub, _ = build_prompt("ours_b", PROFILE, d, ["kv/s002", "kv/s001"])
    assert "kv/s002, kv/s001" in ub and "[slide_id: kv/s001]" in ub
    with pytest.raises(ValueError):
        build_prompt("ours_a", PROFILE, d, [])
    assert set(CONDITIONS) == {"B0", "B1", "ours_a", "ours_b"} and len(prompt_sha()) == 16
    assert len({prompt_sha(k) for k in ("analysis", "query", "vlm", "judge", "summary", "recommend")}) == 6


def test_run_one_records_metadata(tmp_path: Path):
    out = {"facts": [{"text": "t", "claim_en": "c", "evidence": [{"slide_id": "kv/s002", "quote": "q"}]}], "ideas": []}
    c, t, _ = client(tmp_path, [(200, ok_response(json.dumps(out)))])
    rec = run_one(c, "ours_a", PROFILE, deck_input(), ["kv/s002"], 0)
    assert rec["output"]["conditions"] == [] and rec["provided_slide_ids"] == ["kv/s002"]
    assert rec["prompt_sha"] == prompt_sha() and rec["model_version"] == "gemini-test-001"
    c2, _, _ = client(tmp_path / "b", [(200, ok_response("자유형 답"))])
    rec0 = run_one(c2, "B0", PROFILE, deck_input(), [], 1)
    assert rec0["output"] == {"free_text": "자유형 답"} and rec0["sample"] == 1


# ---------- verify ----------

def test_quote_matching_and_numbers():
    text = "CacheSlide reduces TTFT\nby 3.11x compared to prefix-caching on agent workloads"
    assert quote_in("reduces TTFT by 3.11x compared", text)
    assert not quote_in("CacheSlide reduces TTFT ... prefix caching on agent", text)  # 생략 부호가 든 인용은 인정 안 함
    assert not quote_in("Our method does ... improve accuracy on", "Our method does not improve accuracy on X")
    assert not quote_in("We … use caching here", "We do not use caching here")
    assert not quote_in("prefix caching ... CacheSlide reduces TTFT", text)  # 순서가 틀림
    assert not quote_in("reduces TTFT by", text)  # 4단어 미만
    assert not quote_in("reduces latency by 3.11x", text)
    assert numbers("3.11x 와 1,250개, 40%, 2배, 7") == {"3.11", "1250", "40", "2", "7"}
    assert numbers("3.11x, 2026, 7개, 2배", significant_only=True) == {"3.11", "2026", "2"}
    assert numbers("정확도가30%") == {"30"}  # 한글 바로 뒤 숫자
    assert numbers("batch 16,32,64") == {"16", "32", "64"} and numbers("1,250 req") == {"1250"}
    from conflab.verify import missing_numbers
    assert missing_numbers(["3.5x faster"], ["improves 3.5% latency"]) == ["3.5x"]  # 단위가 다르면 불일치
    assert missing_numbers(["3.11x"], ["3.11–4.3×"]) == [] and missing_numbers(["40%"], ["over 40 % of"]) == []


def test_code_check_reasons():
    good = {"text": "TTFT가 3.11배 줄었다", "claim_en": "TTFT drops by 3.11x",
            "evidence": [{"slide_id": "kv/s002", "quote": "reduces TTFT by 3.11x compared to prefix caching"}]}
    assert code_check(good, DECK, BY_ID).ok
    assert code_check({**good, "evidence": []}, DECK, BY_ID).reasons == ["no_evidence"]
    bad_num = {**good, "claim_en": "TTFT drops by 7.5x"}
    assert "number_mismatch:7.5x" in code_check(bad_num, DECK, BY_ID).reasons
    failed = {**good, "evidence": [{"slide_id": "kv/s003", "quote": "x y z"}]}
    assert code_check(failed, DECK, BY_ID).reasons[0].startswith("extraction_failed")
    unknown = {**good, "evidence": [{"slide_id": "kv/s099", "quote": "x y z"}]}
    assert code_check(unknown, DECK, BY_ID).reasons[0].startswith("unknown_slide")
    not_given = code_check(good, DECK, BY_ID, provided={"kv/s001"})
    assert not not_given.ok and "not_provided:kv/s002" in not_given.reasons
    ocr = {"text": "처리량 1,250", "claim_en": "throughput 1,250 requests per second",
           "evidence": [{"slide_id": "kv/s004", "quote": "Throughput improves 1,250 requests per second"}]}
    c = code_check(ocr, DECK, BY_ID)
    assert c.ok and c.evidence[0]["ocr"] and c.evidence[0]["tier"] == "T2"


class FakeScorer:
    model_id = "fake/minicheck"
    revision = "r0"

    def __init__(self, probs):
        self.probs = list(probs)
        self.seen = []

    def score(self, docs, claims):
        self.seen.append((docs, claims))
        return [self.probs.pop(0) for _ in claims]


def record(facts) -> dict:
    return {"profile_id": "p00", "deck_id": DECK, "condition": "ours_b", "sample": 0, "provided_slide_ids": None,
            "output": {"facts": facts, "ideas": [{"text": "i", "slide_ids": ["kv/s002", "kv/s003", "zz/s001"]}],
                       "conditions": [], "follow_ups": []}}


GOOD = {"text": "TTFT 3.11배 감소", "claim_en": "CacheSlide reduces TTFT by 3.11x",
        "evidence": [{"slide_id": "kv/s002", "quote": "reduces TTFT by 3.11x compared to prefix caching"}]}


def test_verify_record_statuses_and_judge():
    bad = {**GOOD, "evidence": [{"slide_id": "kv/s001", "quote": "this is not on the slide"}]}
    scorer = FakeScorer([0.9])
    out = verify_record(record([GOOD, bad]), BY_ID, "CacheSlide talk", scorer)
    f_good, f_bad = out["output"]["facts"]
    assert f_good["evidence_status"] == "verified" and f_good["verification"]["minicheck"] == 0.9
    assert f_bad["evidence_status"] == "insufficient" and "quote_not_found:kv/s001" in f_bad["verification"]["reasons"]
    assert len(scorer.seen[0][1]) == 1  # 코드 검사를 통과한 것만 의미 검사
    assert "CacheSlide talk" in scorer.seen[0][0][0]  # 전제에 발표 제목을 붙인다
    idea = out["output"]["ideas"][0]
    assert idea["slide_ids"] == ["kv/s002"] and idea["label"] == "AI 제안 · 연구자 검토 필요"
    low = verify_record(record([GOOD]), BY_ID, "t", FakeScorer([0.1]))["output"]["facts"][0]
    assert low["evidence_status"] == "insufficient" and low["verification"]["reasons"] == ["minicheck=0.10<0.5"]
    # 애매한 구간 → 판정 모델. 판정 인용도 코드로 다시 확인
    calls = []

    def judge(text, claim, slides, pid):
        calls.append((slides, pid))
        return {"verdict": "supported", "slide_id": "kv/s002", "quote": "reduces TTFT by 3.11x compared", "reason": "", "model": "j"}

    mid = verify_record(record([GOOD]), BY_ID, "t", FakeScorer([0.45]), judge)["output"]["facts"][0]
    assert mid["evidence_status"] == "verified" and mid["verification"]["judge"]["quote_checked"]
    assert calls[0][0][0][0] == "kv/s002" and calls[0][1] == "p00"
    # 판정 모델이 있으면 MiniCheck가 높아도 판정한다 (사용자에게 보이는 text가 한국어)
    calls.clear()
    verify_record(record([GOOD]), BY_ID, "t", FakeScorer([0.95]), judge)
    assert len(calls) == 1
    # MiniCheck가 VETO 미만이면 판정이 지지해도 근거 부족
    vetoed = verify_record(record([GOOD]), BY_ID, "t", FakeScorer([0.05]), judge)["output"]["facts"][0]
    assert vetoed["evidence_status"] == "insufficient" and "minicheck=0.05<0.2" in vetoed["verification"]["reasons"][0]

    def broken_judge(text, claim, slides, pid):
        raise RuntimeError("api down")

    broke = verify_record(record([GOOD]), BY_ID, "t", FakeScorer([0.9]), broken_judge)["output"]["facts"][0]
    assert broke["evidence_status"] == "insufficient" and "judge_error" in broke["verification"]["judge"]["reason"]
    spaced = {**GOOD, "evidence": [{"slide_id": " kv/s002 ", "quote": GOOD["evidence"][0]["quote"]}]}
    sp = verify_record(record([spaced]), BY_ID, "CacheSlide talk", FakeScorer([0.9]), judge)["output"]["facts"][0]
    assert sp["evidence_status"] == "verified" and sp["evidence"][0]["slide_id"] == "kv/s002"

    def lying_judge(text, claim, slides, pid):
        return {"verdict": "supported", "slide_id": "kv/s002", "quote": "made up supporting sentence here", "reason": ""}

    lied = verify_record(record([GOOD]), BY_ID, "t", FakeScorer([0.45]), lying_judge)["output"]["facts"][0]
    assert lied["evidence_status"] == "insufficient" and "judge_quote_not_found" in lied["verification"]["reasons"][0]
    no_judge = verify_record(record([GOOD]), BY_ID, "t", FakeScorer([0.6]))["output"]["facts"][0]
    assert no_judge["evidence_status"] == "verified" and no_judge["verification"]["judge"]["reason"] == "judge unavailable"
    assert no_judge["verification"]["korean_text_unchecked"] is True


def test_b0_claims_find_slide_mentions():
    text = ("CacheSlide는 TTFT를 줄입니다 (slide 2).\n- 슬라이드 4의 메모리 결과도 참고하세요.\n짧음.\n"
            "[slide_id: kv/s001] 위치를 고려합니다 정말로.\nThe results 3 times better overall here.\n"
            "4번 슬라이드와 s002를 함께 보세요 지금.")
    claims = b0_claims(text, DECK, BY_ID)
    assert [c["slide_ids"] for c in claims] == [["kv/s002"], ["kv/s004"], ["kv/s001"], [], ["kv/s004", "kv/s002"]]
    assert [c["slide_ids"] for c in b0_claims("On page 2, 4 baselines were compared here.", DECK, BY_ID)] == [["kv/s002"]]
    assert [c["slide_ids"] for c in b0_claims("Slides 1, 2 and 4 show the results clearly.", DECK, BY_ID)] == [["kv/s001", "kv/s002", "kv/s004"]]
    two = b0_claims("We test the Model A. It runs very fast here. See Fig. 3 for more details please.", DECK, BY_ID)
    assert [c["text"] for c in two] == ["We test the Model A.", "It runs very fast here.", "See Fig. 3 for more details please."]


# ---------- fact labels ----------

def verified_records() -> list[dict]:
    recs = []
    for cond, prob in (("ours_b", 0.9), ("B1", 0.9)):
        r = record([GOOD, {**GOOD, "text": "숫자 없음", "claim_en": "CacheSlide is position aware",
                           "evidence": [{"slide_id": "kv/s001", "quote": "Position aware KV cache reuse"}]}])
        r["condition"] = cond
        recs.append(verify_record(r, BY_ID, "t", FakeScorer([prob, prob])))
    return recs


def test_items_corruptions_and_metrics(tmp_path: Path):
    b0 = [{"profile_id": "p00", "deck_id": DECK, "condition": "B0", "sample": 0, "output": {"free_text": "CacheSlide reduces TTFT a lot (slide 2)."}}]
    items = items_from_records(verified_records(), b0, BY_ID)
    assert {it["condition"] for it in items} == {"ours_b", "B1", "B0"} and len({it["item_id"] for it in items}) == len(items)
    corrupt = make_corruptions(items, BY_ID, 5, seed=1)
    assert corrupt and all(c["condition"] == "corrupt" and c["source_item"] for c in corrupt)
    import random
    c = corrupt_fact(items[0], ["kv/s001", "kv/s002", "kv/s004"], random.Random(0))
    assert c["corrupt_type"] in ("number", "slide_swap")
    if c["corrupt_type"] == "number":
        assert "3.11" not in c["claim_en"]
    # 라벨 → 지표
    labels_csv = tmp_path / "l.csv"
    rows = ["item_id,label,cited_support,other_slides,annotator,labeled_at"]
    for it in items:
        if it["condition"] == "ours_b":
            rows.append(f"{it['item_id']},supported,{';'.join(it['slide_ids'])},,kim,")
        elif it["condition"] == "B1":
            rows.append(f"{it['item_id']},not_supported,,kv/s004,kim,")
        else:
            rows.append(f"{it['item_id']},not_a_claim,,,kim,")
    labels_csv.write_text("\n".join(rows) + "\n", encoding="utf-8")
    labels = read_fact_labels([labels_csv])
    metrics, summary = fact_metrics(items, labels)
    by = {r["condition"]: r for r in metrics}
    assert by["ours_b"]["support_strict"]["rate"] == 1.0 and by["ours_b"]["citation_precision"]["rate"] == 1.0
    assert by["B1"]["misattributed"]["rate"] == 1.0 and by["B0"]["n_claims"] == 0
    assert summary["verifier"]["tp"] == 2 and summary["verifier"]["fp"] == 2  # B1 fact도 검증기는 verified였다
    html_out = build_fact_html(items + corrupt, BY_ID, {DECK: "Talk"}, tmp_path / "ex", tmp_path / "r" / "f.html", "all", 1)
    doc = html_out.read_text(encoding="utf-8")
    assert "ours_b" not in doc and "corrupt" not in doc and "verified" not in doc  # 블라인드
    assert doc.count('class="card"') == len(items) + len(corrupt)
    # 영어 문장·인용 표시를 넣지 않는다 (B0가 형식으로, 검증 결과가 표시 유무로 드러나지 않게)
    assert "<mark>" not in doc
    assert 'class="claim-en"' not in doc


def test_metrics_recall_misattribution_and_adjudication(tmp_path: Path):
    from conflab.factlabel import final_labels
    items = [
        {"item_id": "a", "condition": "B0", "slide_ids": [], "verifier": None, "has_numbers": False, "number_ok": None},
        {"item_id": "b", "condition": "B0", "slide_ids": ["kv/s002"], "verifier": None, "has_numbers": False, "number_ok": None},
        {"item_id": "c", "condition": "ours_b", "slide_ids": ["kv/s002"], "verifier": "verified", "has_numbers": True, "number_ok": True},
    ]
    head = "item_id,label,cited_support,other_slides,annotator,labeled_at\n"
    f1 = tmp_path / "kim.csv"
    f1.write_text(head + "a,supported,,kv/s004,kim,\nb,supported,kv/s002,,kim,\nc,supported,kv/s002,,kim,\n", encoding="utf-8")
    f2 = tmp_path / "lee.csv"
    f2.write_text(head + "a,supported,,kv/s004,lee,\nb,supported,kv/s002,,lee,\nc,not_supported,,,lee,\n", encoding="utf-8")
    labels = read_fact_labels([f1, f2])
    rows, summary = fact_metrics(items, labels)
    b0 = next(r for r in rows if r["condition"] == "B0")
    # 인용 없는 주장(a)은 재현율 분모에 들어가고(0점), 오귀속으로 세지 않는다
    assert b0["citation_recall"]["rate"] == 0.5 and b0["misattributed"]["k"] == 0 and b0["uncited"]["rate"] == 0.5
    assert summary["unresolved_disagreements"] == 1 and not any(r["condition"] == "ours_b" for r in rows)
    adj = tmp_path / "adj.csv"
    adj.write_text(head + "c,partial,kv/s002,,agreed,\n", encoding="utf-8")
    rows2, summary2 = fact_metrics(items, labels, read_fact_labels([adj]))
    ours = next(r for r in rows2 if r["condition"] == "ours_b")
    assert ours["support_lenient"]["rate"] == 0.5 and summary2["unresolved_disagreements"] == 0
    k = summary2["kappa"]["kim|lee"]
    assert k["n"] == 3 and k["disagreements"] == 1  # κ는 원래 라벨로 (확정 라벨은 안 씀)
    assert final_labels(labels, None)[1] == ["c"]
    bad_adj = tmp_path / "bad_adj.csv"
    bad_adj.write_text(head + "c,partial,,,a1,\nc,supported,,,a2,\n", encoding="utf-8")
    with pytest.raises(ValueError):
        fact_metrics(items, labels, read_fact_labels([bad_adj]))


def test_prefs_dedupes_reexports(tmp_path: Path):
    mapping = {"q1": {"deck_id": DECK, "A": "ours_b", "B": "B1"}}
    head = "pair_id,choice,annotator,labeled_at\n"
    f = tmp_path / "p.csv"
    f.write_text(head + "q1,B,owner,2026-11-10T01:00\n", encoding="utf-8")
    g = tmp_path / "p2.csv"
    g.write_text(head + "q1,A,owner,2026-11-10T02:00\n", encoding="utf-8")
    res = prefs_metrics([f, g, g], mapping)
    assert res["vs"]["B1"]["decided"] == 1 and res["vs"]["B1"]["ours_wins"] == 1  # 마지막 기록 1건만


def test_fact_labels_reject_conflicts(tmp_path: Path):
    f = tmp_path / "x.csv"
    f.write_text("item_id,label,cited_support,other_slides,annotator,labeled_at\nf1,maybe,,,kim,\n", encoding="utf-8")
    with pytest.raises(ValueError):
        read_fact_labels([f])
    f.write_text("item_id,label,cited_support,other_slides,annotator,labeled_at\nf1,supported,,,,\n", encoding="utf-8")
    with pytest.raises(ValueError):
        read_fact_labels([f])


# ---------- prefs ----------

def test_prefs_pairs_blind_and_metrics(tmp_path: Path):
    recs = {}
    for cond in ("ours_b", "B1"):
        r = verified_records()[0] if cond == "ours_b" else verified_records()[1]
        recs[("p00", DECK, cond, 0)] = r
    recs[("p00", DECK, "B0", 0)] = {"profile_id": "p00", "deck_id": DECK, "condition": "B0", "sample": 0, "output": {"free_text": "자유형"}}
    raw_b1 = record([GOOD, {**GOOD, "text": "검증 안 된 기준 문장", "evidence": [{"slide_id": "kv/s001", "quote": "not on slide at all here"}]}])
    raw_b1["condition"] = "B1"
    recs[("p00", DECK, "B1", 0)] = raw_b1  # B1은 원본 (검증 없음 조건)
    ours1 = verified_records()[0]
    ours1["sample"] = 1
    ours1["output"]["facts"][0]["text"] = "두 번째 표본 문장"
    recs[("p00", DECK, "ours_b", 1)] = ours1
    pairs = make_pairs(recs, "p00", [DECK])
    assert len(pairs) == 2 and all("ours_b" in (p["A"], p["B"]) for p in pairs)
    by_base = {(p["B"] if p["A"] == "ours_b" else p["A"]): p for p in pairs}
    ours_of = lambda p: p["a_record"] if p["A"] == "ours_b" else p["b_record"]
    assert ours_of(by_base["B1"])["sample"] == 0 and ours_of(by_base["B0"])["sample"] == 1  # 쌍마다 다른 ours 표본
    out = build_prefs_html(PROFILE, pairs, {DECK: "Talk"}, tmp_path / "p.html")
    doc = out.read_text(encoding="utf-8")
    assert "ours_b" not in doc and "B1" not in doc and "근거 확인됨" not in doc
    assert "검증 안 된 기준 문장" in doc  # B1은 검증으로 거르지 않는다
    del recs[("p00", DECK, "ours_b", 1)]
    only = make_pairs(recs, "p00", [DECK])  # s1이 없으면 B0 쌍은 만들지 않는다 (같은 ours를 두 번 쓰지 않음)
    assert [(p["A"], p["B"]) for p in only] in ([("ours_b", "B1")], [("B1", "ours_b")])
    write_map(tmp_path / "map.json", pairs)
    mapping = json.loads((tmp_path / "map.json").read_text(encoding="utf-8"))
    rows = ["pair_id,choice,a_fit,a_specific,a_feasible,a_useful,a_traceable,b_fit,b_specific,b_feasible,b_useful,b_traceable,annotator,labeled_at"]
    for p in pairs:
        ours_side = "A" if p["A"] == "ours_b" else "B"
        ours, base = "5,4,4,5,5", "2,2,3,2,1"
        rows.append(f"{p['pair_id']},{ours_side},{ours if ours_side == 'A' else base},{base if ours_side == 'A' else ours},p00,")
    lab = tmp_path / "prefs.csv"
    lab.write_text("\n".join(rows) + "\n", encoding="utf-8")
    res = prefs_metrics([lab], mapping)
    assert res["vs"]["B1"]["win_rate"] == 1.0 and res["vs"]["B0"]["decided"] == 1
    assert res["scores"]["ours_b"]["fit"] == 5.0


# ---------- report ----------

def test_reports_escape_and_label_suggestions(tmp_path: Path):
    rec = verified_records()[0]
    rec.update(model="gemini-test", model_version="v", created_at="2026-11-10", prompt_sha="abc", retrieved=["kv/s002"],
               retrieval_qtype="raw")
    rec["output"]["facts"][0]["text"] = "<script>x</script> TTFT"
    out = build_analysis_report(PROFILE, [rec], BY_ID, {DECK: "Talk"}, tmp_path / "ex", tmp_path / "a.html", "실제 데이터")
    doc = out.read_text(encoding="utf-8")
    assert "<script>x" not in doc and "AI 제안 · 연구자 검토 필요" in doc and "근거 확인됨" in doc
    runs = {("slide", "rrf_all", "raw", "p00"): [("kv/s001", 0.5), ("kv/s002", 0.4)]}
    we = build_worked_example(PROFILE, rec, 0, BY_ID, {DECK: "Talk"}, runs, tmp_path / "ex", None, tmp_path / "w.html", "실제 데이터")
    wdoc = we.read_text(encoding="utf-8")
    assert "<td>2</td>" in wdoc and "1위 / 상위 1개에 포함" in wdoc and "<mark>" in wdoc and "아직 없음" in wdoc


# ---------- judge ----------

class FakeAnthropic:
    def __init__(self, text, model="claude-opus-5-5", stop="end_turn"):
        outer = self

        class Messages:
            def create(self, **kw):
                outer.kwargs = kw
                block = type("B", (), {"type": "text", "text": text})()
                usage = type("U", (), {"input_tokens": 10, "output_tokens": 5})()
                return type("R", (), {"content": [block], "stop_reason": stop, "model": model, "usage": usage})()

        self.beta = type("Beta", (), {"messages": Messages()})()


def test_anthropic_judge_gate_cache_and_fallback_flag(tmp_path: Path):
    fake = FakeAnthropic(json.dumps({"verdict": "supported", "slide_id": "kv/s002", "quote": "q", "reason": "r"}))
    j = AnthropicJudge(gate(), tmp_path, tmp_path / "log.jsonl", model="claude-opus-5-5", client=fake)
    r = j("텍스트", "claim", [("kv/s002", "slide text")], "p00")
    assert r["verdict"] == "supported" and r["fallback"] is False
    assert fake.kwargs["output_config"]["format"]["type"] == "json_schema" and fake.kwargs["fallbacks"] == "default"
    assert "p00" not in json.dumps(fake.kwargs, ensure_ascii=False)  # 프로필은 보내지 않는다
    fake.kwargs = None
    assert j("텍스트", "claim", [("kv/s002", "slide text")], "p00")["verdict"] == "supported" and fake.kwargs is None  # 캐시
    no_consent = AnthropicJudge(gate(judge=False), tmp_path / "nc", tmp_path / "log.jsonl", client=fake)
    with pytest.raises(GateDenied):  # 동의 2번이 없는 프로필의 결과는 보내지 않는다
        no_consent("t", "c", [("kv/s002", "x")], "p00")
    denied = AnthropicJudge(gate(allowed=False), tmp_path, tmp_path / "log.jsonl", client=fake)
    with pytest.raises(GateDenied):
        denied("t", "c", [("kv/s002", "x")], "p00")
    other = AnthropicJudge(gate(), tmp_path / "o", tmp_path / "log.jsonl", model="claude-opus-5-5",
                           client=FakeAnthropic(json.dumps({"verdict": "partial", "slide_id": "", "quote": "", "reason": ""}), model="claude-opus-4-8"))
    assert other("a", "b", [("kv/s001", "x")], "p00")["fallback"] is True
    refused = AnthropicJudge(gate(), tmp_path / "r", tmp_path / "log.jsonl", client=FakeAnthropic("", stop="refusal"))
    assert refused("a", "b", [("kv/s001", "x")], "p00")["verdict"] is None


# ---------- 3단계: 요약·추천 ----------

def test_summarize_checks_quotes(tmp_path: Path):
    from conflab.stage3 import summarize
    out = {"sentences": [
        {"text": "TTFT가 3.11배 줄었다", "evidence": [{"slide_id": "kv/s002", "quote": "reduces TTFT by 3.11x compared to prefix caching"}]},
        {"text": "지어낸 문장", "evidence": [{"slide_id": "kv/s001", "quote": "this sentence is not on the slide"}]},
    ]}
    c, t, _ = client(tmp_path, [(200, ok_response(json.dumps(out)))])
    res = summarize(c, deck_input(), BY_ID)
    assert [s["evidence_status"] for s in res["sentences"]] == ["verified", "insufficient"]
    assert "발언" in res["note"] and t.calls[0]["body"]["systemInstruction"]
    assert "p00" not in json.dumps(t.calls[0]["body"], ensure_ascii=False)  # 요약에는 프로필을 보내지 않는다


def test_recommend_reasons_and_slide_cleanup(tmp_path: Path):
    from conflab.stage3 import recommend
    reply = {"reason": "프로필의 KV cache 재사용과 직접 관련", "slide_ids": ["kv/s002", "kv/s003", "other/s001"]}
    c, t, _ = client(tmp_path, [(200, ok_response(json.dumps(reply, ensure_ascii=False)))])
    res = recommend(c, PROFILE, [DECK], {DECK: deck_input()}, {DECK: ["kv/s002", "kv/s001"]}, BY_ID, n=5)
    item = res["items"][0]
    assert item["rank"] == 1 and item["slide_ids"] == ["kv/s002"] and item["dropped_slide_ids"] == ["kv/s003", "other/s001"]
    assert item["label"] == "AI 생성" and "[slide_id: kv/s002]" in t.calls[0]["body"]["contents"][0]["parts"][0]["text"]


# ---------- B2 kit/import, run files, extraction summary (review fixes) ----------

DECK_HEADER = "deck_id\tvenue\tyear\trole\tprior_stars\tfetch\tlicense_status\ttitle\tslides_url\tabstract_url\tai_processing\n"


def b2_setup(tmp_path: Path, ai: str = "allowed", consent: dict | None = None) -> list[str]:
    decks = tmp_path / "decks.tsv"
    decks.write_text(DECK_HEADER + f"{DECK}\tX\t2026\tcandidate\t3\tauto\tno-explicit-license\tKV deck\thttps://e.org/a.pdf\t\t{ai}\n",
                     encoding="utf-8")
    (tmp_path / "ex" / DECK).mkdir(parents=True)
    (tmp_path / "ex" / DECK / "slides.jsonl").write_text("\n".join(json.dumps(s) for s in SLIDES) + "\n", encoding="utf-8")
    prof = tmp_path / "p00.json"
    prof.write_text(json.dumps({**PROFILE, "consent": consent if consent is not None else {"llm": True, "b2": True}}), encoding="utf-8")
    return ["--profiles", str(prof), "--decks", str(decks), "--extracted", str(tmp_path / "ex"),
            "--abstracts", str(tmp_path / "ab"), "--out", str(tmp_path / "b2")]


def test_b2_kit_requires_consent_and_ai_allowed(tmp_path: Path):
    from conflab.__main__ import main

    kit = tmp_path / "b2" / f"p00_{DECK}_chatgpt"
    for n, (ai, consent) in enumerate((("not_allowed", None), ("allowed", {"llm": True}), ("allowed", {"b2": True}))):
        (tmp_path / f"case{n}").mkdir()
        args = b2_setup(tmp_path / f"case{n}", ai, consent)
        assert main(["b2-kit", *args, "--product", "chatgpt"]) == 2
        assert not Path(args[-1]).exists()  # 아무것도 쓰지 않는다
    args = b2_setup(tmp_path)
    assert main(["b2-kit", *args, "--product", "chatgpt"]) == 0
    proto = (kit / "protocol.md").read_text(encoding="utf-8")
    burden = proto.split("`")[1:][[i for i, x in enumerate(proto.split("`")[1:]) if x.endswith("burden.tsv")][0]]
    assert Path(burden).is_absolute()
    assert "b2-import --profile p00 --deck kv --product chatgpt" in proto


def test_b2_import_per_product_and_no_silent_overwrite(tmp_path: Path):
    from conflab.__main__ import main

    args = b2_setup(tmp_path)
    common = ["--profile", "p00", "--deck", DECK, "--decks", args[3], "--kits", str(tmp_path / "b2"),
              "--analyses", str(tmp_path / "an")]
    assert main(["b2-import", *common, "--product", "notebooklm"]) == 2  # 키트 없음
    for product in ("notebooklm", "chatgpt"):
        assert main(["b2-kit", *args, "--product", product]) == 0
        (tmp_path / "b2" / f"p00_{DECK}_{product}" / "answer.md").write_text(f"{product} answer about slide 2 results here.",
                                                                            encoding="utf-8")
        assert main(["b2-import", *common, "--product", product]) == 0
    saved = {p.parent.name: json.loads(p.read_text(encoding="utf-8")) for p in (tmp_path / "an").glob("*/*/*/s0.json")}
    assert set(saved) == {"B2_notebooklm", "B2_chatgpt"}  # 두 제품이 서로 덮어쓰지 않는다
    assert saved["B2_chatgpt"]["output"]["free_text"].startswith("chatgpt")
    assert main(["b2-import", *common, "--product", "chatgpt"]) == 2  # 이미 있으면 거부
    (tmp_path / "b2" / f"p00_{DECK}_chatgpt" / "answer.md").write_text("new chatgpt answer for slide 2 here.", encoding="utf-8")
    assert main(["b2-import", *common, "--product", "chatgpt", "--force"]) == 0
    assert json.loads((tmp_path / "an" / "p00" / DECK / "B2_chatgpt" / "s0.json").read_text())["output"]["free_text"].startswith("new")
    bad = [*common]
    bad[bad.index(DECK)] = "nope"
    assert main(["b2-import", *bad, "--product", "chatgpt"]) == 2  # 모르는 덱


def test_free_text_conditions_and_repeated_sentences():
    from conflab.factlabel import is_free_text
    from conflab.report import COND_NAMES

    assert is_free_text("B0") and is_free_text("B2_chatgpt") and not is_free_text("B1") and not is_free_text("ours_b")
    assert {"B2_notebooklm", "B2_chatgpt"} <= set(COND_NAMES)
    rec = {"profile_id": "p00", "deck_id": DECK, "condition": "B2_chatgpt", "sample": 0,
           "output": {"free_text": "CacheSlide reduces TTFT a lot (slide 2).\nCacheSlide reduces TTFT a lot (slide 2).\nOther claim is here too."}}
    items = items_from_records([], [rec], BY_ID)
    assert len(items) == 2 and len({it["item_id"] for it in items}) == 2  # 반복 문장은 한 번만


def test_replace_runs_removes_stale_files(tmp_path: Path):
    from conflab.retrieve import read_runs, replace_runs

    out = tmp_path / "runs.tsv"
    assert replace_runs(out, [("slide", "bm25", "kw", "p00", [("kv/s001", 1.0)])], {"x": 1}) == 1
    assert out.exists() and out.with_name("runs.meta.json").exists()
    assert replace_runs(out, [], {"x": 2}) == 0  # 이번에 이 파일에 갈 프로필이 없으면 지난 결과를 지운다
    assert not out.exists() and not out.with_name("runs.meta.json").exists()
    assert read_runs(out) == {}


def test_extract_summary_merges_decks(tmp_path: Path):
    from conflab.compare_extract import SUMMARY_COLUMNS, merge_summaries, read_summary, write_summary

    def row(deck, words):
        return {c: None for c in SUMMARY_COLUMNS} | {"deck_id": deck, "slides": 3, "seconds": 1.5, "ours_words": words}

    path = tmp_path / "extract_compare_docling.tsv"
    write_summary(path, "docling", [row("a", 10.0), row("b", 20.0)])
    write_summary(path, "docling", merge_summaries(read_summary(path), [row("b", 25.0), row("c", 5.0)]))
    got = {r["deck_id"]: r for r in read_summary(path)}
    assert set(got) == {"a", "b", "c"} and got["b"]["ours_words"] == 25.0 and got["a"]["slides"] == 3


def test_burden_rejects_unknown_condition_names(tmp_path: Path):
    from conflab.__main__ import main

    f = tmp_path / "burden.tsv"
    assert main(["burden", "--file", str(f), "--template"]) == 0
    with open(f, "a", encoding="utf-8") as fh:
        fh.write("p00\tb2_chatgpt\tfirst\t12\t40\t1\t300\n")
    assert main(["burden", "--file", str(f)]) == 0
    with open(f, "a", encoding="utf-8") as fh:
        fh.write("p00\tB2\tfirst\t12\t40\t1\t300\n")
    assert main(["burden", "--file", str(f)]) == 2


def test_verify_record_skips_minicheck_where_it_does_not_apply():
    """MiniCheck는 영어 전용: semantic_ok가 False인 근거(한국어 슬라이드)에는 쓰지 않고 이유를 남긴다."""
    rec = record([GOOD])
    scorer = FakeScorer([0.95])
    out = verify_record(rec, BY_ID, "Talk", scorer, semantic_ok=lambda text: False)
    f = out["output"]["facts"][0]
    assert scorer.seen == [] and f["evidence_status"] == "insufficient"
    assert f["verification"]["reasons"] == ["semantic_unavailable"] and f["verification"]["minicheck"] is None
    out = verify_record(rec, BY_ID, "Talk", scorer, semantic_ok=lambda text: True)
    assert out["output"]["facts"][0]["evidence_status"] == "verified" and len(scorer.seen) == 1
