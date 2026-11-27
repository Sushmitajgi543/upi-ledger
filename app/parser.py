import re
from dataclasses import dataclass
from datetime import datetime


@dataclass
class Fields:
    amount_paise: int | None = None
    merchant: str | None = None
    vpa: str | None = None
    utr: str | None = None
    paid_at: str | None = None
    direction: str = "debit"
    payment_status: str = "unknown"
    ambiguous_amount: bool = False
    missing_time: bool = False


NUMBER = r"(\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?|\d{1,7}(?:\.\d{1,2})?)"
# the OCR model has no rupee glyph: it reads it as "?", "R", a CJK character or nothing
AMOUNT_LINE = re.compile(rf"^(?:rs\.?|inr|r|[?₹¥￥一-鿿])?\s*{NUMBER}$", re.I)
VPA = re.compile(r"(?<![\w.\-])([\w.\-]{2,}@[a-z]{2,})(?![\w.])", re.I)
UTR_LABELLED = re.compile(
    r"(?:utr|upi\s*(?:ref|transaction)[a-z .]*?(?:id|no)?)\D{0,6}(\d{12})(?!\d)", re.I
)
UTR_BARE = re.compile(r"(?<!\d)(\d{12})(?!\d)")
DATE_TEXT = re.compile(
    r"(?<!\d)(\d{1,2})\s*(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[\s,]*(\d{4})",
    re.I,
)
DATE_NUMERIC = re.compile(r"(?<!\d)(\d{1,2})[/\-](\d{1,2})[/\-](20\d{2})")
TIME = re.compile(r"(?<!\d)(\d{1,2}):(\d{2})\s*([ap])\.?m", re.I)
PARTY = re.compile(
    r"^(?:paid\s*to|sent\s*to|received\s*from|to\b|from\b)\s*:?\s*(.*)$", re.I
)
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def to_paise(number: str) -> int:
    rupees, _, paise = number.replace(",", "").partition(".")
    return int(rupees) * 100 + int(paise.ljust(2, "0") or 0)


def _amount(lines: list[str]) -> tuple[int | None, bool]:
    found = []
    for line in lines:
        match = AMOUNT_LINE.match(line.strip())
        if match and to_paise(match[1]) > 0:
            found.append(to_paise(match[1]))
    unique = list(dict.fromkeys(found))
    return (unique[0] if unique else None), len(unique) > 1


def _date(text: str) -> str | None:
    try:
        if m := DATE_TEXT.search(text):
            day, month, year = int(m[1]), MONTHS.index(m[2].lower()) + 1, int(m[3])
        elif m := DATE_NUMERIC.search(text):
            day, month, year = int(m[1]), int(m[2]), int(m[3])
        else:
            return None
        hour = minute = 0
        # OCR can fuse date and time, so look right after the date first
        if t := TIME.search(text[m.end():]) or TIME.search(text):
            hour = int(t[1]) % 12 + (12 if t[3].lower() == "p" else 0)
            minute = int(t[2])
        return datetime(year, month, day, hour, minute).isoformat(timespec="minutes")
    except ValueError:
        return None


def _merchant(lines: list[str]) -> str | None:
    for i, line in enumerate(lines):
        if m := PARTY.match(line.strip()):
            name = m[1] or (lines[i + 1] if i + 1 < len(lines) else "")
            name = VPA.sub("", name).strip(" :-")
            if name:
                return name[:80]
    return None


def _payment_status(text: str) -> str:
    lowered = text.lower()
    # order matters: failed receipts also contain "paid to"
    for status, words in (
        ("failed", ("failed", "declined", "unsuccessful")),
        ("pending", ("pending", "processing")),
        ("success", ("success", "completed", "paid to", "received from")),
    ):
        if any(word in lowered for word in words):
            return status
    return "unknown"


def parse(lines: list[str]) -> Fields:
    text = "\n".join(lines)
    amount, ambiguous = _amount(lines)
    utr = UTR_LABELLED.search(text) or UTR_BARE.search(text)
    vpa = VPA.search(text)
    credit = re.search(r"received\s*from|credited\s*to", text, re.I)
    return Fields(
        amount_paise=amount,
        merchant=_merchant(lines),
        vpa=vpa[1].lower() if vpa else None,
        utr=utr[1] if utr else None,
        paid_at=_date(text),
        direction="credit" if credit else "debit",
        payment_status=_payment_status(text),
        ambiguous_amount=ambiguous,
        missing_time=not TIME.search(DATE_NUMERIC.sub(" ", text)),
    )
