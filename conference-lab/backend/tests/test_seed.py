import sqlite3

from conflab_db import auth, material, personal, seed


def test_seed_counts(conn):
    out = seed.seed(conn)
    assert len(out["talks"]) == 40
    expected = {"room": 4, "session": 8, "talk": 40, "common_event": 4, "material": 39, "slide": 8 + 38 * 6}
    for table, n in expected.items():
        assert conn.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"] == n, table
    assert conn.execute("SELECT is_fictional FROM conference").fetchone()["is_fictional"] == 1


def test_seed_reproduces_mockup_edge_cases(conn):
    talks = seed.seed(conn)["talks"]
    assert material.ai_usable_slides(conn, talks["101-a2"])["reason"] == "ai_not_allowed"
    assert material.ai_usable_slides(conn, talks["104-p3"])["reason"] == "no_material"
    usable = material.ai_usable_slides(conn, talks["102-a1"])["slides"]
    assert [s["page_no"] for s in usable] == [1, 2, 3, 4, 6]
    main = material.ai_usable_slides(conn, talks["101-a1"])["slides"]
    assert len(main) == 8 and "A100 80GB" in main[4]["parts"][0]["text"]


def test_seed_adds_mockup_notes(conn):
    out = seed.seed(conn)
    user = out["users"]["attendee"]
    notes = personal.list_notes(conn, user, user, out["talks"]["101-a1"])
    assert [(n["page_no"], n["body"][:6]) for n in notes] == [(None, "질문: 멀티"), (6, "4K부터 T")]


def test_seed_users_can_log_in(conn):
    out = seed.seed(conn)
    user = auth.login(conn, "attendee@example.com", seed.PASSWORD)
    assert user["id"] == out["users"]["attendee"]
    assert auth.roles_of(conn, out["users"]["host"], out["conference_id"]) == {"host"}


def test_cli_creates_file_and_refuses_overwrite(tmp_path, capsys):
    db = tmp_path / "data.nosync" / "conflab.db"
    assert seed.main([str(db)]) == 0
    assert seed.main([str(db)]) == 1
    assert "--force" in capsys.readouterr().err
    assert seed.main([str(db), "--force"]) == 0
    c = sqlite3.connect(db)
    assert c.execute("SELECT count(*) FROM talk").fetchone()[0] == 40
    c.close()
