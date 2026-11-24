"""Query helpers that turn sqlite3 integrity errors into domain errors."""
import sqlite3
from collections.abc import Mapping, Sequence
from typing import Any

from .errors import Conflict, NotFound, ValidationError

Params = Sequence[Any] | Mapping[str, Any]


def run(conn: sqlite3.Connection, sql: str, params: Params = ()) -> sqlite3.Cursor:
    try:
        return conn.execute(sql, params)
    except sqlite3.IntegrityError as e:
        if "UNIQUE constraint failed" in str(e):
            raise Conflict("이미 등록된 항목입니다. 중복된 값을 확인해 주세요.") from e
        raise ValidationError("저장할 수 없는 입력값입니다. 필수 항목과 연결된 자료를 확인해 주세요.") from e


def insert(conn: sqlite3.Connection, sql: str, params: Params = ()) -> int:
    return run(conn, sql, params).lastrowid


def one(conn: sqlite3.Connection, sql: str, params: Params = ()) -> dict | None:
    return run(conn, sql, params).fetchone()


def get(conn: sqlite3.Connection, sql: str, params: Params, what: str) -> dict:
    row = one(conn, sql, params)
    if row is None:
        raise NotFound(what)
    return row


def many(conn: sqlite3.Connection, sql: str, params: Params = ()) -> list[dict]:
    return run(conn, sql, params).fetchall()
