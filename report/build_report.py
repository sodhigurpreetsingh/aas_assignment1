"""Render the Markdown report and architecture diagrams to a compact PDF."""

from __future__ import annotations

import re
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    BaseDocTemplate,
    Flowable,
    Frame,
    PageTemplate,
    PageBreak,
    Paragraph,
    Preformatted,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.graphics.shapes import Drawing, Line, Polygon, Rect, String


ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path(__file__).with_name("architecture_report.md")
OUTPUT = Path(__file__).with_name("architecture_report.pdf")
PAGE_WIDTH, PAGE_HEIGHT = letter
MARGIN = 0.62 * inch


def _arrow(drawing: Drawing, x1: float, y1: float, x2: float, y2: float) -> None:
    drawing.add(Line(x1, y1, x2, y2, strokeColor=colors.HexColor("#475569"), strokeWidth=1.5))
    if abs(y2 - y1) >= abs(x2 - x1):
        direction = 1 if y2 > y1 else -1
        points = [x2, y2, x2 - 4, y2 - 7 * direction, x2 + 4, y2 - 7 * direction]
    else:
        direction = 1 if x2 > x1 else -1
        points = [x2, y2, x2 - 7 * direction, y2 - 4, x2 - 7 * direction, y2 + 4]
    drawing.add(Polygon(points, fillColor=colors.HexColor("#475569"), strokeColor=None))


def _box(drawing: Drawing, x: float, y: float, width: float, height: float, label: str, fill: str) -> None:
    drawing.add(Rect(
        x, y, width, height, rx=5, ry=5,
        fillColor=colors.HexColor(fill), strokeColor=colors.HexColor("#64748B"), strokeWidth=0.8,
    ))
    lines = label.split("\n")
    total_height = len(lines) * 11
    for index, line in enumerate(lines):
        drawing.add(String(
            x + width / 2,
            y + height / 2 + total_height / 2 - 11 * (index + 1) + 2,
            line,
            textAnchor="middle",
            fontName="Helvetica",
            fontSize=7.3,
            fillColor=colors.HexColor("#0F172A"),
        ))


def architecture_diagram() -> Drawing:
    d = Drawing(500, 220)
    _box(d, 3, 92, 82, 58, "HR / role\nand learning\nsources", "#E0F2FE")
    _box(d, 102, 92, 82, 58, "Ingestion\nconnectors", "#DBEAFE")
    _box(d, 201, 92, 82, 58, "Schema, privacy\nand version\ngates", "#FEF3C7")
    _box(d, 300, 146, 78, 44, "Bronze\nimmutable raw", "#F1F5F9")
    _box(d, 300, 52, 78, 44, "Silver\ncleansed", "#DCFCE7")
    _box(d, 407, 158, 88, 42, "OLAP\nanalytics", "#EDE9FE")
    _box(d, 407, 99, 88, 42, "Vector / docs\nwith provenance", "#FCE7F3")
    _box(d, 407, 40, 88, 42, "OLTP active\nplans / events", "#FFE4E6")
    _arrow(d, 85, 121, 102, 121)
    _arrow(d, 184, 121, 201, 121)
    _arrow(d, 283, 125, 300, 168)
    _arrow(d, 339, 146, 339, 96)
    _arrow(d, 378, 74, 407, 179)
    _arrow(d, 378, 74, 407, 120)
    _arrow(d, 378, 74, 407, 61)
    d.add(String(250, 12, "Schedule event -> versioned recalculation -> operational plan update", textAnchor="middle", fontSize=8, fillColor=colors.HexColor("#334155")))
    return d


def pipeline_diagram() -> Drawing:
    d = Drawing(500, 185)
    boxes = [
        (4, "1  Ingest +\nBronze", "#E0F2FE"),
        (126, "2  Validate,\nquarantine,\nparse ad-hoc", "#FEF3C7"),
        (248, "3  Shared\nfeatures", "#DCFCE7"),
        (370, "4  Plan +\nrubric", "#EDE9FE"),
    ]
    for x, label, fill in boxes:
        _box(d, x, 108, 106, 54, label, fill)
    for x in (110, 232, 354):
        _arrow(d, x, 135, x + 16, 135)
    _box(d, 72, 32, 132, 45, "Schedule event\nand capacity change", "#FFE4E6")
    _box(d, 268, 28, 132, 52, "New plan version,\ntimeline diff,\nrole-based views", "#DBEAFE")
    _arrow(d, 204, 54, 268, 54)
    _arrow(d, 400, 77, 423, 111)
    d.add(String(250, 8, "Audit IDs, data/feature/rule versions, retries and reviewer sign-off travel with outputs.", textAnchor="middle", fontSize=7.5, fillColor=colors.HexColor("#334155")))
    return d


def _clean(text: str) -> str:
    return (
        text.replace("≥", ">=")
        .replace("≤", "<=")
        .replace("÷", "/")
        .replace("–", "-")
        .replace("—", "-")
        .replace("’", "'")
        .replace("“", '"')
        .replace("”", '"')
    )


def _markup(text: str) -> str:
    text = escape(_clean(text), {"'": "&#x27;"})
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"`(.+?)`", r'<font name="Courier">\1</font>', text)
    return text


def _diagram(kind: str) -> Flowable:
    drawing = architecture_diagram() if kind == "architecture" else pipeline_diagram()
    drawing.hAlign = "CENTER"
    return drawing


def build_pdf() -> None:
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name="ReportTitle", parent=styles["Title"], fontName="Helvetica-Bold",
        fontSize=22, leading=27, textColor=colors.HexColor("#17365D"),
        alignment=TA_CENTER, spaceAfter=20,
    ))
    styles.add(ParagraphStyle(
        name="Heading1Custom", parent=styles["Heading1"], fontSize=16, leading=20,
        textColor=colors.HexColor("#17365D"), spaceBefore=13, spaceAfter=8,
    ))
    styles.add(ParagraphStyle(
        name="Heading2Custom", parent=styles["Heading2"], fontSize=12, leading=15,
        textColor=colors.HexColor("#1F4E79"), spaceBefore=10, spaceAfter=5,
    ))
    styles.add(ParagraphStyle(
        name="Heading3Custom", parent=styles["Heading3"], fontSize=10.5, leading=13,
        textColor=colors.HexColor("#334155"), spaceBefore=8, spaceAfter=4,
    ))
    styles.add(ParagraphStyle(
        name="BodyCustom", parent=styles["BodyText"], fontSize=8.7, leading=12,
        spaceAfter=6, splitLongWords=True,
    ))
    styles.add(ParagraphStyle(
        name="TableCell", parent=styles["BodyText"], fontSize=7.1, leading=9,
        spaceAfter=0, splitLongWords=True,
    ))
    styles.add(ParagraphStyle(
        name="TableHeader", parent=styles["BodyText"], fontName="Helvetica-Bold",
        fontSize=7.2, leading=9, textColor=colors.white, spaceAfter=0,
    ))
    styles.add(ParagraphStyle(
        name="BulletCustom", parent=styles["BodyText"], fontSize=8.7, leading=12,
        leftIndent=13, firstLineIndent=-8, bulletIndent=1, spaceAfter=3,
    ))

    doc = BaseDocTemplate(
        str(OUTPUT),
        pagesize=letter,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=0.65 * inch,
        bottomMargin=0.62 * inch,
        title="End-to-End L&D Competency Data and Feature Pipeline",
        author="Architecting AI Systems - Assignment I",
    )
    frame = Frame(
        MARGIN, 0.62 * inch, PAGE_WIDTH - 2 * MARGIN, PAGE_HEIGHT - 1.27 * inch,
        id="normal", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0,
    )

    def page_decor(canvas, document):
        canvas.saveState()
        canvas.setStrokeColor(colors.HexColor("#CBD5E1"))
        canvas.line(MARGIN, 0.48 * inch, PAGE_WIDTH - MARGIN, 0.48 * inch)
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#64748B"))
        canvas.drawString(MARGIN, 0.32 * inch, "Synthetic-data prototype | Assignment I")
        canvas.drawRightString(PAGE_WIDTH - MARGIN, 0.32 * inch, f"Page {document.page}")
        canvas.restoreState()

    doc.addPageTemplates([PageTemplate(id="report", frames=[frame], onPage=page_decor)])
    story: list[Flowable] = []
    lines = SOURCE.read_text(encoding="utf-8").splitlines()
    paragraph_lines: list[str] = []
    in_code = False
    code_lines: list[str] = []
    list_lines: list[str] = []

    def flush_paragraph() -> None:
        if paragraph_lines:
            text = " ".join(line.strip() for line in paragraph_lines)
            story.append(Paragraph(_markup(text), styles["BodyCustom"]))
            paragraph_lines.clear()

    def flush_list() -> None:
        if list_lines:
            for item in list_lines:
                body = re.sub(r"^(?:- |\d+\. )", "", item.strip())
                story.append(Paragraph(_markup(body), styles["BulletCustom"], bulletText="•"))
            list_lines.clear()

    index = 0
    while index < len(lines):
        line = lines[index]
        if line.strip().startswith("```"):
            flush_paragraph()
            flush_list()
            if in_code:
                story.append(Preformatted("\n".join(code_lines), styles["Code"]))
                story.append(Spacer(1, 5))
                code_lines.clear()
                in_code = False
            else:
                in_code = True
            index += 1
            continue
        if in_code:
            code_lines.append(line)
            index += 1
            continue
        if line.startswith("|"):
            flush_paragraph()
            flush_list()
            table_rows = []
            while index < len(lines) and lines[index].startswith("|"):
                cells = [cell.strip() for cell in lines[index].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells):
                    table_rows.append(cells)
                index += 1
            if table_rows:
                col_count = len(table_rows[0])
                data = []
                for row_index, row in enumerate(table_rows):
                    row += [""] * (col_count - len(row))
                    style = styles["TableHeader"] if row_index == 0 else styles["TableCell"]
                    data.append([Paragraph(_markup(cell), style) for cell in row[:col_count]])
                table = Table(data, colWidths=[(PAGE_WIDTH - 2 * MARGIN) / col_count] * col_count, repeatRows=1, hAlign="LEFT")
                table.setStyle(TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F4E79")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                ]))
                story.extend([table, Spacer(1, 8)])
            continue
        if line.startswith("# "):
            flush_paragraph()
            flush_list()
            story.append(Spacer(1, 0.5 * inch))
            story.append(Paragraph(_markup(line[2:].strip()), styles["ReportTitle"]))
            story.append(Spacer(1, 0.12 * inch))
        elif line.startswith("## "):
            flush_paragraph()
            flush_list()
            story.append(Paragraph(_markup(line[3:].strip()), styles["Heading1Custom"]))
        elif line.startswith("### "):
            flush_paragraph()
            flush_list()
            story.append(Paragraph(_markup(line[4:].strip()), styles["Heading2Custom"]))
        elif line.strip().startswith("[DIAGRAM:"):
            flush_paragraph()
            flush_list()
            kind = re.search(r"\[DIAGRAM:\s*(\w+)\]", line).group(1)
            story.extend([Spacer(1, 5), _diagram(kind), Spacer(1, 8)])
        elif line.startswith("- ") or re.match(r"^\d+\. ", line):
            flush_paragraph()
            list_lines.append(line)
        elif not line.strip():
            flush_paragraph()
            flush_list()
        else:
            flush_list()
            paragraph_lines.append(line)
        index += 1

    flush_paragraph()
    flush_list()
    doc.build(story)
    print(f"Created {OUTPUT} ({OUTPUT.stat().st_size:,} bytes)")


if __name__ == "__main__":
    build_pdf()
