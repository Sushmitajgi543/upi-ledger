from app import queue, worker


def test_corrupt_image_is_dead_lettered_immediately(conn, tmp_path):
    path = tmp_path / "bad.png"
    path.write_bytes(b"not an image")
    cur = conn.execute(
        "INSERT INTO uploads (sha256, path, filename, created_at) VALUES ('x', ?, 'bad.png', 0)",
        (str(path),),
    )
    queue.enqueue(conn, cur.lastrowid)
    assert worker.run_once(conn)
    job = conn.execute("SELECT * FROM jobs").fetchone()
    assert (job["status"], job["attempts"]) == ("dead", 1)


def test_idle_queue(conn):
    assert not worker.run_once(conn)
