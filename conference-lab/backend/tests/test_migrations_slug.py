"""006: 예전 영문 학회 주소는 12자리 숫자로 바뀌고, 옛 주소는 없는 주소가 된다."""
import re
import sqlite3

from conflab_db import migrate


def _db_before_006() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    for number, path in migrate._migrations():  # 005까지만 적용한 예전 DB
        if number <= 5:
            conn.executescript(path.read_text(encoding="utf-8"))
    conn.execute("PRAGMA user_version = 5")
    conn.execute("INSERT INTO user(email, name, password_hash) VALUES ('o@example.com', 'o', 'x')")
    for slug in ("acl2026-fictional", "lab-seminar", "123456789012"):
        conn.execute("INSERT INTO conference(slug, name, start_date, end_date, created_by) VALUES (?, 'n', '2026-10-15', '2026-10-15', 1)",
                     (slug,))
    conn.commit()
    return conn


def test_old_addresses_become_12_digits():
    conn = _db_before_006()
    migrate.migrate(conn)
    slugs = [r["slug"] for r in conn.execute("SELECT slug FROM conference ORDER BY id")]
    assert slugs[0] == "224479240295"  # 가상 학회는 고정 주소
    assert re.fullmatch(r"[1-9][0-9]{11}", slugs[1])  # 그 밖의 영문 주소는 새 랜덤 주소
    assert slugs[2] == "123456789012"  # 이미 12자리면 그대로
    assert conn.execute("SELECT count(*) FROM conference WHERE slug IN ('acl2026-fictional', 'lab-seminar')").fetchone()[0] == 0
