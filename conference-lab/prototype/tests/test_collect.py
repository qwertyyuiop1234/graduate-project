from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from conflab.collect import (
    PoliteFetcher,
    Response,
    RobotsDisallowed,
    collect,
    load_decks,
    load_manifest,
    parse_abstract,
)

HEADER = "deck_id\tvenue\tyear\trole\tprior_stars\tfetch\tlicense_status\ttitle\tslides_url\tabstract_url\n"
USENIX_PDF = "https://www.usenix.org/system/files/fast26_slides_liu-yang.pdf"
USENIX_PAGE = "https://www.usenix.org/conference/fast26/presentation/liu-yang"
NEURIPS_PDF = "https://neurips.cc/media/neurips-2025/Slides/116061_qIBpEIC.pdf"
NEURIPS_PAGE = "https://neurips.cc/virtual/2025/poster/116061"
NEURIPS_FINAL = "https://neurips.cc/virtual/2025/loc/san-diego/poster/116061"
PDF_BYTES = b"%PDF-1.4\n% test deck\n"

USENIX_HTML = f"""<html><head><title>CacheSlide | USENIX</title></head><body>
<div class="field field-name-field-paper-description field-type-text-long"><div class="field-items">
<div class="field-item odd"><p>Agent prompts mix   invariant and dynamic segments.</p><p>We propose CacheSlide.</p></div></div></div>
<a href="{USENIX_PDF}">Slides</a></body></html>"""

NEURIPS_HTML = """<html><head><title>NeurIPS Poster KVLink</title></head><body>
<div class="abstract-text collapsed" id="abstractText"><div class="abstract-text-inner">
<p>We describe KVLink, an approach for efficient KV cache reuse.</p></div></div>
<a href="/media/neurips-2025/Slides/116061_qIBpEIC.pdf">Slides</a></body></html>"""

ROBOTS_USENIX = "User-agent: *\nCrawl-delay: 10\nDisallow: /private/\n"


class FakeNet:
    """URL → Response. 호출 순서와 (가짜) 시각을 기록한다."""

    def __init__(self, routes: dict[str, Response]):
        self.routes = routes
        self.calls: list[tuple[str, float]] = []
        self.now = 0.0
        self.sleeps: list[float] = []

    def get(self, url: str, ua: str) -> Response:
        assert ua.startswith("ConferenceLab-prototype/")
        self.calls.append((url, self.now))
        self.now += 0.5  # 응답 시간
        return self.routes.get(url, Response(404, url, "text/html", b""))

    def clock(self) -> float:
        return self.now

    def sleep(self, s: float) -> None:
        self.sleeps.append(s)
        self.now += s

    def fetcher(self, min_interval: float = 10.0) -> PoliteFetcher:
        return PoliteFetcher(min_interval=min_interval, get=self.get, clock=self.clock, sleep=self.sleep)


def ok(url: str, body: bytes, ctype: str = "application/pdf") -> Response:
    return Response(200, url, ctype, body)


def default_routes() -> dict[str, Response]:
    return {
        "https://www.usenix.org/robots.txt": ok("https://www.usenix.org/robots.txt", ROBOTS_USENIX.encode(), "text/plain"),
        "https://neurips.cc/robots.txt": ok("https://neurips.cc/robots.txt", b"User-agent: *\nDisallow: /static\n", "text/plain"),
        USENIX_PDF: ok(USENIX_PDF, PDF_BYTES),
        USENIX_PAGE: ok(USENIX_PAGE, USENIX_HTML.encode(), "text/html"),
        NEURIPS_PDF: ok(NEURIPS_PDF, PDF_BYTES + b"neurips"),
        # 실제 사이트처럼 발표 페이지가 지역 경로로 리다이렉트된다
        NEURIPS_PAGE: Response(302, NEURIPS_PAGE, "text/html", b"", "/virtual/2025/loc/san-diego/poster/116061"),
        NEURIPS_FINAL: ok(NEURIPS_FINAL, NEURIPS_HTML.encode(), "text/html"),
    }


def write_tsv(path: Path, rows: list[str]) -> Path:
    path.write_text(HEADER + "".join(r + "\n" for r in rows), encoding="utf-8")
    return path


ROW_USENIX = f"cacheslide-fast26\tFAST\t2026\tcandidate\t3\tauto\tno-explicit-license\tCacheSlide\t{USENIX_PDF}\t{USENIX_PAGE}"
ROW_NEURIPS = f"kvlink-neurips25\tNeurIPS\t2025\tcandidate\t3\tauto\tno-explicit-license\tKVLink\t{NEURIPS_PDF}\t{NEURIPS_PAGE}"


# ------------------------------------------------------------------ 덱 목록

def test_load_decks_validates(tmp_path: Path):
    decks = load_decks(write_tsv(tmp_path / "d.tsv", [ROW_USENIX, ROW_NEURIPS]))
    assert [d.deck_id for d in decks] == ["cacheslide-fast26", "kvlink-neurips25"]
    assert decks[0].year == 2026 and decks[0].prior_stars == 3
    with pytest.raises(ValueError, match="duplicate"):
        load_decks(write_tsv(tmp_path / "dup.tsv", [ROW_USENIX, ROW_USENIX]))
    speaker = "sd\tKakao\t2024\tcandidate\t1\tauto\tno-explicit-license\tX\thttps://speakerdeck.com/kakao/x\t"
    with pytest.raises(ValueError, match="must not be auto-fetched"):
        load_decks(write_tsv(tmp_path / "sd.tsv", [speaker]))
    # 손으로 받는 행은 허용
    assert load_decks(write_tsv(tmp_path / "m.tsv", [speaker.replace("\tauto\t", "\tmanual\t")]))[0].fetch == "manual"


def test_repo_deck_list_is_valid():
    from conflab.paths import DECKS_TSV

    decks = load_decks(DECKS_TSV)
    experiment_decks = [d for d in decks if d.role != "demo"]
    demo_decks = [d for d in decks if d.role == "demo"]
    assert len(experiment_decks) == len(demo_decks) == 20
    assert 2 <= sum(d.role == "trap" for d in experiment_decks) <= 4
    assert all(d.abstract_url for d in experiment_decks)
    assert all(d.ai_processing == "not_allowed" and d.license_status and d.speaker_name for d in demo_decks)


# ------------------------------------------------------------------ robots·간격

def gaps(net: FakeNet, host: str) -> list[float]:
    times = [t for u, t in net.calls if host in u]
    return [b - a for a, b in zip(times, times[1:])]


def test_min_interval_and_crawl_delay_per_host():
    routes = default_routes()
    routes["https://www.usenix.org/robots.txt"] = ok("https://www.usenix.org/robots.txt", b"User-agent: *\nCrawl-delay: 15\n", "text/plain")
    net = FakeNet(routes)
    f = net.fetcher()
    f.fetch(USENIX_PDF)  # robots + pdf
    f.fetch(USENIX_PAGE)
    f.fetch(NEURIPS_PDF)  # 다른 호스트: usenix 간격과 무관하게 바로 (robots만 먼저)
    g = gaps(net, "usenix")
    assert g[0] >= 15.0 and g[1] >= 15.0  # robots를 읽은 뒤부터 Crawl-delay 15 (최소 10보다 큼)
    neurips_first = next(t for u, t in net.calls if "neurips" in u)
    assert neurips_first - net.calls[2][1] < 10.0
    assert f.requests == 5


def test_min_interval_cannot_be_lowered_or_nan():
    for bad in (1.0, float("nan"), float("inf"), -5):
        with pytest.raises(ValueError):
            PoliteFetcher(min_interval=bad)


def test_redirect_hops_are_checked_and_throttled():
    net = FakeNet(default_routes())
    f = net.fetcher()
    resp = f.fetch(NEURIPS_PAGE)
    assert resp.status == 200 and resp.url == NEURIPS_FINAL
    urls = [u for u, _ in net.calls]
    assert urls == ["https://neurips.cc/robots.txt", NEURIPS_PAGE, NEURIPS_FINAL]
    assert all(g >= 10.0 for g in gaps(net, "neurips"))  # 리다이렉트 한 단계도 10초 간격


def test_redirect_into_disallowed_path_or_blocked_host_is_refused():
    routes = default_routes()
    to_private = "https://www.usenix.org/system/files/redirect.pdf"
    routes[to_private] = Response(301, to_private, "", b"", "/private/x.pdf")
    routes["https://www.usenix.org/private/x.pdf"] = ok("https://www.usenix.org/private/x.pdf", PDF_BYTES)
    to_blocked = "https://www.usenix.org/system/files/sd.pdf"
    routes[to_blocked] = Response(302, to_blocked, "", b"", "https://speakerd.s3.amazonaws.com/presentations/x.pdf")
    net = FakeNet(routes)
    f = net.fetcher()
    with pytest.raises(RobotsDisallowed, match="robots.txt disallows"):
        f.fetch(to_private)
    with pytest.raises(RobotsDisallowed, match="project rule"):
        f.fetch(to_blocked)
    called = [u for u, _ in net.calls]
    assert "https://www.usenix.org/private/x.pdf" not in called
    assert not any("speakerd" in u for u in called)


def test_too_many_redirects():
    routes = default_routes()
    loop = "https://www.usenix.org/loop"
    routes[loop] = Response(302, loop, "", b"", "/loop")
    with pytest.raises(ValueError, match="redirects"):
        FakeNet(routes).fetcher().fetch(loop)


def test_robots_status_handling():
    routes = default_routes()
    net = FakeNet(routes)
    f = net.fetcher()
    with pytest.raises(RobotsDisallowed):
        f.fetch("https://www.usenix.org/private/x.pdf")
    for host, status in (("icml.cc", 503), ("mlsys.org", 429), ("example.org", 403)):
        routes[f"https://{host}/robots.txt"] = Response(status, f"https://{host}/robots.txt", "", b"")
        with pytest.raises(RobotsDisallowed):
            f.fetch(f"https://{host}/media/x.pdf")
    # robots.txt 404 → 전부 허용
    f.fetch("https://openreview.net/media/x.pdf")
    # robots.txt가 다른 곳으로 리다이렉트되면 따라가서 읽는다
    routes["https://a.org/robots.txt"] = Response(301, "https://a.org/robots.txt", "", b"", "https://www.a.org/robots.txt")
    routes["https://www.a.org/robots.txt"] = ok("https://www.a.org/robots.txt", b"User-agent: *\nDisallow: /x\n", "text/plain")
    with pytest.raises(RobotsDisallowed):
        f.fetch("https://a.org/x/1.pdf")
    with pytest.raises(RobotsDisallowed, match="project rule"):
        f.fetch("https://underline.io/lecture/1")


# ------------------------------------------------------------------ 초록

def test_parse_abstract_usenix_and_virtual():
    text, title = parse_abstract(USENIX_HTML, "www.usenix.org")
    assert text == "Agent prompts mix invariant and dynamic segments.\nWe propose CacheSlide."
    assert title == "CacheSlide | USENIX"
    text, title = parse_abstract(NEURIPS_HTML, "neurips.cc")
    assert text == "We describe KVLink, an approach for efficient KV cache reuse."
    assert parse_abstract("<html><title>x</title><p>no abstract</p></html>", "neurips.cc") == (None, "x")


def test_parse_abstract_stops_at_element_end_despite_unclosed_tags():
    html = ('<html><head><title>Talk A</title></head><body><svg><title>Close icon</title></svg>'
            '<div class="abstract-text-inner"><p>A<p>B<li>C</div>'
            '<nav>Home | Login</nav><div>Other talk abstract</div></body></html>')
    text, title = parse_abstract(html, "neurips.cc")
    assert text == "A\nB\nC"
    assert title == "Talk A"  # 본문 SVG의 <title>은 넣지 않는다


# ------------------------------------------------------------------ 전체 수집

def test_collect_end_to_end_and_idempotent(tmp_path: Path):
    decks = load_decks(write_tsv(tmp_path / "d.tsv", [ROW_USENIX, ROW_NEURIPS]))
    raw, abst, man = tmp_path / "raw", tmp_path / "abs", tmp_path / "manifest.jsonl"
    net = FakeNet(default_routes())
    records = collect(decks, raw, abst, man, net.fetcher(), log=lambda _: None)
    r0 = records[0]
    assert r0["slides"]["status"] == "ok"
    assert r0["slides"]["sha256"] == hashlib.sha256(PDF_BYTES).hexdigest()
    assert r0["abstract"]["status"] == "ok" and r0["abstract"]["links_slides"] is True
    assert (raw / "cacheslide-fast26.pdf").read_bytes() == PDF_BYTES
    assert (abst / "kvlink-neurips25.txt").read_text(encoding="utf-8").startswith("We describe KVLink")
    assert records[1]["abstract"]["final_url"] == NEURIPS_FINAL
    # 매니페스트에는 본문이 없다
    saved = man.read_text(encoding="utf-8")
    assert "We describe KVLink" not in saved and "invariant" not in saved

    # 다시 실행하면 네트워크를 쓰지 않고 기록을 유지한다
    net2 = FakeNet({})
    again = collect(decks, raw, abst, man, net2.fetcher(), log=lambda _: None)
    assert net2.calls == []
    assert again[0]["slides"]["retrieved_at"] == r0["slides"]["retrieved_at"]
    assert again[0]["abstract"]["sha256"] == r0["abstract"]["sha256"]


def test_collect_error_statuses(tmp_path: Path):
    routes = default_routes()
    routes[USENIX_PDF] = ok(USENIX_PDF, b"<html>login</html>", "text/html")
    routes[NEURIPS_PDF] = Response(404, NEURIPS_PDF, "text/html", b"")
    # 다른 발표 페이지 (이 덱 PDF를 링크하지 않음)
    routes[NEURIPS_PAGE] = ok(NEURIPS_PAGE, NEURIPS_HTML.replace("116061_qIBpEIC", "999").encode(), "text/html")
    decks = load_decks(write_tsv(tmp_path / "d.tsv", [ROW_USENIX, ROW_NEURIPS]))
    recs = collect(decks, tmp_path / "raw", tmp_path / "abs", tmp_path / "m.jsonl", FakeNet(routes).fetcher(), log=lambda _: None)
    assert recs[0]["slides"]["status"] == "not_pdf"
    assert recs[1]["slides"]["status"] == "http_error" and recs[1]["slides"]["http_status"] == 404
    assert recs[1]["abstract"]["status"] == "mismatch"
    assert not (tmp_path / "raw" / "cacheslide-fast26.pdf").exists()


def test_manual_deck_and_subset_keeps_order(tmp_path: Path):
    manual = ROW_USENIX.replace("\tauto\t", "\tmanual\t")
    tsv = write_tsv(tmp_path / "d.tsv", [manual, ROW_NEURIPS])
    all_decks = load_decks(tsv)
    raw, abst, man = tmp_path / "raw", tmp_path / "abs", tmp_path / "m.jsonl"
    net = FakeNet(default_routes())
    recs = collect(all_decks, raw, abst, man, net.fetcher(), log=lambda _: None)
    assert recs[0]["slides"]["status"] == "missing_manual"
    assert all(USENIX_PDF != u for u, _ in net.calls)  # 손으로 받는 덱은 요청하지 않는다

    raw.mkdir(exist_ok=True)
    (raw / "cacheslide-fast26.pdf").write_bytes(PDF_BYTES)
    collect(all_decks[:1], raw, abst, man, net.fetcher(), order=[d.deck_id for d in all_decks], log=lambda _: None)
    lines = [json.loads(x) for x in man.read_text(encoding="utf-8").splitlines()]
    assert [r["deck_id"] for r in lines] == ["cacheslide-fast26", "kvlink-neurips25"]
    assert lines[0]["slides"]["status"] == "ok" and lines[0]["slides"]["method"] == "manual"
    assert "note" not in lines[0]["slides"]
    assert load_manifest(man)["kvlink-neurips25"]["slides"]["status"] == "ok"


def test_reuse_drops_stale_error_fields_and_url_change_redownloads(tmp_path: Path):
    decks = load_decks(write_tsv(tmp_path / "d.tsv", [ROW_USENIX]))
    raw, abst, man = tmp_path / "raw", tmp_path / "abs", tmp_path / "m.jsonl"
    collect(decks, raw, abst, man, FakeNet(default_routes()).fetcher(), log=lambda _: None)
    # decks.tsv에서 URL을 고치면 기존 파일을 재사용하지 않고 다시 받는다
    new_url = "https://www.usenix.org/system/files/fast26_slides_liu-yang-v2.pdf"
    routes = default_routes()
    routes[new_url] = ok(new_url, PDF_BYTES + b"v2")
    decks2 = load_decks(write_tsv(tmp_path / "d2.tsv", [ROW_USENIX.replace(USENIX_PDF, new_url)]))
    net = FakeNet(routes)
    rec = collect(decks2, raw, abst, man, net.fetcher(), log=lambda _: None)[0]
    assert new_url in [u for u, _ in net.calls]
    assert rec["slides"]["url"] == new_url and rec["slides"]["final_url"] == new_url
    assert rec["slides"]["sha256"] == hashlib.sha256(PDF_BYTES + b"v2").hexdigest()


def test_refresh_failure_keeps_previous_good_record(tmp_path: Path):
    decks = load_decks(write_tsv(tmp_path / "d.tsv", [ROW_USENIX]))
    raw, abst, man = tmp_path / "raw", tmp_path / "abs", tmp_path / "m.jsonl"
    good = collect(decks, raw, abst, man, FakeNet(default_routes()).fetcher(), log=lambda _: None)[0]
    routes = default_routes()
    routes[USENIX_PDF] = Response(503, USENIX_PDF, "", b"")
    routes[USENIX_PAGE] = Response(503, USENIX_PAGE, "", b"")
    rec = collect(decks, raw, abst, man, FakeNet(routes).fetcher(), refresh=True, log=lambda _: None)[0]
    assert rec["slides"]["status"] == "ok" and rec["slides"]["sha256"] == good["slides"]["sha256"]
    assert rec["slides"]["last_refresh_error"]["http_status"] == 503
    assert rec["abstract"]["status"] == "ok" and rec["abstract"]["last_refresh_error"]["status"] == "http_error"


def test_sticky_failures_are_not_requested_again(tmp_path: Path):
    routes = default_routes()
    routes[USENIX_PDF] = ok(USENIX_PDF, b"<html>not a pdf</html>", "text/html")
    routes[USENIX_PAGE] = ok(USENIX_PAGE, b"<html><title>x</title></html>", "text/html")
    decks = load_decks(write_tsv(tmp_path / "d.tsv", [ROW_USENIX]))
    raw, abst, man = tmp_path / "raw", tmp_path / "abs", tmp_path / "m.jsonl"
    first = collect(decks, raw, abst, man, FakeNet(routes).fetcher(), log=lambda _: None)[0]
    assert first["slides"]["status"] == "not_pdf" and first["abstract"]["status"] == "not_found"
    net = FakeNet(routes)
    collect(decks, raw, abst, man, net.fetcher(), log=lambda _: None)
    assert net.calls == []
    net = FakeNet(routes)
    collect(decks, raw, abst, man, net.fetcher(), refresh=True, log=lambda _: None)
    assert USENIX_PDF in [u for u, _ in net.calls]


def test_manual_file_must_be_pdf(tmp_path: Path):
    decks = load_decks(write_tsv(tmp_path / "d.tsv", [ROW_USENIX.replace("\tauto\t", "\tmanual\t")]))
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "cacheslide-fast26.pdf").write_bytes(b"<html>saved the web page by mistake</html>")
    rec = collect(decks, raw, tmp_path / "abs", tmp_path / "m.jsonl", FakeNet(default_routes()).fetcher(), log=lambda _: None)[0]
    assert rec["slides"]["status"] == "not_pdf"


def test_speakerdeck_cdn_is_blocked_in_deck_list(tmp_path: Path):
    row = "sd\tKakao\t2024\tcandidate\t1\tauto\tno-explicit-license\tX\thttps://speakerd.s3.amazonaws.com/presentations/abc/x.pdf\t"
    with pytest.raises(ValueError, match="must not be auto-fetched"):
        load_decks(write_tsv(tmp_path / "sd.tsv", [row]))


def test_robots_outage_is_retried_next_run(tmp_path: Path):
    routes = default_routes()
    routes["https://www.usenix.org/robots.txt"] = Response(503, "https://www.usenix.org/robots.txt", "", b"")
    decks = load_decks(write_tsv(tmp_path / "d.tsv", [ROW_USENIX]))
    raw, abst, man = tmp_path / "raw", tmp_path / "abs", tmp_path / "m.jsonl"
    net = FakeNet(routes)
    rec = collect(decks, raw, abst, man, net.fetcher(), log=lambda _: None)[0]
    assert rec["slides"]["status"] == "robots_unavailable" and rec["abstract"]["status"] == "robots_unavailable"
    assert [u for u, _ in net.calls] == ["https://www.usenix.org/robots.txt"]  # 덱·초록은 요청하지 않음
    net2 = FakeNet(default_routes())  # 다음 실행: robots.txt가 돌아옴 → 다시 시도
    rec2 = collect(decks, raw, abst, man, net2.fetcher(), log=lambda _: None)[0]
    assert rec2["slides"]["status"] == "ok" and rec2["abstract"]["status"] == "ok"


def test_non_http_schemes_and_blocked_host_variants():
    routes = default_routes()
    hop = "https://www.usenix.org/system/files/file.pdf"
    routes[hop] = Response(302, hop, "", b"", "file:///etc/passwd")
    f = FakeNet(routes).fetcher()
    with pytest.raises(RobotsDisallowed, match="scheme"):
        f.fetch(hop)
    with pytest.raises(RobotsDisallowed, match="scheme"):
        f.fetch("ftp://www.usenix.org/x.pdf")
    from conflab.collect import is_blocked

    assert is_blocked("https://speakerdeck.com./kakao/x")
    assert is_blocked("https://s3.amazonaws.com/speakerd/presentations/x.pdf")
    assert is_blocked("https://s3.us-east-1.amazonaws.com/speakerd/presentations/x.pdf")
    assert not is_blocked("https://s3.amazonaws.com/other-bucket/x.pdf")
