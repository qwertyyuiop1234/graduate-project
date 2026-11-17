from __future__ import annotations

from conflab.robots import parse_robots, product_token

UA = "ConferenceLab-prototype/0.1.0 (university course project)"


def test_product_token():
    assert product_token(UA) == "conferencelab-prototype"


def test_wildcards_and_end_anchor():
    r = parse_robots("User-agent: *\nDisallow: /*.pdf$\nDisallow: /media/*/Slides/\n", UA)
    assert not r.can_fetch("https://x.org/media/a.pdf")
    assert r.can_fetch("https://x.org/media/a.pdf?download=1")  # $ 때문에 쿼리가 붙으면 안 맞음
    assert not r.can_fetch("https://x.org/media/icml-2025/Slides/1.png")
    assert r.can_fetch("https://x.org/virtual/2025/poster/1")


def test_longest_match_wins_and_allow_wins_ties():
    r = parse_robots("User-agent: *\nAllow: /\nDisallow: /media/\nAllow: /media/public/\n", UA)
    assert not r.can_fetch("https://x.org/media/a.pdf")  # stdlib(first match)는 여기서 허용해 버린다
    assert r.can_fetch("https://x.org/media/public/a.pdf")
    tie = parse_robots("User-agent: *\nDisallow: /a\nAllow: /a\n", UA)
    assert tie.can_fetch("https://x.org/a")


def test_group_selection_merging_and_crawl_delay():
    text = """
# comment
User-agent: GPTBot
Disallow: /

User-agent: *
Disallow: /static
Crawl-delay: 10

User-agent: conferencelab-prototype
Disallow: /private
User-agent: other
Crawl-delay: 3

User-agent: someone
User-agent: ConferenceLab-Prototype
Disallow: /drafts
"""
    r = parse_robots(text, UA)
    # 우리 토큰 그룹만 쓴다 (* 그룹의 /static, Crawl-delay 10은 적용 안 됨). 같은 이름 그룹 두 개는 합친다.
    assert not r.can_fetch("https://x.org/private/a")
    assert not r.can_fetch("https://x.org/drafts/a")
    assert r.can_fetch("https://x.org/static/a")
    # 규칙 뒤에 나온 "User-agent: other"는 새 그룹이라, 그 Crawl-delay 3은 우리 것이 아니다
    assert r.crawl_delay is None
    star = parse_robots("User-agent: GPTBot\nDisallow: /\n\nUser-agent: *\nDisallow: /static\nCrawl-delay: 10\n", UA)
    assert star.crawl_delay == 10 and not star.can_fetch("https://x.org/static/x") and star.can_fetch("https://x.org/a")


def test_empty_disallow_and_no_matching_group():
    assert parse_robots("User-agent: *\nDisallow:\n", UA).can_fetch("https://x.org/anything")
    assert parse_robots("User-agent: GPTBot\nDisallow: /\n", UA).can_fetch("https://x.org/a")
    assert parse_robots("", UA).can_fetch("https://x.org/a")


def test_real_neurips_style_rules():
    text = """User-agent: *
Disallow: /static
Disallow: /virtual/*/search
Disallow: /*?*page=

User-agent: GPTBot
Disallow: /virtual/
Crawl-delay: 10
"""
    r = parse_robots(text, UA)
    assert r.can_fetch("https://neurips.cc/media/neurips-2025/Slides/116061_qIBpEIC.pdf")
    assert r.can_fetch("https://neurips.cc/virtual/2025/loc/san-diego/poster/116061")
    assert not r.can_fetch("https://neurips.cc/virtual/2025/search?q=kv")
    assert not r.can_fetch("https://neurips.cc/careers?page=2")
    assert r.crawl_delay is None


def test_bom_is_ignored():
    r = parse_robots("\ufeffUser-agent: *\nDisallow: /private/\n", UA)
    assert not r.can_fetch("https://x.org/private/x")


def test_percent_encoding_is_normalized():
    r = parse_robots("User-agent: *\nDisallow: /%7Euser/\nDisallow: /caf%C3%A9\n", UA)
    assert not r.can_fetch("https://x.org/~user/a.pdf")
    assert not r.can_fetch("https://x.org/%7euser/a.pdf")
    assert not r.can_fetch("https://x.org/café/menu")
    assert r.can_fetch("https://x.org/user/a.pdf")
