"""PDF grade cards and transcripts (ReportLab)."""
import io
from datetime import date

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

NAVY = colors.HexColor("#193657")
LIGHT = colors.HexColor("#eef3fa")


def _styles():
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("t", parent=base["Title"], textColor=NAVY, fontSize=18,
                                spaceAfter=2),
        "subtitle": ParagraphStyle("s", parent=base["Normal"], alignment=1,
                                   textColor=colors.HexColor("#5b6b80"), fontSize=10),
        "h2": ParagraphStyle("h2", parent=base["Heading2"], textColor=NAVY, fontSize=12,
                             spaceBefore=10, spaceAfter=4),
        "normal": base["Normal"],
        "small": ParagraphStyle("sm", parent=base["Normal"], fontSize=8,
                                textColor=colors.HexColor("#5b6b80")),
    }


def _table(data, col_widths, header=True):
    table = Table(data, colWidths=col_widths, repeatRows=1 if header else 0)
    style = [
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9d4e3")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    if header:
        style += [("BACKGROUND", (0, 0), (-1, 0), NAVY),
                  ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                  ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold")]
    table.setStyle(TableStyle(style))
    return table


def _student_block(student, styles):
    batch = student.batch.name if student.batch else "-"
    dept = student.department.name if student.department else "-"
    data = [
        ["Name", student.user.name, "Roll No", student.roll_no],
        ["Department", dept, "Batch", batch],
        ["Email", student.user.email, "Semester", str(student.semester)],
    ]
    table = Table(data, colWidths=[28 * mm, 62 * mm, 25 * mm, 55 * mm])
    table.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
        ("BACKGROUND", (0, 0), (-1, -1), LIGHT),
        ("BOX", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9d4e3")),
    ]))
    return table


def _term_table(rows):
    data = [["Code", "Course", "Credits", "Marks %", "Grade", "GP", "Result"]]
    for e in rows:
        course = e.offering.course
        data.append([course.course_code, Paragraph(course.course_name, _styles()["normal"]),
                     course.credits, f"{float(e.final_percent or 0):.2f}", e.grade or "-",
                     f"{float(e.grade_point or 0):.1f}",
                     "Pass" if e.passed else "Fail"])
    return _table(data, [20 * mm, 70 * mm, 16 * mm, 18 * mm, 15 * mm, 12 * mm, 19 * mm])


def _build(story):
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=16 * mm, bottomMargin=16 * mm)
    doc.build(story)
    return buffer.getvalue()


def grade_card(institution, student, term, bucket):
    s = _styles()
    story = [
        Paragraph(institution, s["title"]),
        Paragraph(f"Grade Card — {term.name}", s["subtitle"]),
        Spacer(1, 8 * mm),
        _student_block(student, s),
        Paragraph("Results", s["h2"]),
        _term_table(bucket["rows"]),
        Spacer(1, 5 * mm),
        Paragraph(f"<b>SGPA:</b> {bucket['sgpa']:.2f} &nbsp;&nbsp; "
                  f"<b>Credits registered:</b> {bucket['credits']} &nbsp;&nbsp; "
                  f"<b>Credits earned:</b> {bucket['earned']}", s["normal"]),
        Spacer(1, 10 * mm),
        Paragraph(f"Generated on {date.today():%d %b %Y}. This is a computer-generated "
                  "document and is valid only with verification from the examination "
                  "cell.", s["small"]),
    ]
    return _build(story)


def transcript(institution, student, terms, cgpa, credits_earned, backlog_count):
    s = _styles()
    story = [
        Paragraph(institution, s["title"]),
        Paragraph("Consolidated Transcript", s["subtitle"]),
        Spacer(1, 8 * mm),
        _student_block(student, s),
    ]
    for term, bucket in terms.items():
        story += [Paragraph(f"{term.name} — SGPA {bucket['sgpa']:.2f}", s["h2"]),
                  _term_table(bucket["rows"])]
    story += [
        Spacer(1, 6 * mm),
        Paragraph(f"<b>CGPA:</b> {cgpa:.2f} &nbsp;&nbsp; <b>Credits earned:</b> "
                  f"{credits_earned} &nbsp;&nbsp; <b>Active backlogs:</b> {backlog_count}",
                  s["normal"]),
        Spacer(1, 10 * mm),
        Paragraph(f"Generated on {date.today():%d %b %Y}. Computer-generated document.",
                  s["small"]),
    ]
    return _build(story)
