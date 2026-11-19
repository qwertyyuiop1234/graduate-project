"""Evaluation event log (AGENTS.md §10). Never store note bodies or other free text."""
import json
import sqlite3

from . import _q
from .errors import ValidationError

FORBIDDEN_KEYS = frozenset({"body", "text", "note"})


def _check(value) -> None:
    if isinstance(value, dict):
        bad = FORBIDDEN_KEYS & set(value)
        if bad:
            raise ValidationError("기록에 개인 노트나 연구 프로필 내용을 포함할 수 없습니다.")
        for v in value.values():
            _check(v)
    elif isinstance(value, list):
        for v in value:
            _check(v)


def log_event(conn: sqlite3.Connection, user_id: int | None, event: str, payload: dict | None = None) -> int:
    payload = payload or {}
    _check(payload)
    return _q.insert(conn, "INSERT INTO event_log(user_id, event, payload) VALUES (?, ?, ?)",
                     (user_id, event, json.dumps(payload, ensure_ascii=False)))
