import json

import pytest

from app import llm, ocr, pipeline, queue
from app.categorize import categorize
from tests.test_parser import RECEIPT


@pytest.fixture
def run(conn, upload, monkeypatch):
    def offline(*_):
        raise llm.LLMUnavailable("offline")

    monkeypatch.setattr(llm, "ask", offline)

    def process(name, lines, confidence=0.98):
        monkeypatch.setattr(ocr, "read", lambda _: (lines, confidence))
        queue.enqueue(conn, upload(name))
        pipeline.process(conn, queue.claim(conn))
        return conn.execute("SELECT * FROM transactions ORDER BY id DESC").fetchone()

    return process


def test_clean_receipt_is_accepted_without_llm(run):
    row = run("a", RECEIPT)
    assert (row["status"], row["category"], row["category_source"]) == ("ok", "Groceries", "rules")


def test_same_utr_is_counted_once(run):
    first = run("a", RECEIPT)
    second = run("b", RECEIPT)
    assert (second["status"], second["duplicate_of"]) == ("duplicate", first["id"])


def test_failed_payment_does_not_block_the_retry(run):
    assert run("a", [*RECEIPT, "Failed"])["status"] == "rejected"
    assert run("b", RECEIPT)["status"] == "ok"


def test_llm_outage_degrades_to_review(run):
    row = run("a", ["Payment Successful", "?50"])
    assert row["status"] == "review"
    assert "llm_unavailable" in json.loads(row["reasons"])


def test_low_ocr_confidence_needs_review(run):
    assert run("a", RECEIPT, confidence=0.4)["status"] == "review"


def test_stale_worker_writes_nothing(conn, upload, monkeypatch):
    monkeypatch.setattr(ocr, "read", lambda _: (RECEIPT, 0.98))
    queue.enqueue(conn, upload())
    stale = queue.claim(conn)
    queue.claim(conn, now=10**10)
    with pytest.raises(pipeline.StaleLease):
        pipeline.process(conn, stale)
    assert conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 0


def test_fused_merchant_name_matches_rules(conn):
    assert categorize(conn, "ChaiPoint", None) == ("Food", "rules")
