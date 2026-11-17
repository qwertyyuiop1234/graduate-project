"""robots.txt 해석 (RFC 9309).

표준 라이브러리 `urllib.robotparser`는 `*`·`$` 와일드카드를 지원하지 않고, 가장 긴 규칙이 아니라
먼저 나온 규칙을 쓴다. 그래서 실제로 금지된 URL을 허용으로 볼 수 있다. 여기서는 RFC 9309대로
- 우리 User-Agent 제품 토큰과 맞는 그룹을 고르고(없으면 `*`), 같은 이름의 그룹은 합친다.
- 경로에 맞는 규칙 중 가장 긴 것을 쓰고, 길이가 같으면 Allow가 이긴다.
- `Crawl-delay`(비표준 확장)를 읽는다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit


@dataclass
class RobotsRules:
    rules: list[tuple[bool, str]] = field(default_factory=list)  # (allow, pattern)
    crawl_delay: float | None = None
    allow_all: bool = False
    disallow_all: bool = False
    unavailable: bool = False  # robots.txt를 일시적으로 못 받음 (5xx·429·네트워크). 이번 실행은 전부 금지, 다음 실행에 재시도

    def can_fetch(self, url: str) -> bool:
        if self.disallow_all:
            return False
        if self.allow_all:
            return True
        parts = urlsplit(url)
        path = normalize_path((parts.path or "/") + (f"?{parts.query}" if parts.query else ""))
        best: tuple[int, bool] | None = None
        for allow, pattern in self.rules:
            if not pattern:  # 빈 Disallow = 제한 없음
                continue
            norm = normalize_path(pattern)
            if _matches(norm, path):
                length = len(norm)
                if best is None or length > best[0] or (length == best[0] and allow and not best[1]):
                    best = (length, allow)
        return True if best is None else best[1]


_UNRESERVED = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
_PCT = re.compile(r"%([0-9A-Fa-f]{2})")


def normalize_path(s: str) -> str:
    """RFC 9309 §2.2.2 비교 전 정규화: 비ASCII는 UTF-8 퍼센트 인코딩, 예약되지 않은 문자의 %XX는 풀고,
    나머지 %XX는 대문자로. 그래서 `/%7Euser/`와 `/~user/`가 같게 비교된다. (`*`, `$`는 그대로)"""
    s = "".join(c if ord(c) < 128 else "".join(f"%{b:02X}" for b in c.encode("utf-8")) for c in s)

    def fix(m: re.Match) -> str:
        ch = chr(int(m.group(1), 16))
        return ch if ch in _UNRESERVED else f"%{m.group(1).upper()}"

    return _PCT.sub(fix, s)


def _matches(pattern: str, path: str) -> bool:
    anchored = pattern.endswith("$")
    body = pattern[:-1] if anchored else pattern
    regex = "".join(".*" if ch == "*" else re.escape(ch) for ch in body)
    return re.match(regex + ("$" if anchored else ""), path) is not None


def product_token(user_agent: str) -> str:
    return user_agent.split("/", 1)[0].split()[0].lower()


def parse_robots(text: str, user_agent: str) -> RobotsRules:
    token = product_token(user_agent)
    text = text.lstrip("\ufeff")  # UTF-8 BOM이 남아 있으면 첫 user-agent 줄을 못 읽고 전부 허용이 된다
    groups: list[tuple[list[str], list[tuple[bool, str]], list[float]]] = []
    agents: list[str] = []
    rules: list[tuple[bool, str]] = []
    delays: list[float] = []
    in_rules = False

    def close() -> None:
        if agents:
            groups.append((agents, rules, delays))

    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        key, value = (x.strip() for x in line.split(":", 1))
        key = key.lower()
        if key == "user-agent":
            if in_rules:  # 규칙 다음에 나온 user-agent는 새 그룹의 시작
                close()
                agents, rules, delays, in_rules = [], [], [], False
            agents.append(value.lower())
        elif key in ("allow", "disallow"):
            if not agents:
                continue  # 그룹 밖 규칙은 무시
            in_rules = True
            rules.append((key == "allow", value))
        elif key == "crawl-delay":
            if not agents:
                continue
            in_rules = True
            try:
                delays.append(float(value))
            except ValueError:
                pass
    close()

    def pick(match) -> RobotsRules | None:
        chosen = [g for g in groups if any(match(a) for a in g[0])]
        if not chosen:
            return None
        merged = RobotsRules()
        for _, r, d in chosen:
            merged.rules.extend(r)
            if d and merged.crawl_delay is None:
                merged.crawl_delay = d[0]
        return merged

    return pick(lambda a: a != "*" and a == token) or pick(lambda a: a == "*") or RobotsRules(allow_all=True)
