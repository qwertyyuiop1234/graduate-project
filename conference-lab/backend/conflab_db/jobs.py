"""Queue for live AI work: research-connection analysis, material summary, talk recommendation.

The API only enqueues (AGENTS.md §6: long work runs in the background). The worker in
prototype/ (`python -m conflab worker`) claims a job, calls the LLM through the AI gate,
verifies the result, saves it, and finishes the job. API and worker share one SQLite file
(WAL mode). claim_next is a single UPDATE ... RETURNING, so two workers never take the same job.

The worker writes a heartbeat every few seconds. If no worker has been seen recently, the API
does not accept live jobs (it falls back to prepared results or says live AI is off), and
expire() fails jobs that no worker will pick up, so the screen never waits on them forever.
"""
import json
import sqlite3

from . import _q
from .errors import NotFound, RateLimited, ValidationError

KINDS = ("analysis", "summary", "recommend")
PENDING = ("queued", "running")
HOURLY_LIMIT = 30  # jobs per user per hour (each job is one or a few paid LLM calls)
HEARTBEAT_MAX_AGE = 20  # seconds without a heartbeat before the worker counts as stopped
QUEUE_MAX_AGE = 600  # seconds a job may wait in the queue before it is dropped
RUN_MAX_AGE = 900  # seconds a job may run before it counts as lost (a write that failed, a hung call)
INTERRUPTED = "작업자가 멈춰 이 작업이 중단됨. 다시 요청해 주세요."
WORKER_GONE = "실시간 AI 작업자가 꺼져 이 작업을 처리하지 못함. 다시 요청해 주세요."
TOO_OLD = "너무 오래 기다려 이 작업을 취소함. 다시 요청해 주세요."
_NOW = "strftime('%Y-%m-%dT%H:%M:%S', 'now')"


def view(job: dict | None) -> dict | None:
    """What the screen may see about a job (no params, no internal ids beyond the result)."""
    if job is None:
        return None
    return {"id": job["id"], "kind": job["kind"], "status": job["status"], "step": job["step"], "error": job["error"],
            "talk_id": job["talk_id"], "created_at": job["created_at"]}


def enqueue(conn: sqlite3.Connection, user_id: int, kind: str, *, talk_id: int | None = None,
            conference_id: int | None = None, params: dict | None = None) -> dict:
    """Add a job, or return the same user's identical job that is still waiting or running.

    Call inside `with conn:`. The duplicate check, the hourly limit and the insert run in one
    write transaction (BEGIN IMMEDIATE), so two quick clicks cannot create two paid jobs.
    """
    if kind not in KINDS:
        raise ValidationError(f"kind must be one of {KINDS}: {kind!r}")
    params = params or {}
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")
    same = _q.one(conn, "SELECT * FROM ai_job WHERE user_id = ? AND kind = ? AND talk_id IS ? AND conference_id IS ?"
                        " AND status IN ('queued', 'running') ORDER BY id DESC LIMIT 1",
                  (user_id, kind, talk_id, conference_id))
    if same is not None and json.loads(same["params"]) == params:
        return same
    recent = _q.one(conn, "SELECT count(*) AS n FROM ai_job WHERE user_id = ?"
                          " AND created_at >= strftime('%Y-%m-%dT%H:%M:%S', 'now', '-1 hour')", (user_id,))["n"]
    if recent >= HOURLY_LIMIT:
        raise RateLimited(f"AI 요청이 너무 많음: 한 시간에 {HOURLY_LIMIT}번까지. 잠시 뒤 다시 시도해 주세요.")
    job_id = _q.insert(conn, "INSERT INTO ai_job(user_id, kind, talk_id, conference_id, params, step)"
                             " VALUES (?, ?, ?, ?, ?, '대기 중')",
                       (user_id, kind, talk_id, conference_id, json.dumps(params, ensure_ascii=False)))
    return get(conn, job_id)


def get(conn: sqlite3.Connection, job_id: int) -> dict:
    return _q.get(conn, "SELECT * FROM ai_job WHERE id = ?", (job_id,), "ai_job")


def get_for(conn: sqlite3.Connection, actor_id: int, job_id: int) -> dict:
    """A job of this user. Another user's job looks the same as a missing one (no id probing)."""
    job = _q.one(conn, "SELECT * FROM ai_job WHERE id = ? AND user_id = ?", (job_id, actor_id))
    if job is None:
        raise NotFound("ai_job")
    return job


def pending(conn: sqlite3.Connection, user_id: int, kind: str, *, talk_id: int | None = None,
            conference_id: int | None = None) -> dict | None:
    """The user's waiting or running job of this kind (so a reloaded page can keep showing progress)."""
    return _q.one(conn, "SELECT * FROM ai_job WHERE user_id = ? AND kind = ? AND talk_id IS ? AND conference_id IS ?"
                        " AND status IN ('queued', 'running') ORDER BY id DESC LIMIT 1",
                  (user_id, kind, talk_id, conference_id))


def pending_talk_jobs(conn: sqlite3.Connection, user_id: int, kind: str, conference_id: int) -> list[dict]:
    """이 학회 발표들에 걸린 이 사용자의 기다리는·도는 작업 (발표마다 가장 최근 것 하나). 내 일정·내 연구 화면용."""
    return _q.many(
        conn,
        "SELECT j.* FROM ai_job j JOIN talk t ON t.id = j.talk_id JOIN session s ON s.id = t.session_id"
        " JOIN room r ON r.id = s.room_id"
        " WHERE j.user_id = ? AND j.kind = ? AND r.conference_id = ? AND j.status IN ('queued', 'running')"
        " AND j.id = (SELECT max(j2.id) FROM ai_job j2 WHERE j2.user_id = j.user_id AND j2.kind = j.kind"
        "             AND j2.talk_id = j.talk_id AND j2.status IN ('queued', 'running'))"
        " ORDER BY t.starts_at, r.code, t.id",
        (user_id, kind, conference_id))


_ORPHAN = ("status = 'running' AND (coalesce(worker, '') NOT IN (SELECT name FROM worker_heartbeat"
           "   WHERE seen_at >= strftime('%Y-%m-%dT%H:%M:%S', 'now', ?))"
           " OR started_at < strftime('%Y-%m-%dT%H:%M:%S', 'now', ?))")
_STALE_QUEUE = "status = 'queued' AND created_at < strftime('%Y-%m-%dT%H:%M:%S', 'now', ?)"


def expire(conn: sqlite3.Connection, *, worker_alive: bool) -> int:
    """Fail jobs nobody will finish, so a screen never waits on them:
    - every pending job when no worker runs
    - running jobs whose worker stopped (killed without cleanup, even if another worker runs now) or that ran too long
    - jobs queued too long
    Call inside `with conn:`. A cheap read comes first: the write lock is taken only when something is due."""
    hb, run_age, queue_age = f"-{HEARTBEAT_MAX_AGE} seconds", f"-{RUN_MAX_AGE} seconds", f"-{QUEUE_MAX_AGE} seconds"
    due = _q.one(conn, f"SELECT 1 AS x FROM ai_job WHERE (? = 0 AND status IN ('queued', 'running')) OR ({_ORPHAN})"
                       f" OR ({_STALE_QUEUE}) LIMIT 1", (int(worker_alive), hb, run_age, queue_age))
    if due is None:
        return 0
    n = 0
    if not worker_alive:
        n += _q.run(conn, f"UPDATE ai_job SET status = 'failed', error = ?, finished_at = {_NOW}"
                          " WHERE status IN ('queued', 'running')", (WORKER_GONE,)).rowcount
    n += _q.run(conn, f"UPDATE ai_job SET status = 'failed', error = ?, finished_at = {_NOW} WHERE {_ORPHAN}",
                (INTERRUPTED, hb, run_age)).rowcount
    n += _q.run(conn, f"UPDATE ai_job SET status = 'failed', error = ?, finished_at = {_NOW} WHERE {_STALE_QUEUE}",
                (TOO_OLD, queue_age)).rowcount
    return n


# ---------------------------------------------------------------- worker side

def claim_next(conn: sqlite3.Connection, worker: str = "") -> dict | None:
    """Take the oldest queued job and mark it running by this worker. Call inside `with conn:`."""
    return _q.one(conn, f"UPDATE ai_job SET status = 'running', started_at = {_NOW}, step = '시작', worker = ?"
                        " WHERE id = (SELECT id FROM ai_job WHERE status = 'queued' ORDER BY id LIMIT 1)"
                        " AND status = 'queued' RETURNING *", (worker,))


def set_step(conn: sqlite3.Connection, job_id: int, step: str) -> None:
    _q.run(conn, "UPDATE ai_job SET step = ? WHERE id = ? AND status = 'running'", (step, job_id))


def finish(conn: sqlite3.Connection, job_id: int, result_id: int | None = None) -> bool:
    """False if the job is no longer running (expired or failed meanwhile): the result is kept but not linked."""
    cur = _q.run(conn, f"UPDATE ai_job SET status = 'done', step = '완료', result_id = ?, finished_at = {_NOW}"
                       " WHERE id = ? AND status = 'running'", (result_id, job_id))
    return cur.rowcount == 1


def fail(conn: sqlite3.Connection, job_id: int, error: str) -> None:
    _q.run(conn, f"UPDATE ai_job SET status = 'failed', error = ?, finished_at = {_NOW}"
                 " WHERE id = ? AND status IN ('queued', 'running')", (error[:500], job_id))


def recover_interrupted(conn: sqlite3.Connection, max_age: int = HEARTBEAT_MAX_AGE) -> int:
    """At worker start: jobs left running by a worker that stopped will never finish. Mark them failed.
    Jobs of another worker that is still alive are left alone."""
    cur = _q.run(conn, f"UPDATE ai_job SET status = 'failed', error = ?, finished_at = {_NOW} WHERE status = 'running'"
                       " AND coalesce(worker, '') NOT IN (SELECT name FROM worker_heartbeat"
                       "   WHERE seen_at >= strftime('%Y-%m-%dT%H:%M:%S', 'now', ?))",
                 (INTERRUPTED, f"-{int(max_age)} seconds"))
    return cur.rowcount


def heartbeat(conn: sqlite3.Connection, name: str, info: dict | None = None) -> None:
    _q.run(conn, f"INSERT INTO worker_heartbeat(name, seen_at, info) VALUES (?, {_NOW}, ?)"
                 f" ON CONFLICT(name) DO UPDATE SET seen_at = {_NOW}, info = excluded.info",
           (name, json.dumps(info or {}, ensure_ascii=False)))


def stop_heartbeat(conn: sqlite3.Connection, name: str) -> None:
    _q.run(conn, "DELETE FROM worker_heartbeat WHERE name = ?", (name,))


def worker_alive(conn: sqlite3.Connection, max_age: int = HEARTBEAT_MAX_AGE) -> bool:
    row = _q.one(conn, "SELECT count(*) AS n FROM worker_heartbeat"
                       " WHERE seen_at >= strftime('%Y-%m-%dT%H:%M:%S', 'now', ?)", (f"-{int(max_age)} seconds",))
    return row["n"] > 0
