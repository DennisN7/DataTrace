"""Schema-independent loading and profiling."""
import re
import pandas as pd

MISSING = {"", "-", "—", "–", "na", "n/a", "nan", "null", "none", "nil"}
DATE_RE = re.compile(r"^\s*(\d{4}[-/]\d{1,2}[-/]\d{1,2}([ T].*)?|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}"
                     r"|\d{1,2}[ -][A-Za-z]{3,9}[ -]\d{2,4}|[A-Za-z]{3,9} \d{1,2},? \d{4})\s*$")


def load(file, name, sheet=0):
    """Read everything as text so leading zeros and raw formatting survive."""
    opts = dict(dtype=str, keep_default_na=False)
    if name.lower().endswith(".csv"):
        try:
            df = pd.read_csv(file, encoding="utf-8-sig", **opts)
        except UnicodeDecodeError:
            file.seek(0)
            df = pd.read_csv(file, encoding="latin-1", **opts)
    else:
        df = pd.read_excel(file, sheet_name=sheet, **opts)
    df.columns = [str(c) for c in df.columns]
    df = df.reset_index(drop=True).astype(object)
    return df.mask(df.apply(lambda s: s.astype(str).str.strip().str.lower().isin(MISSING)))


def to_number(s):
    cleaned = s.astype("string").str.replace(r"(?i)kes|ksh\.?|usd|[$€£,\s]", "", regex=True)
    return pd.to_numeric(cleaned, errors="coerce").astype(float)


NUMERIC_DATE = re.compile(r"^\s*(\d{1,2})[-/.](\d{1,2})[-/.](\d{2}|\d{4})\s*$")


def to_date(s, dayfirst=True):
    """Parse dates. dayfirst only affects numeric dates such as 03/04/2024."""
    def parse(v):
        if not isinstance(v, str) or not DATE_RE.match(v):
            return pd.NaT
        m = NUMERIC_DATE.match(v)
        if m:
            x, y, year = int(m[1]), int(m[2]), int(m[3])
            if len(m[3]) == 2:
                year += 2000 if year < 70 else 1900
            day, month = (x, y) if dayfirst else (y, x)
            try:
                return pd.Timestamp(year=year, month=month, day=day)
            except ValueError:
                return pd.NaT
        d = pd.to_datetime(v.strip(), errors="coerce")
        return d.tz_localize(None) if pd.notna(d) and d.tzinfo else d
    return pd.to_datetime(s.map(parse), errors="coerce")


def date_ratio(v):
    return max(to_date(v, True).notna().mean(), to_date(v, False).notna().mean()) if len(v) else 0.0


def date_evidence(s):
    """(mask of ambiguous values, count only valid day-first, count only valid month-first)."""
    parts = s.astype("string").str.extract(NUMERIC_DATE.pattern)
    x, y = (pd.to_numeric(parts[i], errors="coerce") for i in (0, 1))
    ambiguous = (x.between(1, 12) & y.between(1, 12) & (x != y)).fillna(False).astype(bool)
    return ambiguous, int(((x > 12) & (y <= 12)).sum()), int(((y > 12) & (x <= 12)).sum())


def profile(df):
    rows = []
    for col in df.columns:
        v = df[col].dropna()
        if v.empty:
            kind = "Empty"
        elif to_number(v).notna().mean() > 0.8 and not v.astype(str).str.match(r"\s*(\+|0\d)").mean() > 0.5:
            kind = "Numeric"
        elif date_ratio(v) > 0.7:
            kind = "Date"
        else:
            kind = "Text"
        patterns = v.astype(str).str.replace(r"[A-Za-z]", "A", regex=True).str.replace(r"\d", "9", regex=True)
        rows.append({"Column": col, "Data type": kind, "Missing": int(df[col].isna().sum()),
                     "Unique": int(v.nunique()),
                     "Common pattern": patterns.mode().iat[0] if len(v) else ""})
    return pd.DataFrame(rows)
