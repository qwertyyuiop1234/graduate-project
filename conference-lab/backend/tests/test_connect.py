import pytest

from conflab_db import _q
from conflab_db.connect import connect
from conflab_db.errors import Conflict, NotFound, ValidationError


@pytest.fixture
def raw():
    c = connect(":memory:")
    c.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, k TEXT UNIQUE, n INTEGER CHECK (n > 0))")
    yield c
    c.close()


def test_foreign_keys_are_on():
    c = connect(":memory:")
    assert c.execute("PRAGMA foreign_keys").fetchone() == {"foreign_keys": 1}


def test_rows_are_dicts(raw):
    assert _q.one(raw, "SELECT 1 AS x") == {"x": 1}


def test_insert_returns_row_id(raw):
    assert _q.insert(raw, "INSERT INTO t(k, n) VALUES (?, ?)", ("a", 1)) == 1


def test_unique_violation_is_conflict(raw):
    _q.insert(raw, "INSERT INTO t(k, n) VALUES ('a', 1)")
    with pytest.raises(Conflict):
        _q.insert(raw, "INSERT INTO t(k, n) VALUES ('a', 2)")


def test_check_violation_is_validation_error(raw):
    with pytest.raises(ValidationError):
        _q.insert(raw, "INSERT INTO t(k, n) VALUES ('a', 0)")


def test_get_missing_row_raises_not_found(raw):
    with pytest.raises(NotFound, match="thing"):
        _q.get(raw, "SELECT * FROM t WHERE id = ?", (9,), "thing")


def test_many_returns_list_of_dicts(raw):
    _q.insert(raw, "INSERT INTO t(k, n) VALUES ('a', 1)")
    _q.insert(raw, "INSERT INTO t(k, n) VALUES ('b', 2)")
    assert _q.many(raw, "SELECT k FROM t ORDER BY k") == [{"k": "a"}, {"k": "b"}]


def test_connection_can_move_to_another_thread(tmp_path):
    import threading

    from conflab_db import open_db

    conn = open_db(tmp_path / "t.db", check_same_thread=False)
    out = []
    t = threading.Thread(target=lambda: out.append(conn.execute("SELECT 1 AS x").fetchone()["x"]))
    t.start(); t.join()
    conn.close()
    assert out == [1]
