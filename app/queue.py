import time
import uuid

from app import config
from app.db import transaction


def enqueue(conn, upload_id: int) -> int:
    cur = conn.execute(
        "INSERT INTO jobs (upload_id, available_at) VALUES (?, ?)",
        (upload_id, time.time()),
    )
    return cur.lastrowid


def claim(conn, now: float | None = None) -> dict | None:
    now = time.time() if now is None else now
    with transaction(conn):
        conn.execute(
            "UPDATE jobs SET status='dead', error='lease expired', lease_token=NULL "
            "WHERE status='running' AND lease_until < ? AND attempts >= ?",
            (now, config.MAX_ATTEMPTS),
        )
        row = conn.execute(
            "SELECT * FROM jobs WHERE (status='queued' AND available_at <= ?) "
            "OR (status='running' AND lease_until < ?) ORDER BY id LIMIT 1",
            (now, now),
        ).fetchone()
        if row is None:
            return None
        token = uuid.uuid4().hex
        conn.execute(
            "UPDATE jobs SET status='running', attempts=attempts+1, "
            "lease_until=?, lease_token=? WHERE id=?",
            (now + config.LEASE_SECONDS, token, row["id"]),
        )
    return {**dict(row), "attempts": row["attempts"] + 1, "lease_token": token}


def complete(conn, job: dict) -> bool:
    cur = conn.execute(
        "UPDATE jobs SET status='done', error=NULL, lease_token=NULL "
        "WHERE id=? AND lease_token=?",
        (job["id"], job["lease_token"]),
    )
    return cur.rowcount == 1


def fail(conn, job: dict, error: str, permanent: bool = False, now: float | None = None) -> None:
    now = time.time() if now is None else now
    dead = permanent or job["attempts"] >= config.MAX_ATTEMPTS
    delay = config.RETRY_BASE_SECONDS * 2 ** (job["attempts"] - 1)
    conn.execute(
        "UPDATE jobs SET status=?, error=?, available_at=?, lease_token=NULL "
        "WHERE id=? AND lease_token=?",
        ("dead" if dead else "queued", error[:500], now + delay, job["id"], job["lease_token"]),
    )


def retry(conn, job_id: int) -> bool:
    cur = conn.execute(
        "UPDATE jobs SET status='queued', attempts=0, error=NULL, available_at=? "
        "WHERE id=? AND status='dead'",
        (time.time(), job_id),
    )
    return cur.rowcount == 1
