"""Apply migrations/NNN_name.sql files in order, tracking progress in PRAGMA user_version."""
import re
import sqlite3
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
_NAME = re.compile(r"^(\d{3})_[a-z0-9_]+\.sql$")


def _migrations() -> list[tuple[int, Path]]:
    found = sorted(
        (int(m.group(1)), p)
        for p in MIGRATIONS_DIR.iterdir()
        if (m := _NAME.match(p.name))
    )
    numbers = [n for n, _ in found]
    if numbers != list(range(1, len(numbers) + 1)):
        raise RuntimeError(f"migration numbers must run 1..N without gaps, got {numbers}")
    return found


def migrate(conn: sqlite3.Connection) -> int:
    """Apply every migration newer than user_version. Each file runs in its own transaction."""
    current = conn.execute("PRAGMA user_version").fetchone()["user_version"]
    for number, path in _migrations():
        if number <= current:
            continue
        sql = path.read_text(encoding="utf-8")
        # The extraction branch shipped live AI as version 3, while admin used
        # version 3 for join codes. Upgrade either history without losing data.
        if number == 4 and current == 3 and conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'ai_job'"
        ).fetchone():
            has_join_code = any(row["name"] == "join_code" for row in conn.execute("PRAGMA table_info(conference)"))
            sql = "" if has_join_code else (MIGRATIONS_DIR / "003_join_code.sql").read_text(encoding="utf-8")
        script = f"BEGIN;\n{sql}\nPRAGMA user_version = {number};\nCOMMIT;"
        try:
            conn.executescript(script)
        except sqlite3.Error:
            if conn.in_transaction:
                conn.rollback()
            # API 서버와 작업자가 동시에 열면 다른 쪽이 먼저 적용했을 수 있다 (같은 트랜잭션에서 버전도 올린다)
            done = conn.execute("PRAGMA user_version").fetchone()["user_version"]
            if done >= number:
                current = done
                continue
            raise
        current = number
    return current
