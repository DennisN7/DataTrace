"""Guess what each column means from its name AND its values."""
import re
from .profiler import date_ratio, to_number

TYPES = ["Identifier", "Email", "Phone", "Date", "Currency", "Numeric", "Geographic", "Category", "Text"]
EMAIL_RE = r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$"
PHONE_RE = r"^(\+?254|0)[17]\d{8}$|^\+\d{9,15}$"


def phone_key(s):
    return s.astype(str).str.replace(r"[\s\-().]", "", regex=True)


def classify(name, series):
    v = series.dropna().astype(str).str.strip()
    words = set(re.sub(r"([a-z])([A-Z])", r"\1 \2", name).lower().replace("_", " ").replace("-", " ").split())
    has = lambda *k: bool(words & set(k))
    ratio = lambda mask: float(mask.mean()) if len(v) else 0.0

    if has("email", "mail") or ratio(v.str.contains("@")) > 0.6:
        return "Email"
    if has("phone", "mobile", "tel", "telephone", "msisdn") or ratio(phone_key(v).str.match(PHONE_RE)) > 0.7:
        return "Phone"
    if has("date", "dob") or date_ratio(v) > 0.7:
        return "Date"
    if has("id", "no", "number", "code", "ref", "reference"):
        return "Identifier"
    numeric = ratio(to_number(v).notna())
    if has("amount", "price", "salary", "cost", "total", "balance", "fee", "value", "paid") and (numeric > 0.5 or not len(v)):
        return "Currency"
    if has("county", "constituency", "ward", "city", "town", "country", "region"):
        return "Geographic"
    if numeric > 0.8:
        return "Numeric"
    if ratio(v.str.match(r"^[A-Za-z]{1,5}[-/]?\d{2,}$")) > 0.9 and v.nunique() > 0.9 * len(v):
        return "Identifier"
    if has("department", "status", "type", "category", "gender") or (len(v) and v.str.lower().nunique() <= min(20, len(v) / 2)):
        return "Category"
    return "Text"


HINTS = {"Email": "email mail", "Phone": "phone mobile tel telephone msisdn", "Date": "date dob",
         "Identifier": "id no number code ref reference", "Currency": "amount price salary cost total balance fee value paid",
         "Geographic": "county constituency ward city town country region",
         "Category": "department status type category gender"}


def confidence(name, series, kind):
    """Heuristic 0-100 score (not a probability): value fit, raised when the name agrees."""
    v = series.dropna().astype(str).str.strip()
    if v.empty:
        return 0
    words = set(re.sub(r"([a-z])([A-Z])", r"\1 \2", name).lower().replace("_", " ").replace("-", " ").split())
    named = bool(words & set(HINTS.get(kind, "").split()))
    if kind == "Email":
        fit = v.str.match(EMAIL_RE).mean()
    elif kind == "Phone":
        fit = phone_key(v).str.match(PHONE_RE).mean()
    elif kind == "Date":
        fit = date_ratio(v)
    elif kind in ("Numeric", "Currency"):
        fit = to_number(v).notna().mean()
    elif kind == "Identifier":
        fit = v.nunique() / len(v)
    elif kind == "Category":
        fit = 1 - v.str.lower().nunique() / len(v)
    else:
        fit = 0.5
    return int(round(100 * (0.4 + 0.6 * fit if named else 0.9 * fit)))
