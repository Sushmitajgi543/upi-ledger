import sqlite3
from contextlib import contextmanager

from app import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS uploads (
    id INTEGER PRIMARY KEY,
    sha256 TEXT NOT NULL UNIQUE,
    path TEXT NOT NULL,
    filename TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY,
    upload_id INTEGER NOT NULL UNIQUE REFERENCES uploads(id),
    status TEXT NOT NULL DEFAULT 'queued',
    attempts INTEGER NOT NULL DEFAULT 0,
    available_at REAL NOT NULL,
    lease_until REAL,
    lease_token TEXT,
    error TEXT
);
CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY,
    upload_id INTEGER NOT NULL UNIQUE REFERENCES uploads(id),
    amount_paise INTEGER,
    merchant TEXT,
    vpa TEXT,
    utr TEXT,
    paid_at TEXT,
    direction TEXT NOT NULL,
    payment_status TEXT NOT NULL,
    category TEXT NOT NULL,
    category_source TEXT NOT NULL,
    status TEXT NOT NULL,
    reasons TEXT NOT NULL,
    duplicate_of INTEGER REFERENCES transactions(id),
    raw_text TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_active_utr ON transactions(utr)
    WHERE utr IS NOT NULL AND status IN ('ok', 'review');
CREATE TABLE IF NOT EXISTS merchant_memory (
    merchant_key TEXT PRIMARY KEY,
    category TEXT NOT NULL
);
"""


def connect() -> sqlite3.Connection:
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(
        config.DB_PATH, timeout=10, isolation_level=None, check_same_thread=False
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init() -> None:
    conn = connect()
    conn.executescript(SCHEMA)
    conn.close()


@contextmanager
def transaction(conn: sqlite3.Connection):
    # IMMEDIATE takes the write lock up front, so read-then-write is race free
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")
