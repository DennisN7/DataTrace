"""Branded PDF quality report."""
import io
from xml.sax.saxutils import escape
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.utils import ImageReader
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

NAVY = colors.HexColor("#0B1F4D")
MAX_ISSUES = 500


def pdf_report(filename, df, scores, overall, issues, checks, rules, organisation="", prepared_by="", logo=None):
    st = getSampleStyleSheet()
    small = st["BodyText"].clone("small", fontSize=8, leading=10)
    head = small.clone("head", textColor=colors.white, fontName="Helvetica-Bold")

    def para(v, style=small):
        return Paragraph(escape(str(v)[:300]), style)

    def table(header, rows, widths):
        data = [[para(h, head) for h in header]] + [[para(v) for v in r] for r in rows]
        t = Table(data, colWidths=[w * 515 for w in widths], repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), NAVY), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                               ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#C9D3EA"))]))
        return t

    story = []
    if logo:
        w, h = ImageReader(io.BytesIO(logo)).getSize()
        scale = min(140 / w, 60 / h)
        story.append(Image(io.BytesIO(logo), width=w * scale, height=h * scale, hAlign="LEFT"))
    story.append(para(organisation or "Data Quality Report", st["Title"]))
    if organisation:
        story.append(para("Data Quality Report", st["Heading2"]))
    meta = f"Dataset: {filename} | Records: {len(df)} | Columns: {len(df.columns)} | {pd.Timestamp.now():%d %B %Y}"
    story.append(para(meta))
    if prepared_by:
        story.append(para(f"Prepared by: {prepared_by}"))

    def section(title, header, rows, widths, empty):
        story.extend([Spacer(1, 10), para(title, st["Heading2"])])
        story.append(table(header, rows, widths) if rows else para(empty))

    section("Quality scores", ["Measure", "Score"],
            [["Overall", "n/a" if overall is None else f"{overall}%"]]
            + [[d, "n/a" if v is None else f"{v}%"] for d, v in scores.items()], [0.7, 0.3], "")
    groups = issues.groupby(["Column", "Issue", "Recommendation"]).size().sort_values(ascending=False)
    section("Findings and recommendations", ["Column", "Issue", "Count", "Recommendation"],
            [[c, i, n, r] for (c, i, r), n in groups.items()], [0.18, 0.27, 0.08, 0.47], "No issues found.")
    section("Custom rules applied", ["Rule"], [[r] for r in rules], [1], "None.")
    section("Checks performed", ["Check", "Column", "Evaluated", "Failed"],
            checks[["Check", "Column", "Evaluated", "Failed"]].values.tolist(), [0.46, 0.28, 0.13, 0.13], "None.")
    section("Problem records", ["Row", "Column", "Issue", "Value"],
            [["-" if pd.isna(r.Row) else r.Row, r.Column, r.Issue, r.Value]
             for r in issues.head(MAX_ISSUES).itertuples()], [0.08, 0.2, 0.37, 0.35], "None.")
    if len(issues) > MAX_ISSUES:
        story.append(para(f"First {MAX_ISSUES} of {len(issues)} issues shown. The Excel report lists all."))
    story.extend([Spacer(1, 10), para("Scores reflect only the checks performed, not whether values are true.")])

    def footer(canvas, doc):
        canvas.setFont("Helvetica", 8)
        canvas.drawString(40, 25, "Generated with DATATRACE")
        canvas.drawRightString(555, 25, f"Page {doc.page}")

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=(595, 842), leftMargin=40, rightMargin=40, topMargin=40, bottomMargin=45,
                            title="Data Quality Report", author=prepared_by or organisation or "DATATRACE")
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
