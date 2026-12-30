import hashlib
import io
from pathlib import Path
import pandas as pd
import plotly.express as px
import streamlit as st
from engine.classifier import TYPES, classify, confidence
from engine.memory import column_key, dump_rules, load_corrections, parse_rules, save_corrections
from engine.profiler import date_evidence, load, profile
from engine.scoring import score
from engine.validator import COUNTIES, OPERATORS, RELATIONS, WHEN_OPERATORS, rule_columns, rule_text, validate
from reports.pdf import pdf_report
from reports.generator import clean, csv_bytes, excel_bytes, report

st.set_page_config(page_title="DATATRACE", page_icon="🔎", layout="wide")
st.title("DATATRACE")
st.caption("Data quality and integrity analyzer. Upload any table; checks adapt to its columns.")

upload = st.sidebar.file_uploader("Upload CSV or Excel", type=["csv", "xlsx"])
use_sample = st.sidebar.toggle("Try the sample dataset", value=False)
if upload:
    name, data = upload.name, upload.getvalue()
elif use_sample:
    path = Path(__file__).parent / "samples" / "customers.csv"
    name, data = path.name, path.read_bytes()
else:
    st.info("Upload a file in the sidebar, or switch on the sample dataset.")
    st.stop()

try:
    sheet = 0
    if name.lower().endswith(".xlsx"):
        sheet = st.sidebar.selectbox("Sheet", pd.ExcelFile(io.BytesIO(data)).sheet_names)
    df = load(io.BytesIO(data), name, sheet)
except Exception as e:
    st.error(f"Could not read this file: {e}. Check that it is a valid CSV or .xlsx with a header row.")
    st.stop()
if df.empty:
    st.warning("This dataset has headers but no records.")
    st.stop()

key = hashlib.md5(data + str(sheet).encode()).hexdigest()
if st.session_state.get("key") != key:
    st.session_state.update(key=key, rules=[], orders={}, version=0)
rules = st.session_state.rules

data_tab, setup_tab, dash_tab, export_tab = st.tabs(["Data", "Fields and rules", "Dashboard", "Report"])

with data_tab:
    a, b = st.columns(2)
    a.metric("Records", f"{len(df):,}")
    b.metric("Columns", len(df.columns))
    st.dataframe(df.head(100), width="stretch")
    st.subheader("Column profile")
    st.dataframe(profile(df), width="stretch", hide_index=True)

with setup_tab:
    st.subheader("Field classification")
    st.write("Detected automatically. Change any that are wrong.")
    saved = load_corrections()
    auto = {c: classify(c, df[c]) for c in df.columns}
    rows = []
    for c in df.columns:
        fix = saved.get(column_key(c))
        fix = fix if fix in TYPES else None
        score_ = confidence(c, df[c], auto[c])
        level = "High" if score_ >= 85 else "Medium" if score_ >= 60 else "Low"
        rows.append({"Column": c, "Classification": fix or auto[c],
                     "Source": "Saved correction" if fix else "Detected",
                     "Confidence": "Set by you" if fix else f"{level} ({score_}%)",
                     "Sample values": ", ".join(df[c].dropna().astype(str).unique()[:3])})
    version = st.session_state.version
    edited = st.data_editor(pd.DataFrame(rows), key=f"types-{key}-{version}", hide_index=True,
                            disabled=["Column", "Source", "Confidence", "Sample values"],
                            column_config={"Classification": st.column_config.SelectboxColumn(options=TYPES, required=True)})
    types = dict(zip(edited.Column, edited.Classification))
    st.caption("Confidence is a rule-of-thumb score, not a probability. Saved corrections apply to columns with the same name.")
    left, right = st.columns(2)
    if left.button("Save corrections"):
        for c, kind in types.items():
            if kind != auto[c]:
                saved[column_key(c)] = kind
            else:
                saved.pop(column_key(c), None)
        try:
            save_corrections(saved)
            st.success("Corrections saved.")
        except OSError as e:
            st.error(f"Could not save corrections: {e}")
    if right.button("Forget saved corrections", disabled=not saved):
        save_corrections({})
        st.session_state.version += 1
        st.rerun()

    orders = {}
    date_columns = [c for c in df.columns if types[c] == "Date"]
    if date_columns:
        st.subheader("Date order")
    for c in date_columns:
        ambiguous, day_only, month_only = date_evidence(df[c])
        default = st.session_state.orders.get(c, not month_only > day_only)
        choice = st.selectbox(c, ["Day first (DD/MM/YYYY)", "Month first (MM/DD/YYYY)"],
                              index=0 if default else 1, key=f"order-{key}-{version}-{c}")
        orders[c] = choice.startswith("Day")
        if ambiguous.any():
            examples = ", ".join(df[c][ambiguous].astype(str).unique()[:3])
            st.warning(f"{c}: {int(ambiguous.sum())} value(s) can be read both ways, e.g. {examples}. Check the setting above.")
        if day_only and month_only:
            st.warning(f"{c} mixes day-first and month-first dates. Values that do not fit the setting are marked invalid.")

    st.subheader("Rule builder")
    with st.expander("How rules work"):
        st.markdown(r"""
A rule tests **one column** on every row and lists the rows that fail. It never changes your data.

1. Choose a column and a condition, then enter any value needed.
2. Optionally tick **Only when** to limit the rule to certain rows.
3. Check the preview and click **Add rule**.

| Condition | A row passes when |
|---|---|
| Not empty | It has a value |
| Equals / In list | It matches your value, or one of your comma-separated values |
| Between | The number is within both limits, limits included |
| Greater than / At most | The number is above the limit / is the limit or lower |
| Unique | No other row has the same value |
| Matches pattern | The whole value fits, e.g. `INV\d{3}` fits INV001 |
| Date on or before | The date is no later than your date or today |
| Compare with column | It is after, before, equal to or different from another column |

**Examples:** delivery_date must be on or after order_date. approval_ref not empty, only when amount greater than 100000.

Blank cells fail only **Not empty**. Unreadable dates or numbers fail. Comparisons skip rows where either side is blank.
Capitals are ignored except in patterns. Unique counts toward Uniqueness; other rules count toward Validity.
""")
    c1, c2 = st.columns(2)
    column = c1.selectbox("Column", df.columns)
    op = c2.selectbox("Condition", OPERATORS)
    a = b = ""
    if op == "Compare with column":
        c3, c4 = st.columns(2)
        a = c3.selectbox("Must be", list(RELATIONS), format_func=RELATIONS.get)
        b = c4.selectbox("Other column", [c for c in df.columns if c != column])
    elif op == "Between":
        c3, c4 = st.columns(2)
        a, b = c3.text_input("Minimum"), c4.text_input("Maximum")
    elif op == "In list" and st.checkbox("Use Kenya's 47 counties"):
        a = ",".join(COUNTIES)
    elif op == "Date on or before":
        a = st.text_input("Date (YYYY-MM-DD) or 'today'", "today")
    elif op not in ("Not empty", "Unique"):
        hint = {"In list": "Allowed values, comma-separated", "Matches pattern": r"Regular expression, e.g. C\d{3}"}
        a = st.text_input(hint.get(op, "Value"))
    rule = {"column": column, "op": op, "a": a, "b": b}
    needs_value = op not in ("Not empty", "Unique")
    ready = not needs_value or bool(a.strip() and (op not in ("Between", "Compare with column") or (b and b.strip())))
    if st.checkbox("Only when another column meets a condition"):
        w1, w2, w3 = st.columns(3)
        when_column = w1.selectbox("When column", df.columns)
        when_op = w2.selectbox("Condition is", WHEN_OPERATORS)
        when_value = "" if when_op == "Not empty" else w3.text_input("Condition value")
        rule.update(when_column=when_column, when_op=when_op, when_value=when_value)
        ready = ready and (when_op == "Not empty" or bool(when_value.strip()))
    st.write("Rule preview:", rule_text(rule))
    if st.button("Add rule", type="primary", disabled=not ready):
        rules.append(rule)
    for i, r in enumerate(list(rules)):
        left, right = st.columns([5, 1])
        left.write(rule_text(r))
        if right.button("Remove", key=f"rm-{i}"):
            rules.pop(i)
            st.rerun()

with setup_tab:
    st.subheader("Save or load rules")
    st.download_button("Save rules", dump_rules(rules, orders), "datatrace_rules.json", "application/json")
    rule_file = st.file_uploader("Rules file", type=["json"], key=f"rules-{key}")
    if st.button("Load rules", disabled=rule_file is None):
        try:
            loaded, loaded_orders = parse_rules(rule_file.getvalue(), OPERATORS)
        except ValueError as e:
            st.error(f"Could not load rules: {e}")
        else:
            rules.extend(r for r in loaded if r not in rules)
            st.session_state.orders.update(loaded_orders)
            st.session_state.version += 1
            st.rerun()
    missing = sorted({c for r in rules for c in rule_columns(r)} - set(df.columns))
    if missing:
        st.warning("Rules skipped because these columns are not in this file: " + ", ".join(missing))

issues, checks, errors = validate(df, types, rules, orders)
overall, scores = score(checks)
for message in errors:
    setup_tab.error(message)

with dash_tab:
    cols = st.columns(5)
    cols[0].metric("Quality score", f"{overall}%")
    for c, (dim, v) in zip(cols[1:], scores.items()):
        c.metric(dim, "n/a" if v is None else f"{v}%")
    if issues.empty:
        st.success("No issues found by the checks performed.")
    else:
        counts = issues.groupby(["Column", "Dimension"]).size().reset_index(name="Issues")
        colors = {"Completeness": "#1F5BFF", "Uniqueness": "#0B1F4D", "Validity": "#E5484D", "Consistency": "#F2A100"}
        st.plotly_chart(px.bar(counts, x="Issues", y="Column", color="Dimension", orientation="h",
                               color_discrete_map=colors, title="Issues by column"), width="stretch")
        kind = st.multiselect("Filter by issue", sorted(issues.Issue.unique()))
        shown = issues[issues.Issue.isin(kind)] if kind else issues
        st.subheader("Problem records")
        positions = sorted({int(r) - 2 for r in shown.Row.dropna()})[:100]
        if positions:
            view = df.iloc[positions].copy()
            view.index = [p + 2 for p in positions]
            marks = pd.DataFrame("", index=view.index, columns=view.columns)
            for row, col in zip(shown.Row, shown.Column):
                if pd.notna(row) and row in marks.index:
                    marks.loc[row, col if col in marks else list(marks)] = "background-color: #FFE1E1"
            if view.size <= 200_000:
                view = view.style.apply(lambda _: marks, axis=None)
            st.dataframe(view, width="stretch")
            st.caption("Up to 100 rows. Row numbers match the spreadsheet (header is row 1).")
        st.dataframe(shown[["Row", "Column", "Issue", "Value", "Explanation"]].head(1000),
                     width="stretch", hide_index=True)
    with st.expander("Checks performed"):
        st.dataframe(checks, width="stretch", hide_index=True)

with export_tab:
    drop = st.checkbox("Remove duplicate rows from the cleaned dataset", value=True)
    cleaned = clean(df, types, drop, orders)
    st.write(f"Cleaning standardises spacing, case, phone numbers and dates. Invalid values are kept for you "
             f"to review. Records: {len(df):,} → {len(cleaned):,}. Ambiguous dates follow each column's date setting.")
    stem = Path(name).stem
    st.subheader("PDF report")
    organisation = st.text_input("Organisation name")
    prepared_by = st.text_input("Prepared by")
    logo = st.file_uploader("Logo (optional)", type=["png", "jpg", "jpeg"])
    try:
        pdf = pdf_report(name, df, scores, overall, issues, checks, [rule_text(r) for r in rules],
                         organisation, prepared_by, logo.getvalue() if logo else None)
        st.download_button("Download quality report (PDF)", pdf, f"{Path(name).stem}_quality_report.pdf",
                           "application/pdf", type="primary")
    except Exception as e:
        st.error(f"Could not build the PDF: {e}. Try without the logo.")
    st.subheader("Data files")
    st.download_button("Download quality report (Excel)", report(name, df, types, overall, scores, issues, checks,
                       [rule_text(r) for r in rules]), f"{stem}_quality_report.xlsx", type="primary")
    st.download_button("Download cleaned data (CSV)", csv_bytes(cleaned), f"{stem}_cleaned.csv", "text/csv")
    st.download_button("Download cleaned data (Excel)", excel_bytes({"Cleaned": cleaned}), f"{stem}_cleaned.xlsx")
