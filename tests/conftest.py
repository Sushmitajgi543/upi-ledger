import pytest

from app import config, db


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(config, "UPLOAD_DIR", tmp_path / "uploads")
    db.init()
    connection = db.connect()
    yield connection
    connection.close()


@pytest.fixture
def upload(conn):
    def make(name="a"):
        cur = conn.execute(
            "INSERT INTO uploads (sha256, path, filename, created_at) VALUES (?, ?, ?, 0)",
            (name, name, name),
        )
        return cur.lastrowid

    return make
