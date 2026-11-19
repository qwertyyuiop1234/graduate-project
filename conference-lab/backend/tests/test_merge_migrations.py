"""Both previously deployed version-3 schemas must upgrade safely."""
import pytest
from conflab_db.connect import connect
from conflab_db.migrate import MIGRATIONS_DIR, migrate, _migrations


@pytest.mark.parametrize("history", ["admin", "extraction"])
def test_upgrade_either_version_three(history, tmp_path):
    conn = connect(tmp_path / "upgrade.db")
    paths = sorted(MIGRATIONS_DIR.glob("*.sql"))
    for path in paths[:2]:
        conn.executescript(path.read_text())
    third = "003_join_code.sql" if history == "admin" else "004_live_ai.sql"
    conn.executescript((MIGRATIONS_DIR / third).read_text())
    conn.execute("PRAGMA user_version = 3")
    conn.execute("INSERT INTO user(email, name, password_hash) VALUES ('kept@example.com', 'kept', 'hash')")
    conn.commit()
    assert migrate(conn) == len(_migrations())
    assert migrate(conn) == len(_migrations())
    assert conn.execute("SELECT name FROM user WHERE email = 'kept@example.com'").fetchone()["name"] == "kept"
    assert "join_code" in {r["name"] for r in conn.execute("PRAGMA table_info(conference)")}
    assert conn.execute("SELECT count(*) AS n FROM ai_job").fetchone()["n"] == 0
    conn.close()
