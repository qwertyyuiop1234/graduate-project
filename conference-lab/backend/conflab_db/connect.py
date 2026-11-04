import os
import sqlite3


def _dict_row(cursor: sqlite3.Cursor, row: tuple) -> dict:
    return {col[0]: row[i] for i, col in enumerate(cursor.description)}


def connect(path: str | os.PathLike = ":memory:") -> sqlite3.Connection:
    """Open a connection with the settings every conflab_db function relies on.

    SQLite starts each connection with foreign keys OFF, so this must be used
    instead of sqlite3.connect.
    """
    conn = sqlite3.connect(path)
    conn.row_factory = _dict_row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn
