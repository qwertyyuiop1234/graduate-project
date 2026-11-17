import os
import sqlite3


def _dict_row(cursor: sqlite3.Cursor, row: tuple) -> dict:
    return {col[0]: row[i] for i, col in enumerate(cursor.description)}


def connect(path: str | os.PathLike = ":memory:", *, check_same_thread: bool = True) -> sqlite3.Connection:
    """Open a connection with the settings every conflab_db function relies on.

    SQLite starts each connection with foreign keys OFF, so this must be used
    instead of sqlite3.connect.

    check_same_thread=False lets one thread open the connection and another use it
    (a web server's per-request connection). Never use one connection from two
    threads at the same time.
    """
    conn = sqlite3.connect(path, check_same_thread=check_same_thread)
    conn.row_factory = _dict_row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn
