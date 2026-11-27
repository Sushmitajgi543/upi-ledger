import json

from app import extract, llm, ocr, queue
from app.categorize import categorize
from app.db import transaction
from app.parser import parse
from app.validate import validate


class StaleLease(Exception):
    pass


def process(conn, job: dict) -> None:
    upload = conn.execute("SELECT * FROM uploads WHERE id=?", (job["upload_id"],)).fetchone()
    lines, confidence = ocr.read(upload["path"])
    fields = parse(lines)

    llm_filled, llm_down = [], False
    try:
        llm_filled = extract.fill_missing(fields, lines)
    except llm.LLMUnavailable:
        llm_down = True

    category, source = categorize(conn, fields.merchant, fields.vpa)
    status, reasons = validate(fields, confidence, llm_filled)
    if llm_down and status == "review":
        reasons.append("llm_unavailable")

    # the result and the job state commit together, or not at all
    with transaction(conn):
        if not queue.complete(conn, job):
            raise StaleLease(job["id"])
        status, reasons, duplicate_of = _deduplicate(conn, fields, status, reasons)
        conn.execute(
            "INSERT INTO transactions (upload_id, amount_paise, merchant, vpa, utr, paid_at, "
            "direction, payment_status, category, category_source, status, reasons, "
            "duplicate_of, raw_text) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                upload["id"], fields.amount_paise, fields.merchant, fields.vpa, fields.utr,
                fields.paid_at, fields.direction, fields.payment_status, category, source,
                status, json.dumps(reasons), duplicate_of, "\n".join(lines),
            ),
        )


def _deduplicate(conn, fields, status, reasons):
    if status == "rejected":
        return status, reasons, None
    if fields.utr:
        row = conn.execute(
            "SELECT id FROM transactions WHERE utr=? AND status IN ('ok','review')", (fields.utr,)
        ).fetchone()
        if row:
            return "duplicate", [*reasons, "same_utr"], row[0]
    else:
        # without a UTR a match is only a hint, so a human decides
        row = conn.execute(
            "SELECT id FROM transactions WHERE amount_paise=? AND merchant=? AND paid_at=? "
            "AND status IN ('ok','review')",
            (fields.amount_paise, fields.merchant, fields.paid_at),
        ).fetchone()
        if row:
            return "review", [*reasons, "possible_duplicate"], row[0]
    return status, reasons, None
