from app import extract, llm
from app.parser import Fields


def test_llm_values_must_exist_in_text(monkeypatch):
    monkeypatch.setattr(llm, "ask", lambda *_: {"merchant": "Invented Ltd", "amount": "999"})
    fields = Fields()
    assert extract.fill_missing(fields, ["Chai Point", "Total 45"]) == []
    assert fields.merchant is None and fields.amount_paise is None


def test_partial_number_is_not_grounded(monkeypatch):
    monkeypatch.setattr(llm, "ask", lambda *_: {"merchant": "", "amount": "4"})
    assert extract.fill_missing(Fields(), ["Total 45"]) == []


def test_grounded_llm_values_are_accepted(monkeypatch):
    monkeypatch.setattr(llm, "ask", lambda *_: {"merchant": "Chai Point", "amount": "45"})
    fields = Fields()
    assert extract.fill_missing(fields, ["Chai Point", "Total 45"]) == ["merchant", "amount"]
    assert fields.amount_paise == 4500
