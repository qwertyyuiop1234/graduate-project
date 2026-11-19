"""웹 실시간 AI 작업자: 연구 연결 분석 · 자료 기반 요약 · 발표 추천 (AGENTS.md §4, §5, §6).

    python -m conflab worker            # 기본 DB: ../backend/data.nosync/conflab.db, GEMINI_API_KEY 필요

웹(API)은 backend의 ai_job 표에 작업을 줄 세우기만 한다. 이 작업자가 작업을 하나씩 가져와
1단계 실험과 같은 파이프라인(질의 정리 → 덱 안 검색 → Gemini 생성 → 코드 검사 + MiniCheck)으로 처리하고
결과를 analysis / talk_summary / recommendation_run에 저장한다.

데이터 규칙
- 슬라이드 텍스트는 conflab_db.material.ai_usable_material(백엔드 게이트)로만 읽는다. AI 처리 허용·처리 완료·
  추출 성공 슬라이드의 T1·T2 텍스트 중, 요청한 사람이 볼 수 있는 자료만 나온다 (모두가 보는 요약은 비공개 자료 제외).
- LLM을 부를 때마다 직전에 그 게이트를 DB에서 다시 읽어 llm.Gate를 새로 만든다 (GatedClient). 작업 중에 AI 처리
  허용이 꺼지거나 자료가 바뀌었으면 보내지 않는다.
- 연구 프로필은 그 사용자 본인 것만, 그 사용자가 요청한 작업에만 보낸다 (화면에 보내는 내용을 적는다).
  슬라이드 노트는 사용자가 이번 분석에 포함하기로 고른 경우에만 보낸다 (§4.3).
- 추천 순위에는 AI 처리 허용 자료의 슬라이드와 발표 초록을 로컬 모델로만 쓴다. 추천 이유(LLM)는 AI 처리 허용
  자료가 있는 발표에만 만든다. 나머지는 이유 없이 "초록 기준"으로 표시한다.
- 판정용 다른 계열 모델은 아직 정하지 않아 쓰지 않는다 (AGENTS §12). 한국어 문장의 의미 검사는 하지 않았다.
"""

from __future__ import annotations

import json
import logging
import os
import re
import socket
import sqlite3
import threading
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Protocol

from conflab_db import analysis, conference, jobs, material, open_db, personal
from conflab_db import stage3 as stage3_db

from . import paths
from .analyze import DeckInput, build_prompt
from .corpus import Unit, slide_units
from .llm import GEMINI_MODEL, Blocked, Gate, GateDenied, GeminiClient, LLMError, QuotaExceeded, text_part, urllib_transport
from .profiles import build_queries
from .prompts import (QUERY_SCHEMA, QUERY_SYSTEM, RECOMMEND_SCHEMA, RECOMMEND_SYSTEM, notes_block, profile_block, prompt_sha,
                      slides_block, talk_block)
from .retrieve import RERANK_SYSTEM, RRF_K, LexicalIndex, build_index, rank, search
from .stage3 import summarize
from .verify import Scorer, clean_slide_ids, verify_record

log = logging.getLogger("conflab.worker")

DEFAULT_DB = paths.LAB_DIR / "backend" / "data.nosync" / "conflab.db"
LIVE_DIR = paths.DATA_DIR / "live"  # 실험 캐시와 섞지 않는다 (사용자 프로필·노트가 들어간 요청)
KIND_OF = {"facts": "fact", "ideas": "idea", "conditions": "condition", "follow_ups": "follow_up"}
TOP_RECOMMEND = 5
HEARTBEAT_EVERY = 5.0
NO_PROFILE = "연구 프로필이 없어 분석할 수 없음. 상단 ‘연구 프로필’에서 먼저 입력해 주세요."
NO_ABSTRACT_REASON = "초록이 연구 프로필과 가까움 (자료가 없거나 AI 처리가 허용되지 않아 AI 추천 이유는 만들지 않음)"
_HANGUL = re.compile(r"[\uac00-\ud7a3]")


def english_premise(text: str) -> bool:
    """MiniCheck(영어 전용)를 쓸 수 있는 근거인가: 글자 중 한글이 30% 미만."""
    letters = sum(1 for ch in text if ch.isalpha())
    return len(_HANGUL.findall(text)) < 0.3 * max(letters, 1)


def check_note(fact: dict) -> str | None:
    """검증 결과 한 줄 (화면 표시). 확인됨이면 None."""
    if fact.get("evidence_status") == "verified":
        return None
    reasons = (fact.get("verification") or {}).get("reasons") or []
    if any(r.startswith(("unknown_slide", "other_deck", "extraction_failed", "not_provided")) for r in reasons):
        return "쓸 수 없는 슬라이드를 인용함"
    if any(r.startswith("quote_not_found") for r in reasons) or "no_evidence" in reasons:
        return "인용한 구절을 슬라이드에서 찾지 못함"
    if any(r.startswith("number_mismatch") for r in reasons):
        return "문장의 수치가 인용한 슬라이드에 없음"
    if "semantic_unavailable" in reasons:
        return "인용은 슬라이드에서 확인함 · 한국어 자료라 의미 검사(다른 계열 AI 판정)를 아직 하지 못함"
    if any(r.startswith("minicheck=") for r in reasons):
        return "인용은 확인했지만 문장이 슬라이드 내용을 충분히 뒷받침하는지 자동 검사를 통과하지 못함"
    return "의미 검사를 하지 못함"


class JobError(Exception):
    """사용자에게 그대로 보여 줄 실패 이유."""


class JobExpired(Exception):
    """처리하는 동안 작업이 실패로 정리되었다 (작업자가 멈춘 것으로 보였거나 너무 오래 걸림). 결과를 저장하지 않는다."""


# ---------------------------------------------------------------- 검색

class Retriever(Protocol):
    english_query: bool  # True면 LLM이 정리한 영어 질의를 쓴다 (실험과 같게)

    def rank(self, query: str, units: list[Unit]) -> list[tuple[str, float]]: ...


class NeuralRetriever:
    """실험의 rrf_all+rerank: bge-m3 dense·sparse + BM25 → RRF → bge-reranker-v2-m3 (로컬, 외부 전송 없음)."""

    english_query = True

    def __init__(self, device: str | None = None, index_dir: Path = paths.INDEX_DIR):
        self.device = device
        self.index_dir = index_dir
        self._models = None

    def warm(self) -> None:
        """모델을 올리고 한 번 돌려 둔다 (MPS 첫 계산이 오래 걸려 첫 요청이 느려지지 않게)."""
        encoder, _, reranker = self.load()
        encoder.encode(["warm up"])
        reranker.score("warm", ["up"])

    def load(self):
        if self._models is None:
            from .encoders import BgeM3, EmbeddingCache, Reranker

            encoder = BgeM3(device=self.device)
            cache = EmbeddingCache(self.index_dir / encoder.model_id.replace("/", "__"), encoder)
            self._models = (encoder, cache, Reranker(device=self.device))
        return self._models

    def rank(self, query: str, units: list[Unit]) -> list[tuple[str, float]]:
        if not units:
            return []
        encoder, cache, reranker = self.load()
        index, _ = build_index(units, cache)
        (qd,), (qs,) = encoder.encode([query])
        return search(index, query, qd, qs, depth=len(units), reranker=reranker.score,
                      rerank_n=min(30, len(units)))[RERANK_SYSTEM]


class LexicalRetriever:
    """모델 없이 BM25만 (가벼운 실행·시험용). 실험의 bm25처럼 겹치는 단어가 없는 단위는 넣지 않는다."""

    english_query = False

    def rank(self, query: str, units: list[Unit]) -> list[tuple[str, float]]:
        if not units:
            return []
        ids = [u.unit_id for u in units]
        return rank(ids, LexicalIndex([u.text for u in units]).scores(query), drop_nonpositive=True)


def fuse_talks(slide_run: list[tuple[str, float]], abstract_run: list[tuple[str, float]], deck_of: dict[str, str],
               k: int = RRF_K) -> list[str]:
    """발표 순위 = RRF(슬라이드 최고 순위, 초록 순위) (실험의 retrieve.talk_ranking과 같은 식).
    웹 학회에는 슬라이드를 쓸 수 없는 발표(자료 미공개·AI 처리 비허용)가 있다. 그런 발표는 슬라이드 순위 자리에
    초록 순위를 한 번 더 쓴다 (빠진 순위를 0점으로 두면 자료가 없다는 이유만으로 늘 뒤로 밀린다)."""
    by_slide: dict[str, int] = {}
    for uid, _ in slide_run:
        by_slide.setdefault(deck_of[uid], len(by_slide) + 1)
    by_abstract: dict[str, int] = {}
    for uid, _ in abstract_run:
        by_abstract.setdefault(deck_of[uid], len(by_abstract) + 1)
    score: dict[str, float] = {}
    for d in set(by_slide) | set(by_abstract):
        s_rank = by_slide.get(d, by_abstract.get(d))
        a_rank = by_abstract.get(d)
        score[d] = 1.0 / (k + s_rank) + (1.0 / (k + a_rank) if a_rank else 0.0)
    return sorted(score, key=lambda d: (-round(score[d], 12), d))


# ---------------------------------------------------------------- DB → 파이프라인 입력

@dataclass
class LiveDeck:
    talk_id: int
    input: DeckInput
    by_id: dict[str, dict]  # slide_id → 슬라이드 (verify가 쓰는 형식)
    db_id: dict[str, int]  # slide_id → DB slide.id
    page: dict[str, int]  # slide_id → 쪽 번호
    sid_of_db: dict[int, str] = field(default_factory=dict)
    # 게이트를 다시 확인할 때 쓰는 값: 누구 기준으로 골랐는지, 어떤 자료·텍스트였는지
    viewer_id: int | None = None
    shared: bool = False
    material_id: int = 0
    fingerprint: str = ""


def deck_id_of(talk_id: int) -> str:
    return f"talk{talk_id}"


def _fingerprint(m: dict, slides: list[dict]) -> str:
    """자료(파일 해시)와 보낼 슬라이드 텍스트가 같은지 비교하는 값."""
    import hashlib

    parts = [str(m["id"]), m["sha256"]] + [f"{s['slide_id']}\x00{p['source']}\x00{p['text']}"
                                         for s in slides for p in s["parts"]]
    return hashlib.sha256("\x01".join(parts).encode("utf-8")).hexdigest()


def load_deck(conn, talk: dict, *, viewer_id: int | None = None, shared: bool = False) -> LiveDeck:
    """게이트를 통과한 자료 하나의 슬라이드로 덱 입력을 만든다. 막히면 JobError (화면 문구).
    viewer_id: 그 사람이 볼 수 있는 자료만. shared: 모두가 보는 결과라 비공개 자료 제외."""
    gate = material.ai_usable_material(conn, talk["id"], viewer_id=viewer_id, shared=shared)
    if gate["reason"] is not None:
        raise JobError(material.GATE_MESSAGES.get(gate["reason"], material.GATE_MESSAGES[None]))
    deck_id = deck_id_of(talk["id"])
    slides, db_id, page = [], {}, {}
    for s in gate["slides"]:
        sid = f"{deck_id}/s{s['page_no']:03d}"
        fields: dict[str, list[str]] = {}
        for p in s["parts"]:  # T1·T2만 (게이트가 T3를 뺐다)
            if (p["text"] or "").strip():
                fields.setdefault(p["source"], []).append(p["text"])
        slides.append({"slide_id": sid, "deck_id": deck_id, "index": s["page_no"], "status": "ok",
                       "fields": {k: {"text": "\n".join(v)} for k, v in fields.items()}})
        db_id[sid] = s["slide_id"]
        page[sid] = s["page_no"]
    deck = DeckInput(deck_id, talk["title"], (talk.get("abstract") or "").strip(), slides)
    if not deck.usable():
        raise JobError(material.GATE_MESSAGES["no_usable_slides"])
    return LiveDeck(talk["id"], deck, {s["slide_id"]: s for s in slides}, db_id, page, {v: k for k, v in db_id.items()},
                    viewer_id=viewer_id, shared=shared, material_id=gate["material"]["id"],
                    fingerprint=_fingerprint(gate["material"], gate["slides"]))


def still_usable(conn, deck: LiveDeck) -> bool:
    """보내기 직전 확인: 같은 기준으로 다시 고른 자료가 같은 자료·같은 텍스트인가 (허용이 꺼지거나 바뀌면 False)."""
    now = material.ai_usable_material(conn, deck.talk_id, viewer_id=deck.viewer_id, shared=deck.shared)
    return (now["reason"] is None and now["material"]["id"] == deck.material_id
            and _fingerprint(now["material"], now["slides"]) == deck.fingerprint)


class GatedClient:
    """GeminiClient를 감싼다. 호출마다 직전에 DB 게이트(still_usable)로 llm.Gate를 새로 만든다.
    이 작업의 덱이 아니거나, 이 작업을 요청한 사용자의 프로필이 아니면 Gate가 막는다."""

    def __init__(self, llm: GeminiClient, conn, decks: list[LiveDeck], user_id: int):
        self.llm, self.conn, self.user_id = llm, conn, user_id
        self.decks = {d.input.deck_id: d for d in decks}

    def generate(self, *, deck_ids: list[str], profile_ids: list[str], **kw):
        deck_ai = {d: "allowed" for d in deck_ids if d in self.decks and still_usable(self.conn, self.decks[d])}
        consent = {f"user{self.user_id}": {"llm": True}}
        self.llm.gate = Gate(deck_ai, consent)

        def precheck() -> None:  # 재시도 직전에도 같은 검사
            for d in deck_ids:
                if not still_usable(self.conn, self.decks[d]):
                    raise GateDenied(f"deck {d} is no longer usable for AI processing")

        return self.llm.generate(deck_ids=deck_ids, profile_ids=profile_ids, precheck=precheck, **kw)


def profile_input(conn, job: dict) -> tuple[dict, dict]:
    """(파이프라인용 프로필, 저장용 스냅샷). 요청한 때의 프로필(params.profile)을 쓴다."""
    uid = job["user_id"]
    snap = json.loads(job["params"] or "{}").get("profile") or personal.profile_snapshot(personal.get_profile(conn, uid, uid))
    if not snap or not (snap["topic"] or snap["problem"] or snap["keywords"]):
        raise JobError(NO_PROFILE)
    return {"profile_id": f"user{uid}", **snap}, snap


def to_items(output: dict, deck: LiveDeck) -> list[dict]:
    """검증한 출력 → analysis.save_analysis 항목. 이 발표에 없는 슬라이드는 근거에서 뺀다."""
    items = []
    for f in output.get("facts", []):
        evidence, seen = [], set()
        for e in f.get("evidence", []):
            sid, quote = str(e.get("slide_id") or "").strip(), (e.get("quote") or "").strip()
            if sid in deck.db_id and quote and (sid, quote) not in seen:
                seen.add((sid, quote))
                evidence.append({"slide_id": deck.db_id[sid], "quote": quote})
        if evidence and (f.get("text") or "").strip():
            items.append({"kind": "fact", "text": f["text"], "evidence": evidence, "check_note": check_note(f),
                          "evidence_status": "verified" if f.get("evidence_status") == "verified" else "insufficient"})
    for key, kind in KIND_OF.items():
        if kind == "fact":
            continue
        for it in output.get(key, []):
            if not (it.get("text") or "").strip():
                continue
            ids = [deck.db_id[s] for s in dict.fromkeys(it.get("slide_ids", [])) if s in deck.db_id]
            items.append({"kind": kind, "text": it["text"], "evidence_status": "unverified", "slide_ids": ids})
    return items


# ---------------------------------------------------------------- 작업자

class Worker:
    def __init__(self, db_path: Path, *, retriever: Retriever, scorer: Callable[[], Scorer | None],
                 cache_dir: Path = LIVE_DIR / "llm_cache", log_path: Path = LIVE_DIR / "llm_log.jsonl",
                 model: str = GEMINI_MODEL, api_key: str | None = None, transport=urllib_transport,
                 gen_mode: str = "b", top_k: int = 8, min_interval: float = 0.5, name: str | None = None):
        if gen_mode not in ("a", "b"):
            raise ValueError("gen_mode must be 'a' or 'b'")
        self.db_path = Path(db_path)
        self.retriever = retriever
        self.scorer = scorer
        self.cache_dir = cache_dir
        self.log_path = log_path
        self.model = model
        self.api_key = api_key
        self.transport = transport
        self.gen_mode = gen_mode
        self.top_k = top_k
        self.min_interval = min_interval
        self.name = name or f"{socket.gethostname()}:{os.getpid()}"

    # -- LLM: 작업 하나에 클라이언트 하나 (요청 간격·스키마 형식을 공유). 게이트는 호출마다 GatedClient가 새로 만든다
    def new_llm(self) -> GeminiClient:
        return GeminiClient(Gate({}, {}), self.cache_dir, self.log_path, model=self.model, api_key=self.api_key,
                            transport=self.transport, min_interval=self.min_interval, timeout=120.0, max_retries=2)

    def gated(self, conn, job: dict, decks: list[LiveDeck]) -> GatedClient:
        return GatedClient(self._llm, conn, decks, job["user_id"])

    def query_for(self, conn, job: dict, profile: dict) -> tuple[str, str]:
        """(질의, 유형). 신경망 검색이면 실험처럼 LLM이 정리한 영어 질의, 아니면 원문 질의."""
        queries = build_queries(profile)
        if self.retriever.english_query:
            try:
                res = self.gated(conn, job, []).generate(
                    purpose="query", deck_ids=[], profile_ids=[profile["profile_id"]], parts=[text_part(profile_block(profile))],
                    system=QUERY_SYSTEM, schema=QUERY_SCHEMA, max_output_tokens=4096, thinking_level="low")
                q = ((res.data or {}).get("query") or "").strip()
                if q:
                    return q, "llm"
            except QuotaExceeded:
                raise
            except LLMError as e:  # 질의 정리 실패는 원문 질의로 계속한다
                log.warning("query rewrite failed: %s", e)
        return queries["raw"], "raw"

    def _save_and_finish(self, conn, job: dict, save: Callable[[], int | None]) -> int | None:
        """결과 저장과 작업 완료를 한 트랜잭션으로. 그 사이 작업이 실패로 정리되었으면 저장도 되돌린다."""
        with conn:
            result_id = save()
            if not jobs.finish(conn, job["id"], result_id):
                raise JobExpired(f"job {job['id']} was expired while running")
        return result_id

    def _step(self, conn, job: dict, text: str) -> None:
        log.info("job %s (%s): %s", job["id"], job["kind"], text)
        with conn:
            jobs.set_step(conn, job["id"], text)

    # -- 작업 종류별
    def do_analysis(self, conn, job: dict) -> int:
        uid = job["user_id"]
        talk = conference.get_talk(conn, job["talk_id"])
        deck = load_deck(conn, talk, viewer_id=uid)  # 결과가 슬라이드를 인용하므로 요청자가 볼 수 있는 자료만
        profile, snap = profile_input(conn, job)
        include_notes = bool(json.loads(job["params"] or "{}").get("include_notes"))

        self._step(conn, job, "① 근거 조회")
        query, _ = self.query_for(conn, job, profile)
        ranked = self.retriever.rank(query, slide_units(deck.input.slides))
        retrieved = [u for u, _ in ranked[: self.top_k]]
        if not retrieved:  # 겹치는 단어가 하나도 없으면(BM25만 쓸 때) 앞쪽 슬라이드로 대신한다
            retrieved = [sid for sid, _ in deck.input.usable()][: self.top_k]
        condition = "ours_b" if self.gen_mode == "b" else "ours_a"
        system, user, schema = build_prompt(condition, profile, deck.input, retrieved)
        used_notes = False
        if include_notes:
            notes = personal.list_notes(conn, uid, uid, talk["id"])
            slide_notes = [(deck.sid_of_db[n["slide_id"]], n["body"]) for n in notes
                           if n["slide_id"] in deck.sid_of_db and n["body"].strip()]
            memo = next((n["body"] for n in notes if n["slide_id"] is None), "")
            if slide_notes or memo.strip():
                user = f"{user}\n\n{notes_block(slide_notes, memo)}"
                used_notes = True

        self._step(conn, job, "② 근거 기반 생성")
        res = self.gated(conn, job, [deck]).generate(
            purpose=f"live:{condition}", deck_ids=[deck.input.deck_id], profile_ids=[profile["profile_id"]],
            parts=[text_part(user)], system=system, schema=schema, max_output_tokens=16384)
        output = dict(res.data or {})
        for key in KIND_OF:
            output.setdefault(key, [])
        provided = [sid for sid, _ in deck.input.usable()]
        if condition == "ours_a":
            provided = [sid for sid in provided if sid in set(retrieved)]

        self._step(conn, job, "③ 인용 검증")
        record = {"profile_id": profile["profile_id"], "deck_id": deck.input.deck_id, "condition": condition,
                  "output": output, "provided_slide_ids": provided}
        verified = verify_record(record, deck.by_id, talk["title"], self.scorer(), semantic_ok=english_premise)
        items = to_items(verified["output"], deck)
        return self._save_and_finish(conn, job, lambda: analysis.save_analysis(
            conn, uid, talk["id"], gen_mode=self.gen_mode, model_id=res.model, items=items, included_notes=used_notes,
            profile=snap))

    def do_summary(self, conn, job: dict) -> None:
        talk = conference.get_talk(conn, job["talk_id"])
        deck = load_deck(conn, talk, shared=True)  # 모두가 보는 요약: 비공개 자료로는 만들지 않는다
        if stage3_db.get_summary(conn, talk["id"], material.get_material(conn, deck.material_id)) is not None:
            return self._save_and_finish(conn, job, lambda: None)  # 다른 사용자가 같은 자료로 먼저 만들었다
        self._step(conn, job, "요약 생성")
        out = summarize(self.gated(conn, job, [deck]), deck.input, deck.by_id)
        sentences = []
        for s in out["sentences"]:
            if not (s.get("text") or "").strip():
                continue
            ev = [{"page_no": deck.page[e["slide_id"]], "quote": e.get("quote", "")} for e in s["evidence"]
                  if e["slide_id"] in deck.page]
            sentences.append({"text": s["text"].strip(), "evidence_status": s["evidence_status"],
                              "pages": list(dict.fromkeys(e["page_no"] for e in ev)), "evidence": ev})
        if not sentences:
            raise JobError("요약을 만들지 못함: AI 응답에 문장이 없음")
        payload = {"note": out["note"], "model_id": out["model"], "model_version": out["model_version"],
                   "created_at": out["created_at"], "prompt_sha": out["prompt_sha"], "material_id": deck.material_id,
                   "sentences": sentences}
        return self._save_and_finish(conn, job, lambda: stage3_db.save_summary(
            conn, talk["id"], model_id=out["model"], payload=payload))

    def do_recommend(self, conn, job: dict) -> int:
        uid, conf_id = job["user_id"], job["conference_id"]
        profile, snap = profile_input(conn, job)
        dismissed = set(analysis.dismissed_talks(conn, uid, conf_id))

        self._step(conn, job, "발표 순위 계산")
        decks: dict[str, LiveDeck] = {}
        slide_u: list[Unit] = []
        abstract_u: list[Unit] = []
        for t in conference.list_talks(conn, conf_id):
            d = deck_id_of(t["id"])
            try:  # 이 사용자가 볼 수 있고 AI 처리를 허용한 자료만 (이유에 그 슬라이드가 인용된다)
                decks[d] = load_deck(conn, t, viewer_id=uid)
                slide_u += slide_units(decks[d].input.slides)
            except JobError:
                decks.pop(d, None)
            text = "\n".join(x for x in (t["title"], (t.get("abstract") or "").strip()) if x)
            abstract_u.append(Unit(f"{d}/abstract", d, "abstract", text, (f"{d}/abstract",)))
        deck_of = {u.unit_id: u.deck_id for u in slide_u + abstract_u}
        query, qtype = self.query_for(conn, job, profile)
        slide_run = self.retriever.rank(query, slide_u)
        order = fuse_talks(slide_run, self.retriever.rank(query, abstract_u), deck_of)
        picked = [d for d in order if int(d.removeprefix("talk")) not in dismissed][:TOP_RECOMMEND]
        if not picked:
            raise JobError("연구 프로필과 관련된 발표를 찾지 못함. 프로필의 주제·키워드를 더 구체적으로 적어 보세요.")

        self._step(conn, job, "추천 이유 작성")
        items, model_id = [], self.model
        for rank_no, d in enumerate(picked, start=1):
            tid = int(d.removeprefix("talk"))
            deck = decks.get(d)
            if deck is None:  # AI 처리 허용 자료가 없다: 이유를 LLM으로 만들지 않는다
                items.append({"talk_id": tid, "rank": rank_no, "reason": NO_ABSTRACT_REASON, "reason_source": "none", "pages": []})
                continue
            text = dict(deck.input.usable())
            top = [(u, text[u]) for u, _ in slide_run if deck_of[u] == d and u in text][:3]
            user = "\n\n".join([profile_block(profile), talk_block(deck.input.title, deck.input.abstract), slides_block(top)])
            res = self.gated(conn, job, [deck]).generate(
                purpose="live:recommend", deck_ids=[d], profile_ids=[profile["profile_id"]], parts=[text_part(user)],
                system=RECOMMEND_SYSTEM, schema=RECOMMEND_SCHEMA, max_output_tokens=4096)
            model_id = res.model
            keep, _ = clean_slide_ids([str(x).strip() for x in (res.data or {}).get("slide_ids", [])], d, deck.by_id)
            reason = ((res.data or {}).get("reason") or "").strip() or "관련 이유를 만들지 못함"
            items.append({"talk_id": tid, "rank": rank_no, "reason": reason, "reason_source": "ai",
                          "pages": [deck.page[s] for s in keep]})
        payload = {"query_type": qtype, "system": RERANK_SYSTEM if self.retriever.english_query else "bm25",
                   "prompt_sha": prompt_sha("recommend"), "items": items}
        return self._save_and_finish(conn, job, lambda: stage3_db.save_recommendations(
            conn, uid, conf_id, model_id=model_id, profile=snap, payload=payload))

    # -- 한 작업
    def run_once(self) -> bool:
        """작업 하나를 처리하면 True, 기다리는 작업이 없으면 False."""
        conn = open_db(self.db_path)
        try:
            with conn:
                jobs.expire(conn, worker_alive=True)  # 너무 오래 기다린 작업은 처리하지 않는다
                job = jobs.claim_next(conn, self.name)
            if job is None:
                return False
            handler = {"analysis": self.do_analysis, "summary": self.do_summary, "recommend": self.do_recommend}[job["kind"]]
            self._llm = self.new_llm()
            t0 = time.monotonic()
            try:
                handler(conn, job)  # 결과 저장과 작업 완료까지 (_save_and_finish)
            except JobExpired as e:
                log.info("job %s (%s) expired while running, result not saved: %s", job["id"], job["kind"], e)
                return True
            except BaseException as e:  # noqa: BLE001 — 어떤 실패든(Ctrl-C 포함) 작업을 failed로 남긴다
                if conn.in_transaction:
                    conn.rollback()
                stopping = not isinstance(e, Exception)
                with conn:
                    jobs.fail(conn, job["id"], jobs.INTERRUPTED if stopping else user_message(e))
                if stopping:
                    raise
                log.warning("job %s (%s) failed: %s", job["id"], job["kind"], e)
                if not isinstance(e, (JobError, LLMError)):
                    log.debug("%s", traceback.format_exc())
                return True
            log.info("job %s (%s) done in %.1fs", job["id"], job["kind"], time.monotonic() - t0)
            return True
        finally:
            conn.close()


def user_message(e: Exception) -> str:
    if isinstance(e, JobError):
        return str(e)
    if isinstance(e, GateDenied):
        return "근거 자료 없음: 처리하는 동안 자료가 바뀌었거나 AI 처리 허용이 꺼져 AI로 보내지 않음"
    if isinstance(e, QuotaExceeded):
        return "AI 사용 한도에 걸려 지금은 처리할 수 없음. 잠시 뒤 다시 시도해 주세요."
    if isinstance(e, Blocked):
        return "AI가 이 요청을 처리하지 않음 (안전 필터)"
    if isinstance(e, LLMError):
        return "AI 응답을 처리하지 못했습니다. 잠시 뒤 다시 시도해 주세요."
    return "AI 작업 중 오류가 발생했습니다. 잠시 뒤 다시 시도해 주세요."


# ---------------------------------------------------------------- 실행

class Heartbeat(threading.Thread):
    """긴 작업(생성 30–60초) 중에도 API가 작업자를 살아 있다고 보게 따로 기록한다."""

    def __init__(self, db_path: Path, name: str, info: dict, every: float = HEARTBEAT_EVERY):
        super().__init__(daemon=True)
        self.db_path, self.worker_name, self.info, self.every = db_path, name, info, every
        self.stopped = threading.Event()

    def beat(self) -> None:
        conn = open_db(self.db_path)
        try:
            with conn:
                jobs.heartbeat(conn, self.worker_name, self.info)
        finally:
            conn.close()

    def run(self) -> None:
        while not self.stopped.wait(self.every):
            try:
                self.beat()
            except Exception as e:  # noqa: BLE001 — DB가 잠깐 잠겨도 다음 번에 다시
                log.warning("heartbeat failed: %s", e)

    def stop(self) -> None:
        self.stopped.set()
        if self.is_alive():
            self.join(timeout=10)  # 기록 중인 beat가 지운 뒤에 다시 쓰지 않게 먼저 끝낸다
        conn = open_db(self.db_path)
        try:
            with conn:
                jobs.stop_heartbeat(conn, self.worker_name)
        finally:
            conn.close()


def serve(worker: Worker, *, poll: float = 1.0, once: bool = False, warm: Callable[[], None] | None = None) -> int:
    """작업을 계속 처리한다. once면 기다리는 작업을 모두 처리하고 끝낸다. 처리한 작업 수를 돌려준다."""
    conn = open_db(worker.db_path)
    try:
        with conn:
            n = jobs.recover_interrupted(conn)
        if n:
            log.info("marked %d interrupted job(s) as failed", n)
    finally:
        conn.close()
    if warm is not None:
        warm()  # 모델을 먼저 올린다 (첫 요청이 느리지 않게). 그 전에는 살아 있다고 알리지 않는다
    hb = Heartbeat(worker.db_path, worker.name, {"model": worker.model, "gen_mode": worker.gen_mode})
    hb.beat()
    hb.start()
    done = 0
    try:
        while True:
            try:
                if worker.run_once():
                    done += 1
                    continue
            except sqlite3.Error as e:  # DB가 잠깐 잠겼다: 작업자는 멈추지 않고 다음 차례에 다시
                log.warning("database error, retrying: %s", e)
            if once:
                break
            time.sleep(poll)
    except KeyboardInterrupt:
        log.info("stopping")
    finally:
        hb.stop()
    return done
