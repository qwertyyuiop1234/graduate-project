"""Conference Lab SQLite data layer."""
import os
import sqlite3

from .connect import connect
from .migrate import migrate as _migrate  # keep conflab_db.migrate pointing at the module

__all__ = ["connect", "open_db"]


def open_db(path: str | os.PathLike = ":memory:", *, check_same_thread: bool = True) -> sqlite3.Connection:
    """Connect and bring the schema up to date."""
    conn = connect(path, check_same_thread=check_same_thread)
    _migrate(conn)
    return conn
