"""Cleaned dataset and downloadable reports."""
import io
import re
import pandas as pd
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from engine.classifier import PHONE_RE, phone_key
from engine.profiler import to_date


def clean(df, types, drop_duplicates=True, orders=None):
    """Safe fixes only: never invents values or deletes invalid ones."""
    out = df.copy()
    for col in out.columns:
        kind = types[col]
        s = out[col].astype("string").str.strip().str.replace(r"\s+", " ", regex=True)
        if kind == "Email":
            s = s.str.lower()
        elif kind in ("Category", "Geographic"):
            common = s.dropna().groupby(s.str.lower()).agg(lambda g: g.mode().iat[0])
            s = s.str.lower().map(common)
        elif kind == "Phone":
            key = phone_key(s).where(s.notna())
            ok = key.str.match(PHONE_RE, na=False)
            s = s.mask(ok, key.str.replace(r"^(0|254)(?=[17]\d{8}$)", "+254", regex=True))
        elif kind == "Date":
            d = to_date(s, (orders or {}).get(col, True))
            s = s.mask(d.notna(), d.dt.strftime("%Y-%m-%d"))
        out[col] = s.astype(object)
    return out.drop_duplicates().reset_index(drop=True) if drop_duplicates else out


def csv_bytes(df):
    # Stop spreadsheet apps from running cell text as formulas.
    safe = df.apply(lambda s: s.map(lambda v: "'" + v if isinstance(v, str) and re.match(r"[=@\t\r]|[+-](?!\d)", v) else v))
    return safe.to_csv(index=False).encode("utf-8-sig")


def excel_bytes(sheets):
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        for name, df in sheets.items():
            df = df.apply(lambda s: s.map(lambda v: ILLEGAL_CHARACTERS_RE.sub("", v) if isinstance(v, str) else v))
            df.to_excel(writer, sheet_name=name, index=False)
            ws = writer.sheets[name]
            for row in ws.iter_rows():
                for cell in row:
                    if isinstance(cell.value, str):
                        cell.data_type = "s"
                    cell.alignment = Alignment(vertical="top", wrap_text=True)
            for cell in ws[1]:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor="0B1F4D")
                ws.column_dimensions[cell.column_letter].width = 26
            ws.freeze_panes = "A2"
    return buf.getvalue()


def report(filename, df, types, overall, scores, issues, checks, rules):
    summary = [("Dataset", filename), ("Generated", f"{pd.Timestamp.now():%Y-%m-%d %H:%M}"),
               ("Records", len(df)), ("Columns", len(df.columns)), ("Overall score", overall)]
    summary += [(d, "Not applicable" if v is None else v) for d, v in scores.items()]
    summary += [("Issues found", len(issues)), ("Custom rules", "\n".join(rules) or "None"),
                ("Method", "Dimension score = passed / evaluated. Overall = mean of applicable dimensions. "
                           "Unusual values are flagged but not scored.")]
    recs = (issues.groupby(["Column", "Issue", "Explanation", "Recommendation"]).size()
            .reset_index(name="Occurrences").sort_values("Occurrences", ascending=False))
    fields = pd.DataFrame({"Column": list(types), "Classification": list(types.values())})
    return excel_bytes({"Summary": pd.DataFrame(summary, columns=["Measure", "Value"]),
                        "Recommendations": recs, "Issues": issues, "Checks performed": checks, "Fields": fields})
