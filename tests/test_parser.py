from app.ocr import group_rows
from app.parser import parse

RECEIPT = [
    "Payment Successful",
    "?1,240.50",
    "Paid to",
    "Sharma General Store",
    "sharma.store@okaxis",
    "UPI transaction ID",
    "431287650912",
    "27 Nov2026,10:42PM",
]


def test_parses_receipt():
    fields = parse(RECEIPT)
    assert fields.amount_paise == 124050
    assert fields.merchant == "Sharma General Store"
    assert fields.vpa == "sharma.store@okaxis"
    assert fields.utr == "431287650912"
    assert fields.paid_at == "2026-11-27T22:42"
    assert (fields.direction, fields.payment_status) == ("debit", "success")


def test_failed_payment_wins_over_success_words():
    assert parse(["Paid to X", "Transaction failed"]).payment_status == "failed"


def test_conflicting_amounts_are_flagged():
    assert parse(["?200", "500"]).ambiguous_amount


def test_credit_and_numeric_date():
    fields = parse(["Received from: Asha", "Rs. 90", "03/11/2026"])
    assert (fields.direction, fields.amount_paise, fields.merchant) == ("credit", 9000, "Asha")
    assert fields.paid_at == "2026-11-03T00:00"


def test_invalid_date_is_dropped():
    assert parse(["31/02/2026"]).paid_at is None


def test_boxes_on_same_row_are_joined():
    def box(x, y, text):
        return ([[x, y], [x + 50, y], [x + 50, y + 20], [x, y + 20]], text, 0.9)

    assert group_rows([box(200, 12, "431287650912"), box(0, 10, "UTR")]) == ["UTR 431287650912"]


def test_fused_ocr_text():
    fields = parse(["PaidtoAmazonPay", "天100", "06/11/202603:13PM"])
    assert (fields.merchant, fields.amount_paise) == ("AmazonPay", 10000)
    assert (fields.paid_at, fields.missing_time) == ("2026-11-06T15:13", False)
    assert parse(["R55,433"]).amount_paise == 5543300


def test_missing_time_is_flagged():
    assert parse(["03/11/2026"]).missing_time
