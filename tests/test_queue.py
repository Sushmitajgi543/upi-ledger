from app import config, queue

LATER = 10**10


def status(conn):
    return conn.execute("SELECT status FROM jobs").fetchone()[0]


def test_job_is_claimed_once(conn, upload):
    queue.enqueue(conn, upload())
    assert queue.claim(conn) is not None
    assert queue.claim(conn) is None


def test_expired_lease_is_reclaimed_and_old_worker_rejected(conn, upload):
    queue.enqueue(conn, upload())
    first = queue.claim(conn)
    second = queue.claim(conn, now=LATER)
    assert second["attempts"] == 2
    assert not queue.complete(conn, first)
    assert queue.complete(conn, second)


def test_retries_then_dead_letters(conn, upload):
    queue.enqueue(conn, upload())
    for _ in range(config.MAX_ATTEMPTS):
        queue.fail(conn, queue.claim(conn, now=LATER), "boom")
    assert status(conn) == "dead"
    assert queue.retry(conn, 1)
    assert status(conn) == "queued"


def test_crashing_worker_cannot_loop_forever(conn, upload):
    queue.enqueue(conn, upload())
    for step in range(config.MAX_ATTEMPTS):
        queue.claim(conn, now=LATER + step * 1000)
    assert queue.claim(conn, now=LATER * 2) is None
    assert status(conn) == "dead"
