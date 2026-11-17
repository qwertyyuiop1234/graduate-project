"""Store and read embedding vectors as float32 BLOBs.

Computing embeddings and searching them is sub-project ③. With numpy:
    vec = np.frombuffer(blob, dtype=np.float32)
"""
import sqlite3
from array import array
from collections.abc import Iterable, Iterator

from . import _q
from .errors import ValidationError

TARGET_TABLE = {"slide": "slide", "abstract": "talk", "profile": "user"}
_NOW = "strftime('%Y-%m-%dT%H:%M:%S', 'now')"


def put_embedding(conn: sqlite3.Connection, target_type: str, target_id: int, model: str,
                  vector: Iterable[float]) -> None:
    table = TARGET_TABLE.get(target_type)
    if table is None:
        raise ValidationError(f"target_type must be one of {tuple(TARGET_TABLE)}: {target_type!r}")
    _q.get(conn, f"SELECT id FROM {table} WHERE id = ?", (target_id,), target_type)
    values = array("f", (float(x) for x in vector))
    if len(values) == 0:
        raise ValidationError("vector must not be empty")
    _q.run(
        conn,
        "INSERT INTO embedding(target_type, target_id, model, dim, vector) VALUES (?, ?, ?, ?, ?)"
        " ON CONFLICT(target_type, target_id, model) DO UPDATE SET"
        f" dim = excluded.dim, vector = excluded.vector, created_at = {_NOW}",
        (target_type, target_id, model, len(values), values.tobytes()))


def get_embedding(conn: sqlite3.Connection, target_type: str, target_id: int, model: str) -> list[float] | None:
    row = _q.one(conn, "SELECT vector FROM embedding WHERE target_type = ? AND target_id = ? AND model = ?",
                 (target_type, target_id, model))
    return None if row is None else list(array("f", row["vector"]))


def iter_embeddings(conn: sqlite3.Connection, target_type: str, model: str) -> Iterator[tuple[int, bytes]]:
    cursor = _q.run(conn, "SELECT target_id, vector FROM embedding WHERE target_type = ? AND model = ?"
                          " ORDER BY target_id", (target_type, model))
    for row in cursor:
        yield row["target_id"], row["vector"]
