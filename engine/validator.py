"""Universal, semantic and custom-rule checks."""
import re
import numpy as np
import pandas as pd
from .classifier import EMAIL_RE, PHONE_RE, phone_key
from .profiler import date_evidence, to_date, to_number

COUNTIES = """Mombasa,Kwale,Kilifi,Tana River,Lamu,Taita-Taveta,Garissa,Wajir,Mandera,Marsabit,Isiolo,Meru,
Tharaka-Nithi,Embu,Kitui,Machakos,Makueni,Nyandarua,Nyeri,Kirinyaga,Murang'a,Kiambu,Turkana,West Pokot,
Samburu,Trans Nzoia,Uasin Gishu,Elgeyo-Marakwet,Nandi,Baringo,Laikipia,Nakuru,Narok,Kajiado,Kericho,Bomet,
Kakamega,Vihiga,Bungoma,Busia,Siaya,Kisumu,Homa Bay,Migori,Kisii,Nyamira,Nairobi""".replace("\n", "").split(",")

OPERATORS = ["Not empty", "Equals", "Between", "Greater than", "At most", "Unique", "In list",
             "Matches pattern", "Date on or before"]

ADVICE = {
    "Missing value": "Fill from the source system, or make the field mandatory at data entry.",
    "Empty column": "Remove the column or start capturing it.",
    "Duplicate record": "Confirm the repeat is not legitimate, then keep one copy.",
    "Duplicate identifier": "Assign each record its own ID and enforce uniqueness.",
    "Invalid email": "Verify the address with its owner; validate the format on entry.",
    "Invalid phone": "Use 07XXXXXXXX, 01XXXXXXXX or +254 format.",
    "Invalid date": "Re-enter as YYYY-MM-DD.",
    "Future date": "Confirm the date; block future dates where they are impossible.",
    "Non-numeric value": "Store numbers only, without notes or text.",
    "Negative amount": "Confirm whether this is a credit or reversal, or an entry error.",
    "Unusual value": "Review against source documents; it may be correct.",
    "Inconsistent format": "Standardise spelling, case, spacing and layout; use drop-down lists.",
    "Custom rule": "Correct the record to satisfy your business rule, or revise the rule.",
}


def rule_text(r):
    op, a, b = r["op"], r.get("a", ""), r.get("b", "")
    tail = {"Between": f"{a} and {b}", "Not empty": "", "Unique": ""}.get(op, a)
    if op == "In list" and len(str(a)) > 60:
        tail = str(a)[:60] + "…"
    return f"{r['column']}: {op.lower()} {tail}".strip()


def rule_failures(s, r, dayfirst=True):
    """Boolean mask of rows breaking a rule. Blanks only fail 'Not empty'."""
    op, a, b = r["op"], str(r.get("a", "")).strip(), str(r.get("b", "")).strip()
    text, present = s.astype(str).str.strip(), s.notna()
    number = lambda x: to_number(pd.Series([x])).iat[0]
    if op == "Not empty":
        return ~present
    if op == "Unique":
        return present & text.str.lower().duplicated(keep=False)
    if op == "Equals":
        bad = text.str.lower() != a.lower()
    elif op == "In list":
        bad = ~text.str.lower().isin({x.strip().lower() for x in a.split(",")})
    elif op == "Matches pattern":
        bad = ~text.str.fullmatch(a)
    elif op == "Date on or before":
        d = to_date(s, dayfirst)
        limit = pd.Timestamp.today() if a.lower() == "today" else to_date(pd.Series([a])).iat[0]
        if pd.isna(limit):
            raise ValueError("enter 'today' or a date as YYYY-MM-DD")
        bad = d.isna() | (d.dt.normalize() > limit.normalize())
    else:
        n, x = to_number(s), number(a)
        y = number(b) if op == "Between" else x
        if pd.isna(x) or pd.isna(y):
            raise ValueError("enter numeric limits")
        ok = n.between(x, y) if op == "Between" else (n > x if op == "Greater than" else n <= x)
        bad = ~ok
    return present & bad


def validate(df, types, rules=(), orders=None):
    orders = orders or {}
    issues, checks, errors = [], [], []

    def add(mask, col, check, dim, why, evaluated, scored=True, advice=None):
        mask = mask.fillna(False).astype(bool)
        if scored and evaluated:
            checks.append({"Check": check, "Column": col, "Dimension": dim,
                           "Evaluated": int(evaluated), "Failed": int(mask.sum())})
        for i in np.flatnonzero(mask.to_numpy()):
            value = "" if col == "(row)" or pd.isna(df[col].iat[i]) else str(df[col].iat[i])
            issues.append({"Row": int(i) + 2, "Column": col, "Issue": check, "Dimension": dim,
                           "Value": value, "Explanation": why,
                           "Recommendation": advice or ADVICE.get(check, ADVICE["Custom rule"])})

    n = len(df)
    norm = df.apply(lambda s: s.astype("string").str.strip().str.lower())
    add(norm.duplicated(), "(row)", "Duplicate record", "Uniqueness", "Repeats an earlier row.", n)

    for col in df.columns:
        s, kind = df[col], types[col]
        present, filled = s.notna(), int(s.notna().sum())
        text = s.astype("string")
        add(~present, col, "Missing value", "Completeness", "No value recorded.", n)
        if not filled:
            issues.append({"Row": None, "Column": col, "Issue": "Empty column", "Dimension": "Completeness",
                           "Value": "", "Explanation": "No values at all.", "Recommendation": ADVICE["Empty column"]})
            continue
        if kind == "Identifier":
            add(present & norm[col].duplicated(keep=False), col, "Duplicate identifier", "Uniqueness",
                "The same ID appears on more than one row.", filled)
        elif kind == "Email":
            add(present & ~text.str.strip().str.match(EMAIL_RE), col, "Invalid email", "Validity",
                "Not a valid email address format.", filled)
        elif kind == "Phone":
            add(present & ~phone_key(s).str.match(PHONE_RE), col, "Invalid phone", "Validity",
                "Not a recognised Kenyan or international number.", filled)
        elif kind == "Date":
            d = to_date(s, orders.get(col, True))
            add(date_evidence(s)[0], col, "Ambiguous date", "Validity",
                "Day and month could be swapped. Read using the column's date setting; not scored.", 0,
                scored=False, advice="Confirm with the source and store as YYYY-MM-DD.")
            add(present & d.isna(), col, "Invalid date", "Validity", "Cannot be read as a real date.", filled)
            if not re.search(r"(?i)due|expiry|expire|end|delivery|renewal", col):
                add(d > pd.Timestamp.today(), col, "Future date", "Validity", "Date is after today.", d.notna().sum())
        elif kind in ("Numeric", "Currency"):
            x = to_number(s)
            add(present & x.isna(), col, "Non-numeric value", "Validity", "Expected a number.", filled)
            if kind == "Currency":
                add(x < 0, col, "Negative amount", "Validity", "Amount is below zero.", x.notna().sum())
            q1, q3 = x.quantile(0.25), x.quantile(0.75)
            if x.notna().sum() >= 8 and q3 > q1:
                add((x < q1 - 3 * (q3 - q1)) | (x > q3 + 3 * (q3 - q1)), col, "Unusual value", "Validity",
                    "Far outside the typical range (3×IQR). Flagged for review, not scored.", 0, scored=False)

        # Consistency: spacing, case variants and mixed layouts
        bad = present & (text != text.str.strip().str.replace(r"\s+", " ", regex=True))
        if kind in ("Category", "Geographic", "Text", "Email"):
            key = text.str.strip().str.replace(r"\s+", " ", regex=True)
            common = key.dropna().groupby(key.str.lower()).agg(lambda g: g.mode().iat[0])
            bad |= present & (key != key.str.lower().map(common))
        if kind in ("Date", "Phone"):
            shape = text.str.strip().str.replace(r"\d", "9", regex=True)
            if kind == "Phone":
                shape = text.str.strip().str.extract(r"^(\+254|254|0|\+)", expand=False)
            if shape.notna().any():
                bad |= shape.notna() & (shape != shape.mode().iat[0])
        add(bad, col, "Inconsistent format", "Consistency",
            "Spacing, case or layout differs from the rest of the column.", filled)

    for r in rules:
        col = r["column"]
        if col not in df:
            continue
        try:
            mask = rule_failures(df[col], r, orders.get(col, True))
        except (ValueError, re.error) as e:
            errors.append(f"Skipped '{rule_text(r)}': {e}")
            continue
        evaluated = n if r["op"] == "Not empty" else df[col].notna().sum()
        add(mask, col, "Rule: " + rule_text(r), "Uniqueness" if r["op"] == "Unique" else "Validity",
            "Breaks a custom business rule.", evaluated)

    cols = ["Row", "Column", "Issue", "Dimension", "Value", "Explanation", "Recommendation"]
    table = pd.DataFrame(issues, columns=cols)
    table["Row"] = table["Row"].astype("Int64")
    return table, pd.DataFrame(checks, columns=["Check", "Column", "Dimension", "Evaluated", "Failed"]), errors
