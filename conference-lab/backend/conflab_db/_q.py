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
            raise Conflict(str(e)) from e
        raise ValidationError(str(e)) from e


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
