import pytest

from conflab_db import _q, migrate as migrate_mod
from conflab_db.connect import connect
from conflab_db.errors import Conflict, ValidationError
from conflab_db.migrate import migrate

TABLES = {
    "user", "conference", "conference_member", "room", "session", "session_host",
    "common_event", "talk", "talk_speaker", "material", "slide", "slide_part",
    "research_profile", "schedule_item", "note", "analysis", "analysis_item",
    "analysis_evidence", "feedback", "event_log", "embedding",
}


def chain(conn):
    """Insert one row per level with raw SQL and return their ids."""
    ids = {}
    ids["user"] = _q.insert(conn, "INSERT INTO user(email, name, password_hash) VALUES ('u@example.com', 'u', 'x')")
    ids["conf"] = _q.insert(conn, "INSERT INTO conference(slug, name, start_date, end_date) VALUES ('c', 'C', '2026-10-15', '2026-10-16')")
    ids["room"] = _q.insert(conn, "INSERT INTO room(conference_id, code) VALUES (?, '101')", (ids["conf"],))
    ids["session"] = _q.insert(
        conn, "INSERT INTO session(room_id, name, starts_at, ends_at) VALUES (?, 'S', '2026-10-15T10:00', '2026-10-15T11:00')",
        (ids["room"],))
    ids["talk"] = _q.insert(
        conn, "INSERT INTO talk(session_id, title, starts_at, ends_at) VALUES (?, 'T', '2026-10-15T10:00', '2026-10-15T10:20')",
        (ids["session"],))
    ids["material"] = _q.insert(
        conn, "INSERT INTO material(talk_id, file_path, sha256, mime) VALUES (?, 'f.pdf', ?, 'application/pdf')",
        (ids["talk"], "0" * 64))
    ids["slide"] = _q.insert(conn, "INSERT INTO slide(material_id, page_no) VALUES (?, 1)", (ids["material"],))
    return ids


def count(conn, table):
    return conn.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]


def test_migrate_is_idempotent_and_records_version():
    c = connect(":memory:")
    version = migrate(c)
    assert version >= 1
    assert migrate(c) == version
    assert c.execute("PRAGMA user_version").fetchone()["user_version"] == version


def test_all_tables_exist(conn):
    names = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert TABLES <= names


def test_migration_numbers_must_have_no_gaps(tmp_path, monkeypatch):
    (tmp_path / "001_a.sql").write_text("CREATE TABLE a (x);")
    (tmp_path / "003_c.sql").write_text("CREATE TABLE c (x);")
    monkeypatch.setattr(migrate_mod, "MIGRATIONS_DIR", tmp_path)
    with pytest.raises(RuntimeError, match="gaps"):
        migrate(connect(":memory:"))


def test_failed_migration_rolls_back(tmp_path, monkeypatch):
    (tmp_path / "001_a.sql").write_text("CREATE TABLE a (x);")
    (tmp_path / "002_b.sql").write_text("CREATE TABLE b (x);\nSELEC broken;")
    monkeypatch.setattr(migrate_mod, "MIGRATIONS_DIR", tmp_path)
    c = connect(":memory:")
    with pytest.raises(Exception):
        migrate(c)
    assert c.execute("PRAGMA user_version").fetchone()["user_version"] == 1
    assert c.execute("SELECT count(*) AS n FROM sqlite_master WHERE name = 'b'").fetchone()["n"] == 0


def test_email_unique_ignoring_case(conn):
    _q.insert(conn, "INSERT INTO user(email, name, password_hash) VALUES ('A@example.com', 'a', 'x')")
    with pytest.raises(Conflict):
        _q.insert(conn, "INSERT INTO user(email, name, password_hash) VALUES ('a@EXAMPLE.com', 'b', 'x')")


def test_foreign_keys_enforced(conn):
    with pytest.raises(ValidationError):
        _q.insert(conn, "INSERT INTO room(conference_id, code) VALUES (999, '101')")


def test_session_must_end_after_start(conn):
    ids = chain(conn)
    with pytest.raises(ValidationError):
        _q.insert(conn, "INSERT INTO session(room_id, name, starts_at, ends_at) VALUES (?, 'x', '2026-10-15T11:00', '2026-10-15T10:00')",
                  (ids["room"],))


def test_room_code_unique_per_conference(conn):
    ids = chain(conn)
    with pytest.raises(Conflict):
        _q.insert(conn, "INSERT INTO room(conference_id, code) VALUES (?, '101')", (ids["conf"],))


def test_material_defaults_are_private_to_ai(conn):
    ids = chain(conn)
    m = _q.one(conn, "SELECT visibility, ai_processing, status FROM material WHERE id = ?", (ids["material"],))
    assert m == {"visibility": "attendees_only", "ai_processing": "not_allowed", "status": "uploaded"}


def test_material_enum_checked(conn):
    ids = chain(conn)
    with pytest.raises(ValidationError):
        _q.run(conn, "UPDATE material SET visibility = 'everyone' WHERE id = ?", (ids["material"],))


@pytest.mark.parametrize("source,tier,ok", [
    ("text_layer", "T1", True), ("pptx", "T1", True), ("notes", "T1", True),
    ("ocr", "T2", True), ("vlm", "T3", True),
    ("vlm", "T1", False), ("ocr", "T1", False), ("text_layer", "T3", False),
])
def test_slide_part_source_and_tier_must_match(conn, source, tier, ok):
    ids = chain(conn)
    sql = "INSERT INTO slide_part(slide_id, source, tier, text) VALUES (?, ?, ?, 'x')"
    if ok:
        _q.insert(conn, sql, (ids["slide"], source, tier))
    else:
        with pytest.raises(ValidationError):
            _q.insert(conn, sql, (ids["slide"], source, tier))


def test_one_note_per_user_per_slide_and_one_memo_per_talk(conn):
    ids = chain(conn)
    slide_note = "INSERT INTO note(user_id, talk_id, slide_id, body) VALUES (?, ?, ?, 'x')"
    _q.insert(conn, slide_note, (ids["user"], ids["talk"], ids["slide"]))
    with pytest.raises(Conflict):
        _q.insert(conn, slide_note, (ids["user"], ids["talk"], ids["slide"]))
    memo = "INSERT INTO note(user_id, talk_id, slide_id, body) VALUES (?, ?, NULL, 'x')"
    _q.insert(conn, memo, (ids["user"], ids["talk"]))
    with pytest.raises(Conflict):
        _q.insert(conn, memo, (ids["user"], ids["talk"]))


def test_profile_keywords_must_be_json_array(conn):
    ids = chain(conn)
    with pytest.raises(ValidationError):
        _q.insert(conn, "INSERT INTO research_profile(user_id, keywords) VALUES (?, '{\"a\": 1}')", (ids["user"],))


def test_feedback_needs_exactly_one_target(conn):
    ids = chain(conn)
    sql = "INSERT INTO feedback(user_id, analysis_item_id, recommended_talk_id, label) VALUES (?, ?, ?, 'useful')"
    with pytest.raises(ValidationError):
        _q.insert(conn, sql, (ids["user"], None, None))
    _q.insert(conn, sql, (ids["user"], None, ids["talk"]))


def test_embedding_length_must_match_dim(conn):
    ids = chain(conn)
    sql = "INSERT INTO embedding(target_type, target_id, model, dim, vector) VALUES ('slide', ?, 'm', ?, ?)"
    with pytest.raises(ValidationError):
        _q.insert(conn, sql, (ids["slide"], 4, b"\x00" * 8))
    _q.insert(conn, sql, (ids["slide"], 2, b"\x00" * 8))


def test_deleting_conference_cascades_and_cleans_embeddings(conn):
    ids = chain(conn)
    _q.insert(conn, "INSERT INTO embedding(target_type, target_id, model, dim, vector) VALUES ('slide', ?, 'm', 1, ?)",
              (ids["slide"], b"\x00" * 4))
    _q.run(conn, "DELETE FROM conference WHERE id = ?", (ids["conf"],))
    for table in ("room", "session", "talk", "material", "slide", "embedding"):
        assert count(conn, table) == 0, table
    assert count(conn, "user") == 1


def test_deleting_user_keeps_conference(conn):
    ids = chain(conn)
    _q.run(conn, "UPDATE conference SET created_by = ? WHERE id = ?", (ids["user"], ids["conf"]))
    _q.run(conn, "DELETE FROM user WHERE id = ?", (ids["user"],))
    assert _q.one(conn, "SELECT created_by FROM conference") == {"created_by": None}
