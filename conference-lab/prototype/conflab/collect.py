"""덱 PDF와 초록 수집 → 로컬 원본 + 커밋용 매니페스트.

규칙 (AGENTS.md §11, docs/research-2nd-feedback/d-datasets-sources.md §4.3):
- robots.txt(RFC 9309, robots.py)를 지킨다. 같은 호스트에는 최소 10초 간격으로 요청한다
  (USENIX Crawl-delay 10). 리다이렉트도 한 번씩 따로 검사·대기한 뒤 따라간다.
- Underline·Speaker Deck은 자동 수집하지 않는다. `fetch=manual` 행은 사람이 받은 파일을
  `raw/<deck_id>.pdf`에 넣으면 해시만 기록한다.
- 덱 원본과 초록 본문은 data.nosync/에만 둔다. 매니페스트에는 URL·해시·날짜·상태만 쓴다.
"""

from __future__ import annotations

import csv
import hashlib
import http.client
import json
import math
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable, Iterable
from urllib.parse import urljoin, urlsplit

from . import __version__
from .robots import RobotsRules, parse_robots

# 자동 수집 금지 호스트 (하위 도메인 포함). speakerd.s3.amazonaws.com = Speaker Deck PDF 저장소.
BLOCKED_HOSTS = ("underline.io", "speakerdeck.com", "speakerd.s3.amazonaws.com")
BLOCKED_S3_BUCKETS = ("speakerd",)  # 경로형 S3 URL (s3.amazonaws.com/speakerd/...)
ALLOWED_SCHEMES = ("http", "https")
MIN_INTERVAL = 10.0  # 같은 호스트 요청 간 최소 초. 이보다 낮게 설정할 수 없다.
MAX_BYTES = 200 * 1024 * 1024
MAX_REDIRECTS = 5
REDIRECT_CODES = (301, 302, 303, 307, 308)
NET_ERRORS = (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError)
# 다시 요청해도 결과가 같을 실패. --refresh 없이는 다시 요청하지 않는다.
# (robots_unavailable·http_error·error는 일시적일 수 있어 다음 실행에 다시 시도한다)
STICKY_FAILURES = ("not_pdf", "robots_disallowed", "not_found")


def user_agent() -> str:
    ua = f"ConferenceLab-prototype/{__version__} (university course project; slide evaluation, no redistribution)"
    contact = os.environ.get("CONFLAB_CONTACT", "").strip()
    return f"{ua} contact: {contact}" if contact else ua


@dataclass(frozen=True)
class DeckSource:
    deck_id: str
    venue: str
    year: int
    role: str  # candidate | trap | demo
    prior_stars: int  # 조사 보고서의 관련도 추정(★). 라벨이 아니다.
    fetch: str  # auto | manual
    license_status: str
    title: str
    slides_url: str
    abstract_url: str
    # AI 처리 허용 (AGENTS §4.1·4.2). 열이 없거나 비어 있으면 not_allowed: LLM으로 보내지 않는다.
    ai_processing: str = "not_allowed"
    speaker_name: str = ""


AI_PROCESSING = ("allowed", "not_allowed")


def load_decks(path: Path) -> list[DeckSource]:
    with open(path, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    decks: list[DeckSource] = []
    seen: set[str] = set()
    for row in rows:
        deck = DeckSource(
            deck_id=row["deck_id"].strip(),
            venue=row["venue"].strip(),
            year=int(row["year"]),
            role=row["role"].strip(),
            prior_stars=int(row["prior_stars"]),
            fetch=row["fetch"].strip(),
            license_status=row["license_status"].strip(),
            title=row["title"].strip(),
            slides_url=row["slides_url"].strip(),
            abstract_url=row.get("abstract_url", "").strip(),
            ai_processing=(row.get("ai_processing") or "not_allowed").strip(),
            speaker_name=(row.get("speaker_name") or "").strip(),
        )
        if deck.deck_id in seen:
            raise ValueError(f"duplicate deck_id: {deck.deck_id}")
        if deck.fetch not in ("auto", "manual"):
            raise ValueError(f"{deck.deck_id}: fetch must be auto|manual, got {deck.fetch!r}")
        if deck.ai_processing not in AI_PROCESSING:
            raise ValueError(f"{deck.deck_id}: ai_processing must be allowed|not_allowed, got {deck.ai_processing!r}")
        if deck.role not in ("candidate", "trap", "demo"):
            raise ValueError(f"{deck.deck_id}: role must be candidate|trap|demo, got {deck.role!r}")
        if deck.fetch == "auto" and is_blocked(deck.slides_url):
            raise ValueError(f"{deck.deck_id}: {urlsplit(deck.slides_url).hostname} must not be auto-fetched (AGENTS.md §11)")
        seen.add(deck.deck_id)
        decks.append(deck)
    return decks


def is_blocked(url: str) -> bool:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower().rstrip(".")
    if any(host == b or host.endswith("." + b) for b in BLOCKED_HOSTS):
        return True
    if host == "s3.amazonaws.com" or ((host.startswith("s3.") or host.startswith("s3-")) and host.endswith(".amazonaws.com")):
        bucket = parts.path.lstrip("/").split("/", 1)[0].lower()
        return bucket in BLOCKED_S3_BUCKETS
    return False


# ---------------------------------------------------------------- HTTP

@dataclass
class Response:
    status: int
    url: str  # 요청한 URL (리다이렉트를 따라간 뒤에는 최종 URL)
    content_type: str
    body: bytes
    location: str | None = None  # 3xx일 때 Location 헤더


class RobotsDisallowed(Exception):
    pass


class RobotsUnavailable(RobotsDisallowed):
    """robots.txt를 일시적으로 받지 못해 이번에는 요청하지 않음. 다음 실행에서 다시 시도한다."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """urllib가 리다이렉트를 몰래 따라가지 않게 한다. PoliteFetcher가 한 단계씩 검사하며 따라간다."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def urllib_get(url: str, ua: str, timeout: float = 60.0) -> Response:
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept": "*/*"})
    try:
        with _OPENER.open(req, timeout=timeout) as resp:
            body = resp.read(MAX_BYTES + 1)
            if len(body) > MAX_BYTES:
                raise ValueError(f"response larger than {MAX_BYTES} bytes: {url}")
            return Response(resp.status, url, resp.headers.get("Content-Type", ""), body)
    except urllib.error.HTTPError as e:
        headers = e.headers or {}
        return Response(e.code, url, headers.get("Content-Type", ""), b"", headers.get("Location"))


class PoliteFetcher:
    """호스트마다 robots.txt를 읽고, 같은 호스트 요청 사이에 간격을 둔다 (응답이 끝난 시점부터 계산)."""

    def __init__(
        self,
        ua: str | None = None,
        min_interval: float = MIN_INTERVAL,
        get: Callable[[str, str], Response] = urllib_get,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ):
        if not math.isfinite(min_interval) or min_interval < MIN_INTERVAL:
            raise ValueError(f"min_interval must be a finite number >= {MIN_INTERVAL}")
        self.ua = ua or user_agent()
        self.min_interval = min_interval
        self._get = get
        self._clock = clock
        self._sleep = sleep
        self._last: dict[str, float] = {}
        self._robots: dict[str, RobotsRules] = {}
        self.requests = 0

    def interval(self, host: str) -> float:
        rules = self._robots.get(host)
        delay = rules.crawl_delay if rules is not None else None
        if delay is None or not math.isfinite(delay):
            delay = 0.0
        return max(self.min_interval, delay)

    def _throttled_get(self, url: str) -> Response:
        host = urlsplit(url).netloc.lower()
        last = self._last.get(host)
        if last is not None:
            wait = self.interval(host) - (self._clock() - last)
            if wait > 0:
                self._sleep(wait)
        try:
            return self._get(url, self.ua)
        finally:
            self.requests += 1
            self._last[host] = self._clock()

    def robots(self, url: str) -> RobotsRules:
        parts = urlsplit(url)
        host = parts.netloc.lower()
        if host in self._robots:
            return self._robots[host]
        target = f"{parts.scheme}://{parts.netloc}/robots.txt"
        resp = Response(599, target, "", b"")
        try:
            for _ in range(MAX_REDIRECTS + 1):  # RFC 9309: 리다이렉트 최소 5번 따라감
                resp = self._throttled_get(target)
                if resp.status in REDIRECT_CODES and resp.location:
                    target = urljoin(target, resp.location)
                    if is_blocked(target) or urlsplit(target).scheme not in ALLOWED_SCHEMES:
                        resp = Response(403, target, "", b"")  # 금지 호스트·http 아닌 곳으로는 따라가지 않음
                        break
                    continue
                break
        except NET_ERRORS:
            resp = Response(599, target, "", b"")
        if resp.status == 200:
            rules = parse_robots(resp.body.decode("utf-8-sig", "replace"), self.ua)
        elif resp.status in (401, 403):
            rules = RobotsRules(disallow_all=True)  # 접근 거부 → 전부 금지 (영구)
        elif 400 <= resp.status < 500 and resp.status != 429:
            rules = RobotsRules(allow_all=True)  # robots.txt 없음 (404 등) → 제한 없음
        else:
            # 429·5xx·네트워크 오류·리다이렉트 초과 → 이번 실행은 전부 금지, 기록은 재시도 가능 상태로
            rules = RobotsRules(disallow_all=True, unavailable=True)
        self._robots[host] = rules
        return rules

    def check(self, url: str) -> None:
        if urlsplit(url).scheme not in ALLOWED_SCHEMES:
            raise RobotsDisallowed(f"scheme not allowed: {url}")
        if is_blocked(url):
            raise RobotsDisallowed(f"blocked host by project rule: {url}")
        rules = self.robots(url)
        if rules.unavailable:
            raise RobotsUnavailable(f"robots.txt temporarily unavailable, not fetching: {url}")
        if not rules.can_fetch(url):
            raise RobotsDisallowed(f"robots.txt disallows: {url}")

    def fetch(self, url: str) -> Response:
        """리다이렉트마다 금지 호스트·robots.txt·간격을 다시 확인하며 따라간다."""
        for _ in range(MAX_REDIRECTS + 1):
            self.check(url)
            resp = self._throttled_get(url)
            if resp.status in REDIRECT_CODES and resp.location:
                url = urljoin(url, resp.location)
                continue
            resp.url = url
            return resp
        raise ValueError(f"more than {MAX_REDIRECTS} redirects: {url}")


# ---------------------------------------------------------------- 초록 파싱

# 발표 페이지에서 초록이 들어 있는 요소의 class.
ABSTRACT_CLASSES = {
    "www.usenix.org": ("field-name-field-paper-description",),
    "neurips.cc": ("abstract-text-inner",),
    "icml.cc": ("abstract-text-inner",),
    "mlsys.org": ("abstract-text-inner",),
}
_ALL_ABSTRACT_CLASSES = tuple(dict.fromkeys(c for cs in ABSTRACT_CLASSES.values() for c in cs))
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
_BREAK = {"p", "br", "li", "div", "h1", "h2", "h3", "h4"}


class _AbstractParser(HTMLParser):
    """초록 요소 하나의 텍스트만 모은다. 깊이는 그 요소와 같은 태그만 센다
    (닫히지 않은 <p>·<li>가 있어도 요소 끝을 놓치지 않게)."""

    def __init__(self, classes: tuple[str, ...]):
        super().__init__(convert_charrefs=True)
        self.classes = set(classes)
        self.tag: str | None = None
        self.depth = 0
        self.done = False
        self.parts: list[str] = []
        self.in_title = False
        self.title_done = False
        self.title_parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "title" and not self.title_done:
            self.in_title = True  # 첫 <title>(문서 제목)만. 본문 SVG의 <title>은 무시
        if self.done:
            return
        if self.tag is not None:
            if tag in _BREAK:
                self.parts.append("\n")
            if tag == self.tag:
                self.depth += 1
            return
        cls = (dict(attrs).get("class") or "").split()
        if tag not in _VOID and self.classes.intersection(cls):
            self.tag, self.depth = tag, 1

    def handle_endtag(self, tag):
        if tag == "title" and self.in_title:
            self.in_title, self.title_done = False, True
        if self.tag is None or self.done:
            return
        if tag == self.tag:
            self.depth -= 1
            if self.depth == 0:
                self.done = True
                return
        if tag in _BREAK:
            self.parts.append("\n")

    def handle_data(self, data):
        if self.in_title:
            self.title_parts.append(data)
        if self.tag is not None and not self.done:
            self.parts.append(data)


def parse_abstract(html: str, host: str) -> tuple[str | None, str | None]:
    """(초록 본문, 페이지 <title>)을 돌려준다. 초록 요소가 없으면 본문은 None."""
    parser = _AbstractParser(ABSTRACT_CLASSES.get(host.lower(), _ALL_ABSTRACT_CLASSES))
    parser.feed(html)
    parser.close()
    title = " ".join("".join(parser.title_parts).split()) or None
    if not parser.parts:
        return None, title
    lines = [" ".join(line.split()) for line in "".join(parser.parts).split("\n")]
    text = "\n".join(line for line in lines if line).strip()
    return (text or None), title


# ---------------------------------------------------------------- 수집

def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _mtime(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).replace(microsecond=0).isoformat()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _is_pdf(path: Path) -> bool:
    with open(path, "rb") as f:
        return f.read(5) == b"%PDF-"


def load_manifest(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    out = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                rec = json.loads(line)
                out[rec["deck_id"]] = rec
    return out


def write_manifest(path: Path, records: Iterable[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    tmp.replace(path)


_PROVENANCE_KEYS = ("method", "retrieved_at", "final_url", "http_status", "content_type")


def _reuse_local(deck: DeckSource, target: Path, prev: dict) -> dict:
    """이미 있는 파일을 다시 받지 않고 기록만 새로 만든다. 이전 오류 기록은 옮기지 않는다."""
    info: dict = {"url": deck.slides_url}
    manual = deck.fetch == "manual" or prev.get("method") == "manual"
    if manual:
        info.update(method="manual", retrieved_at=prev.get("retrieved_at") or _mtime(target))
    else:
        info.update({k: prev[k] for k in _PROVENANCE_KEYS if k in prev})
    if not _is_pdf(target):
        info["status"] = "not_pdf"
        return info
    digest = sha256_file(target)
    info.update(status="ok", sha256=digest, bytes=target.stat().st_size)
    if prev.get("sha256") and prev["sha256"] != digest:
        info["note"] = "local file changed since last manifest"
        if manual:
            info["retrieved_at"] = _mtime(target)  # 새로 받은 파일의 시각
    return info


def _collect_slides(deck: DeckSource, fetcher: PoliteFetcher, raw_dir: Path, prev: dict | None, refresh: bool) -> dict:
    prev = prev or {}
    target = raw_dir / f"{deck.deck_id}.pdf"
    same_url = prev.get("url") == deck.slides_url
    if deck.fetch == "manual":
        if target.exists():
            return _reuse_local(deck, target, prev if same_url else {})
        return {"url": deck.slides_url, "status": "missing_manual", "method": "manual",
                "note": f"download by hand and save as raw/{deck.deck_id}.pdf"}
    if not refresh and same_url:
        if target.exists() and prev.get("status") == "ok":
            return _reuse_local(deck, target, prev)
        if prev.get("status") in STICKY_FAILURES:
            return prev
    info: dict = {"url": deck.slides_url, "method": "auto"}
    try:
        resp = fetcher.fetch(deck.slides_url)
    except RobotsUnavailable as e:
        info.update(status="robots_unavailable", note=str(e))
        return _keep_on_refresh_failure(info, prev, refresh, same_url, target.exists())
    except RobotsDisallowed as e:
        info.update(status="robots_disallowed", note=str(e))
        return _keep_on_refresh_failure(info, prev, refresh, same_url, target.exists())
    except (*NET_ERRORS, ValueError) as e:
        info.update(status="error", note=f"{type(e).__name__}: {e}")
        return _keep_on_refresh_failure(info, prev, refresh, same_url, target.exists())
    info.update(http_status=resp.status, final_url=resp.url, content_type=resp.content_type)
    if resp.status != 200:
        info["status"] = "http_error"
        return _keep_on_refresh_failure(info, prev, refresh, same_url, target.exists())
    if not resp.body.startswith(b"%PDF-"):
        info["status"] = "not_pdf"
        return _keep_on_refresh_failure(info, prev, refresh, same_url, target.exists())
    raw_dir.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".part")
    tmp.write_bytes(resp.body)
    tmp.replace(target)
    info.update(status="ok", sha256=hashlib.sha256(resp.body).hexdigest(), bytes=len(resp.body), retrieved_at=_now())
    return info


def _keep_on_refresh_failure(info: dict, prev: dict, refresh: bool, same_url: bool, have_file: bool) -> dict:
    """--refresh가 실패하면 이전의 성공 기록을 지우지 않는다."""
    if refresh and same_url and have_file and prev.get("status") in ("ok", "mismatch"):
        kept = dict(prev)
        kept["last_refresh_error"] = {k: info[k] for k in ("status", "http_status", "note") if k in info}
        return kept
    return info


def _collect_abstract(deck: DeckSource, fetcher: PoliteFetcher, abstract_dir: Path, prev: dict | None, refresh: bool) -> dict:
    prev = prev or {}
    if not deck.abstract_url:
        return {"url": "", "status": "no_url"}
    target = abstract_dir / f"{deck.deck_id}.txt"
    same_url = prev.get("url") == deck.abstract_url
    if not refresh and same_url:
        if target.exists() and prev.get("status") in ("ok", "mismatch"):
            return prev
        if prev.get("status") in STICKY_FAILURES:
            return prev
    info: dict = {"url": deck.abstract_url}
    try:
        resp = fetcher.fetch(deck.abstract_url)
    except RobotsUnavailable as e:
        info.update(status="robots_unavailable", note=str(e))
        return _keep_on_refresh_failure(info, prev, refresh, same_url, target.exists())
    except RobotsDisallowed as e:
        info.update(status="robots_disallowed", note=str(e))
        return _keep_on_refresh_failure(info, prev, refresh, same_url, target.exists())
    except (*NET_ERRORS, ValueError) as e:
        info.update(status="error", note=f"{type(e).__name__}: {e}")
        return _keep_on_refresh_failure(info, prev, refresh, same_url, target.exists())
    info.update(http_status=resp.status, final_url=resp.url)
    if resp.status != 200:
        info["status"] = "http_error"
        return _keep_on_refresh_failure(info, prev, refresh, same_url, target.exists())
    html = resp.body.decode("utf-8", "replace")
    text, page_title = parse_abstract(html, urlsplit(resp.url).hostname or "")
    slide_file = urlsplit(deck.slides_url).path.rsplit("/", 1)[-1]
    info.update(page_title=page_title, links_slides=bool(slide_file) and slide_file in html, retrieved_at=_now())
    if not text:
        info["status"] = "not_found"
        return _keep_on_refresh_failure(info, prev, refresh, same_url, target.exists())
    abstract_dir.mkdir(parents=True, exist_ok=True)
    target.write_text(text + "\n", encoding="utf-8")
    # 페이지가 이 덱 PDF를 링크하지 않으면 다른 발표의 초록일 수 있다 → 사람이 확인.
    info.update(status="ok" if info["links_slides"] else "mismatch",
                sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(), chars=len(text))
    return info


def collect(
    decks: list[DeckSource],
    raw_dir: Path,
    abstract_dir: Path,
    manifest_path: Path,
    fetcher: PoliteFetcher | None = None,
    refresh: bool = False,
    order: list[str] | None = None,
    log: Callable[[str], None] = print,
    refresh_abstracts: bool = False,
) -> list[dict]:
    """`decks`를 받아 매니페스트를 갱신한다. `order`(전체 덱 목록 순서)를 주면
    이번에 처리하지 않은 덱의 기존 기록도 그 순서대로 남긴다."""
    fetcher = fetcher or PoliteFetcher()
    previous = load_manifest(manifest_path)
    order = order or [d.deck_id for d in decks]
    done: dict[str, dict] = {}

    def _write() -> None:
        merged = {**previous, **done}
        write_manifest(manifest_path, [merged[i] for i in order if i in merged])

    for deck in decks:
        prev = previous.get(deck.deck_id, {})
        slides = _collect_slides(deck, fetcher, raw_dir, prev.get("slides"), refresh)
        abstract = _collect_abstract(deck, fetcher, abstract_dir, prev.get("abstract"), refresh or refresh_abstracts)
        done[deck.deck_id] = {
            "deck_id": deck.deck_id,
            "venue": deck.venue,
            "year": deck.year,
            "title": deck.title,
            "role": deck.role,
            "prior_stars": deck.prior_stars,
            "license_status": deck.license_status,
            "slides": slides,
            "abstract": abstract,
        }
        log(f"{deck.deck_id:28s} slides={slides['status']:18s} abstract={abstract['status']}")
        _write()  # 중간에 멈춰도 받은 만큼은 기록한다.
    _write()
    return [done[d.deck_id] for d in decks]


def dry_run(decks: list[DeckSource], fetcher: PoliteFetcher, log: Callable[[str], None] = print) -> None:
    """robots.txt만 받아서 각 URL이 허용되는지와 요청 간격을 보여 준다. 덱은 받지 않는다.
    리다이렉트 대상은 여기서 알 수 없다. 실제 수집 때 한 단계씩 다시 검사한다."""
    log(f"User-Agent: {fetcher.ua}")
    for deck in decks:
        for kind, url in (("slides", deck.slides_url), ("abstract", deck.abstract_url)):
            if not url:
                continue
            if deck.fetch == "manual" and kind == "slides":
                log(f"{deck.deck_id:28s} {kind:8s} manual")
                continue
            if is_blocked(url):
                log(f"{deck.deck_id:28s} {kind:8s} BLOCKED (project rule)")
                continue
            ok = fetcher.robots(url).can_fetch(url)
            host = urlsplit(url).netloc.lower()
            log(f"{deck.deck_id:28s} {kind:8s} {'allowed' if ok else 'DISALLOWED':10s} interval={fetcher.interval(host):.0f}s")
