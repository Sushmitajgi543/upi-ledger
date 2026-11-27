import logging
import time

from app import db, ocr, pipeline, queue

log = logging.getLogger("worker")


def run_once(conn) -> bool:
    job = queue.claim(conn)
    if job is None:
        return False
    try:
        pipeline.process(conn, job)
        log.info("job %s done", job["id"])
    except pipeline.StaleLease:
        log.warning("job %s lease lost, result discarded", job["id"])
    except ocr.UnreadableImage as exc:
        queue.fail(conn, job, str(exc), permanent=True)
        log.error("job %s unreadable: %s", job["id"], exc)
    except Exception as exc:
        queue.fail(conn, job, f"{type(exc).__name__}: {exc}")
        log.exception("job %s failed on attempt %s", job["id"], job["attempts"])
    return True


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    db.init()
    conn = db.connect()
    log.info("worker started")
    try:
        while True:
            if not run_once(conn):
                time.sleep(1)
    except KeyboardInterrupt:
        log.info("worker stopped")


if __name__ == "__main__":
    main()
