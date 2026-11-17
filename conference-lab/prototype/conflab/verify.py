"""근거 검증 (AGENTS.md §4.5): 코드 검사 → 로컬 검증기(MiniCheck) → 다른 계열 LLM 판정.

fact마다:
1. 코드 검사
   - evidence가 있는가, slide_id가 이 덱에 있는가, 추출 실패 슬라이드가 아닌가
   - quote가 인용 슬라이드의 T1·T2 텍스트에 실제로 있는가 (단어 순서 그대로, 공백·구두점·대소문자 무시,
     "..."로 끊긴 조각은 순서대로). T3(VLM) 텍스트는 보지 않는다. OCR(T2)에서만 찾았으면 "OCR" 표시
   - 숫자: fact 문장(한국어 text + 영어 claim_en)의 의미 있는 숫자(소수, %, 배·x, 두 자리 이상)가
     인용 슬라이드 텍스트에 있는가
2. 의미 검사: 코드 검사를 통과한 fact만. MiniCheck-Flan-T5-Large (영어)로 claim_en을 인용 슬라이드
   (발표 제목 + 슬라이드 텍스트)에 대어 지지 확률을 구한다.
3. 판정: 지지 확률이 애매한 구간(기본 0.2–0.8)이면 생성 모델과 다른 회사의 LLM이 판정한다 (있을 때만).
   판정이 내놓은 인용도 코드로 다시 확인한다.

최종 evidence_status: "verified" (근거 확인됨) / "insufficient" (근거 부족). 이유는 reasons에 남긴다.
ideas·conditions·follow_ups는 slide_ids만 확인한다 (없는 ID·추출 실패 슬라이드는 뺀다).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Callable, Protocol

from .textutil import tokens

T1_FIELDS = ("text_layer", "pptx", "notes")
T2_FIELDS = ("ocr",)
MIN_QUOTE_WORDS = 4  # 인용 전체 최소 단어 수 (프롬프트는 5–25단어)
MINICHECK = "lytang/MiniCheck-Flan-T5-Large"

# ---------- 코드 검사 ----------

_ELLIPSIS = re.compile(r"\.\.\.|…")
# 한글 바로 뒤의 숫자("정확도가30%")도 잡는다. 단위: % / x·×·배(→x)
# 천 단위 쉼표("1,250")는 한 숫자로 먼저 잡히고, 목록("16,32,64")은 각각 잡힌다
_NUM = re.compile(r"(?<![A-Za-z0-9.])(\d{1,3}(?:,\d{3})+(?!\d)|\d+)(\.\d+)?\s*(%|x(?![A-Za-z])|×|배)?", re.IGNORECASE)


def _words(s: str) -> list[str]:
    return tokens(unicodedata.normalize("NFKC", s or "").replace("­", ""))


def quote_in(quote: str, text: str) -> bool:
    """quote의 단어열이 text에 순서대로 있는가. "..."로 나뉜 조각은 각각, 앞 조각 뒤에서 찾는다."""
    if _ELLIPSIS.search(quote or ""):  # 연속 구절만 인정 (생략하면 부정어 "not" 같은 단어가 빠질 수 있다)
        return False
    frags = [_words(quote or "")]
    if not frags[0] or len(frags[0]) < MIN_QUOTE_WORDS:
        return False
    hay = " " + " ".join(_words(text)) + " "
    pos = 0
    for frag in frags:
        needle = " " + " ".join(frag) + " "
        i = hay.find(needle, pos)
        if i < 0:
            return False
        pos = i + len(needle) - 1
    return True


def number_units(s: str, significant_only: bool = False) -> dict[str, set[str]]:
    """값 → 함께 쓰인 단위 집합 ('' = 단위 없음, '%', 'x')."""
    out: dict[str, set[str]] = {}
    for m in _NUM.finditer(unicodedata.normalize("NFKC", s or "")):
        whole, dec, unit = m.group(1).replace(",", ""), m.group(2) or "", (m.group(3) or "").lower()
        whole = whole.lstrip("0") or "0"
        dec = dec.rstrip("0").rstrip(".") if dec else ""
        unit = "x" if unit in ("x", "×", "배") else unit
        if significant_only and not (dec or unit or len(whole) >= 2):
            continue
        out.setdefault(whole + dec, set()).add(unit)
    return out


def numbers(s: str, significant_only: bool = False) -> set[str]:
    return set(number_units(s, significant_only))


def missing_numbers(claim_texts: list[str], evidence_texts: list[str]) -> list[str]:
    """주장의 의미 있는 숫자 중 근거에 없는 것. 단위가 있으면 근거에 같은 단위로 있거나 단위 없이 있어야 한다
    (범위 "3.11–4.3×"처럼 앞 숫자에 단위가 안 붙는 표기 때문)."""
    have: dict[str, set[str]] = {}
    for t in evidence_texts:
        for v, units in number_units(t).items():
            have.setdefault(v, set()).update(units)
    missing: list[str] = []
    for t in claim_texts:
        for v, units in number_units(t, True).items():
            for u in units:
                ok = v in have and (u == "" or u in have[v] or "" in have[v])
                if not ok and v + u not in missing:
                    missing.append(v + u)
    return sorted(missing)


def slide_fields(slide: dict) -> dict[str, str]:
    fields = slide.get("fields") or {}
    return {n: fields[n].get("text", "") for n in T1_FIELDS + T2_FIELDS if n in fields}


@dataclass
class CodeCheck:
    ok: bool
    reasons: list[str] = field(default_factory=list)
    evidence: list[dict] = field(default_factory=list)  # [{slide_id, found, tier, ocr}]
    missing_numbers: list[str] = field(default_factory=list)


def code_check(fact: dict, deck_id: str, slides_by_id: dict[str, dict], provided: set[str] | None = None) -> CodeCheck:
    reasons: list[str] = []
    ev_out: list[dict] = []
    evidence = fact.get("evidence") or []
    if not evidence:
        return CodeCheck(False, ["no_evidence"])
    cited_text = []
    for ev in evidence:
        sid = (ev.get("slide_id") or "").strip()
        quote = ev.get("quote") or ""
        slide = slides_by_id.get(sid)
        row = {"slide_id": sid, "found": False, "tier": None, "ocr": False}
        if slide is None:
            reasons.append(f"unknown_slide:{sid}")
        elif slide["deck_id"] != deck_id:
            reasons.append(f"other_deck:{sid}")
        elif slide.get("status") == "extraction_failed":
            reasons.append(f"extraction_failed:{sid}")
        else:
            if provided is not None and sid not in provided:
                reasons.append(f"not_provided:{sid}")  # 모델에 주지 않은 슬라이드를 인용 (조회 기반에서)
            fields = slide_fields(slide)
            cited_text.extend(fields.values())
            if any(quote_in(quote, fields[n]) for n in T1_FIELDS if n in fields):
                row.update(found=True, tier="T1")
            elif any(quote_in(quote, fields[n]) for n in T2_FIELDS if n in fields):
                row.update(found=True, tier="T2", ocr=True)
            else:
                reasons.append(f"quote_not_found:{sid}")
        ev_out.append(row)
    missing = missing_numbers([fact.get("text", ""), fact.get("claim_en", "")], cited_text)
    if missing:
        reasons.append("number_mismatch:" + ",".join(missing))
    ok = not reasons
    return CodeCheck(ok, reasons, ev_out, missing)


def clean_slide_ids(ids: list[str], deck_id: str, slides_by_id: dict[str, dict]) -> tuple[list[str], list[str]]:
    keep, dropped = [], []
    for sid in ids or []:
        s = slides_by_id.get(sid)
        if s is not None and s["deck_id"] == deck_id and s.get("status") != "extraction_failed":
            keep.append(sid)
        else:
            dropped.append(sid)
    return keep, dropped


# ---------- 로컬 검증기 ----------

class Scorer(Protocol):
    model_id: str

    def score(self, docs: list[str], claims: list[str]) -> list[float]: ...


class MiniCheckFT5:
    """MiniCheck-Flan-T5-Large (MIT). 원본 구현(Liyan06/MiniCheck)과 같은 계산:
    입력 "predict: " + 문서 + </s> + 주장, 디코더 첫 위치 로짓에서 토큰 3(지지 안 함)·209(지지) softmax,
    문서가 길면 단어 400개 단위로 나눠 최댓값."""

    def __init__(self, model_id: str = MINICHECK, device: str | None = None, max_length: int = 2048, chunk_words: int = 400,
                 batch_size: int = 4):
        import torch
        from huggingface_hub import hf_hub_download
        from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

        from .encoders import _snapshot_revision, pick_device

        self.torch = torch
        self.model_id = model_id
        self.device = pick_device(device)
        self.max_length = max_length
        self.chunk_words = chunk_words
        self.batch_size = batch_size
        self.revision = _snapshot_revision(hf_hub_download(model_id, "config.json"))
        self.tokenizer = AutoTokenizer.from_pretrained(model_id, revision=self.revision)
        self.model = AutoModelForSeq2SeqLM.from_pretrained(model_id, revision=self.revision).to(self.device).eval()

    def _chunks(self, doc: str) -> list[str]:
        out, cur, n = [], [], 0
        for line in [l for l in doc.split("\n") if l.strip()] or [doc]:
            w = len(line.split())
            if cur and n + w > self.chunk_words:
                out.append("\n".join(cur))
                cur, n = [], 0
            cur.append(line)
            n += w
        if cur:
            out.append("\n".join(cur))
        return out

    def score(self, docs: list[str], claims: list[str]) -> list[float]:
        torch = self.torch
        pairs: list[tuple[int, str]] = []
        for i, (doc, claim) in enumerate(zip(docs, claims, strict=True)):
            for chunk in self._chunks(doc):
                pairs.append((i, "predict: " + self.tokenizer.eos_token.join([chunk, claim])))
        best = [0.0] * len(docs)
        with torch.inference_mode():
            for j in range(0, len(pairs), self.batch_size):
                batch = pairs[j : j + self.batch_size]
                enc = self.tokenizer([t for _, t in batch], max_length=self.max_length, truncation=True, padding=True,
                                     return_tensors="pt").to(self.device)
                dec = torch.zeros((enc["input_ids"].size(0), 1), dtype=torch.long, device=self.device)
                logits = self.model(input_ids=enc["input_ids"], attention_mask=enc["attention_mask"], decoder_input_ids=dec).logits
                probs = torch.softmax(logits.squeeze(1)[:, torch.tensor([3, 209])].float(), dim=-1)[:, 1].cpu().tolist()
                for (i, _), p in zip(batch, probs, strict=True):
                    best[i] = max(best[i], p)
        return best


# ---------- 전체 ----------

# (text, claim_en, [(slide_id, slide_text)], profile_id) → {verdict, slide_id, quote, reason, model}
Judge = Callable[[str, str, list[tuple[str, str]], str], dict]
VETO = 0.2  # MiniCheck가 이보다 낮으면 판정 모델이 "지지"라고 해도 근거 부족으로 둔다


def premise(talk_title: str, slide_ids: list[str], slides_by_id: dict[str, dict]) -> str:
    parts = [talk_title]
    for sid in slide_ids:
        s = slides_by_id.get(sid)
        if s:
            parts.append("\n".join(slide_fields(s).values()))
    return "\n".join(p for p in parts if p)


def _normalized_fact(fact: dict) -> dict:
    ev = [{**e, "slide_id": str(e.get("slide_id") or "").strip()} for e in (fact.get("evidence") or [])]
    return {**fact, "evidence": ev}


def verify_record(record: dict, slides_by_id: dict[str, dict], talk_title: str, scorer: Scorer | None,
                  judge: Judge | None = None, threshold: float = 0.5, uncertain: tuple[float, float] = (0.2, 0.8),
                  semantic_ok: Callable[[str], bool] | None = None) -> dict:
    """분석 결과 1건(B1·ours)의 facts에 검증 결과를 붙인 새 dict를 돌려준다.

    - 판정 모델이 있으면 코드 검사를 통과한 fact를 모두 판정한다 (사용자에게 보이는 text가 한국어이므로, §4.5).
      MiniCheck가 VETO 미만이면 판정이 "지지"여도 근거 부족.
    - 판정 모델이 없으면 MiniCheck(claim_en) ≥ threshold면 확인됨. 한국어 text의 의미는 확인하지 못했다고 남긴다.
    - semantic_ok(근거 텍스트)가 False인 fact(예: 한국어 슬라이드, MiniCheck는 영어 전용)는 MiniCheck를 쓰지 않는다.
      판정 모델이 있으면 판정만으로, 없으면 "semantic_unavailable"로 근거 부족.
    """
    deck_id = record["deck_id"]
    pid = record.get("profile_id", "")
    provided = set(record.get("provided_slide_ids") or []) or None
    out = dict(record)
    output = dict(record["output"])
    raw_facts = [_normalized_fact(f) for f in output.get("facts", [])]
    facts = []
    checks = [code_check(f, deck_id, slides_by_id, provided) for f in raw_facts]
    passed = [i for i, c in enumerate(checks) if c.ok]
    premises = {i: premise(talk_title, [e["slide_id"] for e in raw_facts[i]["evidence"]], slides_by_id) for i in passed}
    skipped = {i for i in passed if semantic_ok is not None and not semantic_ok(premises[i])}
    scored = [i for i in passed if i not in skipped]
    probs: dict[int, float] = {}
    if scorer is not None and scored:
        docs = [premises[i] for i in scored]
        claims = [raw_facts[i].get("claim_en") or raw_facts[i].get("text", "") for i in scored]
        probs = dict(zip(scored, scorer.score(docs, claims), strict=True))
    for i, fact in enumerate(raw_facts):
        c = checks[i]
        v: dict = {"code": {"ok": c.ok, "reasons": c.reasons, "evidence": c.evidence}}
        reasons = list(c.reasons)
        supported = False
        if c.ok:
            p = probs.get(i)
            v["minicheck"] = None if p is None else round(p, 4)
            if i in skipped:
                reasons.append("semantic_unavailable")
            elif p is None:
                reasons.append("no_semantic_check")
            if judge is not None:
                cited = [e["slide_id"] for e in fact["evidence"]]
                try:
                    j = judge(fact.get("text", ""), fact.get("claim_en", ""),
                              [(sid, "\n".join(slide_fields(slides_by_id[sid]).values())) for sid in cited], pid)
                except Exception as e:  # 판정 실패는 이 fact만 근거 부족으로 (전체를 멈추지 않는다)
                    j = {"verdict": None, "slide_id": "", "quote": "", "reason": f"judge_error: {type(e).__name__}: {e}"[:200]}
                jsid = (j.get("slide_id") or "").strip()
                # 판정이 내놓은 인용도 코드로 다시 확인한다 (인용한 슬라이드 안에서만 인정)
                quote_ok = jsid in cited and any(quote_in(j.get("quote", ""), t) for t in slide_fields(slides_by_id[jsid]).values())
                v["judge"] = {**j, "quote_checked": quote_ok}
                vetoed = p is not None and p < VETO
                supported = j.get("verdict") == "supported" and quote_ok and not vetoed
                if not supported:
                    reasons.append(f"judge:{j.get('verdict')}" + ("" if quote_ok else ",judge_quote_not_found")
                                   + (f",minicheck={p:.2f}<{VETO}" if vetoed else ""))
            else:
                if p is not None and uncertain[0] <= p <= uncertain[1]:
                    v["judge"] = {"verdict": None, "reason": "judge unavailable"}
                supported = p is not None and p >= threshold
                if not supported and p is not None:
                    reasons.append(f"minicheck={p:.2f}<{threshold}")
                if supported:
                    v["korean_text_unchecked"] = True  # 한국어 text는 의미 검사를 받지 않았다 (판정 모델 없음)
        if supported:
            reasons = []
        facts.append({**fact, "evidence_status": "verified" if supported else "insufficient",
                      "ocr": any(e["ocr"] for e in c.evidence), "verification": {**v, "reasons": reasons}})
    output["facts"] = facts
    for key in ("ideas", "conditions", "follow_ups"):
        items = []
        for item in output.get(key, []):
            keep, dropped = clean_slide_ids([str(x).strip() for x in item.get("slide_ids", [])], deck_id, slides_by_id)
            items.append({**item, "slide_ids": keep, "dropped_slide_ids": dropped, "label": "AI 제안 · 연구자 검토 필요"})
        output[key] = items
    out["output"] = output
    out["verification"] = {"scorer": getattr(scorer, "model_id", None), "scorer_revision": getattr(scorer, "revision", None),
                           "threshold": threshold, "uncertain": list(uncertain), "veto": VETO,
                           "judge": getattr(judge, "model_id", None) if judge else None}
    return out


def status_counts(record: dict) -> dict[str, int]:
    counts = {"verified": 0, "insufficient": 0}
    for f in record.get("output", {}).get("facts", []):
        counts[f.get("evidence_status", "insufficient")] += 1
    return counts


# ---------- B0 자유형 응답 → 문장 단위 주장 ----------

# 약어 뒤에서는 나누지 않는다 ("p. 5", "Fig. 3", "e.g.", "et al.", "vs.")
_SENT_SPLIT = re.compile(r"(?<!\bp\.)(?<!\bpp\.)(?<!e\.g\.)(?<!i\.e\.)(?<!\bFig\.)(?<!\bfig\.)(?<!\bal\.)"
                         r"(?<!\bvs\.)(?<!\bcf\.)(?<!\bEq\.)(?<!\bNo\.)(?<=[.!?。])\s+|\n+")
# 슬라이드 언급: "kv/s012", "s012", "slide 12", "Slides 3-5", "slides 3 and 7", "슬라이드 4의", "4번 슬라이드", "p. 5", "5쪽"
# 번호 하나 또는 범위, 그리고 "2, 4 and 6"처럼 and로 끝나는 목록만 (쉼표 뒤 아무 숫자나 잡지 않는다)
_NUMLIST = (r"(\d{1,3}(?:\s*(?:-|–|~|to)\s*\d{1,3})?"
            r"(?:(?:\s*,\s*\d{1,3})*\s*,?\s*(?:and|및|와|과)\s*\d{1,3})?)")
_SLIDE_REF = re.compile(
    r"([a-z0-9][a-z0-9-]*/s\d{3})"
    r"|(?<![\w/])s(\d{3})(?!\d)"
    r"|(?<![a-z])(?:slides?|슬라이드|pages?|페이지|pp?\.)\s*#?\s*" + _NUMLIST + r"(?!\d)"
    r"|(?<!\d)(\d{1,3})\s*(?:번\s*슬라이드|쪽)",
    re.IGNORECASE)
_RANGE = re.compile(r"(\d{1,3})\s*(?:-|–|~|to)\s*(\d{1,3})|(\d{1,3})", re.IGNORECASE)


def _ref_numbers(text: str) -> list[int]:
    out: list[int] = []
    for m in _RANGE.finditer(text):
        if m.group(1):
            a, b = int(m.group(1)), int(m.group(2))
            out.extend(range(a, b + 1) if 0 < b - a <= 30 else [a, b])
        else:
            out.append(int(m.group(3)))
    return out


def b0_claims(text: str, deck_id: str, slides_by_id: dict[str, dict]) -> list[dict]:
    """B0 자유형 응답을 문장으로 나누고, 문장 안의 슬라이드 언급을 slide_id로 바꾼다. 사람 판정용."""
    out = []
    seen = set()
    for raw in _SENT_SPLIT.split(text or ""):
        sent = raw.strip(" -*•#>\t")
        if len(_words(sent)) < 4 or sent in seen:  # 같은 문장이 반복되면 한 번만 센다 (item_id도 문장으로 만든다)
            continue
        seen.add(sent)
        refs: list[str] = []
        for m in _SLIDE_REF.finditer(sent):
            if m.group(1):
                cands = [m.group(1)]
            else:
                nums = [int(m.group(2))] if m.group(2) else _ref_numbers(m.group(3)) if m.group(3) else [int(m.group(4))]
                cands = [f"{deck_id}/s{n:03d}" for n in nums]
            for sid in cands:
                if sid in slides_by_id and slides_by_id[sid]["deck_id"] == deck_id and sid not in refs:
                    refs.append(sid)
        out.append({"text": sent, "slide_ids": refs})
    return out
