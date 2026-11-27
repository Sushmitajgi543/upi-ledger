from datetime import datetime, timedelta

from app import config
from app.parser import Fields


def validate(
    fields: Fields, ocr_confidence: float, llm_filled: list[str], now: datetime | None = None
) -> tuple[str, list[str]]:
    now = now or datetime.now()
    if fields.payment_status == "failed":
        return "rejected", ["payment_failed"]

    checks = {
        "missing_amount": fields.amount_paise is None,
        "missing_merchant": not fields.merchant,
        "missing_utr": not fields.utr,
        "missing_date": not fields.paid_at,
        "missing_time": bool(fields.paid_at) and fields.missing_time,
        "future_date": bool(fields.paid_at)
        and datetime.fromisoformat(fields.paid_at) > now + timedelta(days=1),
        "ambiguous_amount": fields.ambiguous_amount,
        "large_amount": (fields.amount_paise or 0) > config.REVIEW_AMOUNT_PAISE,
        "payment_not_confirmed": fields.payment_status != "success",
        "low_ocr_confidence": ocr_confidence < config.MIN_OCR_CONFIDENCE,
        "amount_from_llm": "amount" in llm_filled,
    }
    reasons = [name for name, failed in checks.items() if failed]
    return ("review" if reasons else "ok"), reasons
