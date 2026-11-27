import re

from app import llm

CATEGORIES = [
    "Food", "Groceries", "Transport", "Utilities", "Shopping",
    "Health", "Entertainment", "Transfer", "Other",
]

KEYWORDS = {
    "Food": ("swiggy", "zomato", "restaurant", "cafe", "chai", "dhaba", "bakery"),
    "Groceries": ("general store", "kirana", "mart", "bigbasket", "blinkit", "zepto", "dairy"),
    "Transport": ("uber", "ola", "rapido", "metro", "irctc", "petrol", "fuel"),
    "Utilities": ("electricity", "recharge", "airtel", "jio", "broadband", "water board"),
    "Shopping": ("amazon", "flipkart", "myntra"),
    "Health": ("pharmacy", "medical", "chemist", "hospital", "clinic"),
    "Entertainment": ("netflix", "spotify", "bookmyshow", "cinema", "pvr"),
}


def merchant_key(merchant: str | None, vpa: str | None) -> str | None:
    if vpa:
        return vpa.lower()
    key = re.sub(r"[^a-z0-9]", "", (merchant or "").lower())
    return key or None


def categorize(conn, merchant: str | None, vpa: str | None) -> tuple[str, str]:
    key = merchant_key(merchant, vpa)
    if key is None:
        return "Other", "default"
    row = conn.execute(
        "SELECT category FROM merchant_memory WHERE merchant_key=?", (key,)
    ).fetchone()
    if row:
        return row[0], "memory"

    spaced = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", merchant or "")
    haystack = f"{spaced} {vpa or ''}".lower()
    squashed = re.sub(r"\s", "", haystack)
    for category, words in KEYWORDS.items():
        for word in words:
            # short words need boundaries so "ola" does not match "cola"
            if re.search(rf"\b{word}\b", haystack) or (len(word) > 5 and word.replace(" ", "") in squashed):
                return category, "rules"

    schema = {
        "type": "object",
        "properties": {"category": {"type": "string", "enum": CATEGORIES}},
        "required": ["category"],
    }
    try:
        answer = llm.ask(
            f"Pick the expense category for an Indian UPI payee. Payee: {merchant!r}, id: {vpa!r}. "
            "If it looks like a person's name, answer Transfer. If unsure, answer Other.",
            schema,
        )
    except llm.LLMUnavailable:
        return "Other", "default"
    category = answer.get("category")
    return (category, "llm") if category in CATEGORIES else ("Other", "default")
