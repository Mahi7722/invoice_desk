"""Small helpers for money, dates, names and comparing pieces of text."""
import math
import re
from datetime import date, datetime
from difflib import SequenceMatcher

COMPANY_WORDS = {"pvt", "ltd", "private", "limited", "llp", "inc", "co", "company", "corp", "the", "and", "india"}
FILLER = {"the", "a", "of", "for", "per", "with", "to", "and", "in", "x", "col", "nos", "no", "on"}


def inr(amount):
    """201300 -> ₹2,01,300 (Indian digit grouping, paise only when there are some)."""
    if amount is None:
        return "not given"
    sign = "-" if amount < 0 else ""
    amount = round(abs(float(amount)), 2)
    whole, paise = f"{amount:.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    text = ",".join(groups + [tail])
    return f"{sign}₹{text}" + (f".{paise}" if paise != "00" else "")


def number(value):
    """12.0 -> '12', 1234.5 -> '1,234.5'."""
    value = float(value)
    return f"{int(value):,}" if value == int(value) else f"{value:,.2f}".rstrip("0")


def to_float(value):
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if math.isfinite(value) else None
    cleaned = re.sub(r"[^0-9.\-]", "", str(value))
    try:
        return float(cleaned)
    except ValueError:
        return None


def to_date(value):
    if not value:
        return None
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(text[:20], fmt).date()
        except ValueError:
            continue
    return None


def nice_date(value):
    d = value if isinstance(value, date) else to_date(value)
    return f"{d.day} {d.strftime('%b %Y')}" if d else "no date"


def squash(value):
    """Keep only letters and digits: 'LFS-1062/A' -> 'LFS1062A'."""
    return re.sub(r"[^A-Z0-9]", "", str(value or "").upper())


def digits(value):
    return re.sub(r"\D", "", str(value or ""))


def last4(value):
    d = digits(value)
    return f"ending {d[-4:]}" if len(d) >= 4 else "not given"


def _company_key(name):
    words = re.findall(r"[a-z0-9]+", str(name or "").lower())
    return " ".join(w for w in words if w not in COMPANY_WORDS)


def name_match(a, b):
    """How alike two company names are, from 0 to 1, ignoring Pvt, Ltd and so on."""
    a, b = _company_key(a), _company_key(b)
    return SequenceMatcher(None, a, b).ratio() if a and b else 0.0


def _stem(word):
    for ending in ("ing", "ed", "es", "s"):
        if len(word) > len(ending) + 3 and word.endswith(ending):
            return word[: -len(ending)]
    return word


def words_of(text):
    return {_stem(w) for w in re.findall(r"[a-z0-9]+", str(text or "").lower()) if w not in FILLER and len(w) > 1}


def item_match(a, b):
    """How well two item descriptions agree, from 0 to 1. Words may be in any order."""
    wa, wb = words_of(a), words_of(b)
    if not wa or not wb:
        return 0.0
    hits = 0.0
    small, big = (wa, wb) if len(wa) <= len(wb) else (wb, wa)
    for w in small:
        hits += max((1.0 if w == other else SequenceMatcher(None, w, other).ratio() if min(len(w), len(other)) > 3 else 0.0) for other in big)
    return round(hits / len(small), 3)


def close_numbers(a, b):
    """True when two invoice numbers look like the same number with a small change."""
    a, b = squash(a), squash(b)
    if not a or not b or a == b:
        return False
    if len(min(a, b, key=len)) >= 5 and (a.startswith(b) or b.startswith(a)):
        return True
    swap = str.maketrans("OILSB", "01158")
    if a.translate(swap) == b.translate(swap):
        return True
    return digits(a) == digits(b) and len(digits(a)) >= 4
