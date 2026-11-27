"""File input/output: PDF grade cards and transcripts, Excel/CSV import and export.
"""
from datetime import date
import csv
import io
import re

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from flask import Response
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter


# ==========================================================================
# pdf: PDF grade cards and transcripts (ReportLab).
# ==========================================================================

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


# ==========================================================================
# spreadsheets: Reading uploaded CSV/Excel files and producing Excel/CSV downloads.
# ==========================================================================

ALLOWED_EXTENSIONS = {".csv", ".xlsx"}


class SpreadsheetError(ValueError):
    pass


def normalise_header(value):
    return re.sub(r"[^a-z0-9]+", "_", str(value or "").strip().lower()).strip("_")


def read_table(file_storage, max_rows=5000):
    """Return a list of dicts (keys = normalised headers) from CSV or XLSX."""
    filename = (file_storage.filename or "").lower()
    ext = filename[filename.rfind("."):] if "." in filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise SpreadsheetError("Upload a .xlsx or .csv file.")

    data = file_storage.read()
    if not data:
        raise SpreadsheetError("The uploaded file is empty.")

    if ext == ".csv":
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("latin-1")
        rows = list(csv.reader(io.StringIO(text)))
    else:
        try:
            workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception as exc:  # openpyxl raises many types
            raise SpreadsheetError("Could not read the Excel file.") from exc
        sheet = workbook.worksheets[0]
        rows = [["" if v is None else v for v in row]
                for row in sheet.iter_rows(values_only=True)]

    rows = [r for r in rows if any(str(c).strip() for c in r)]
    if not rows:
        raise SpreadsheetError("No rows found in the file.")
    if len(rows) - 1 > max_rows:
        raise SpreadsheetError(f"Too many rows (maximum {max_rows}).")

    headers = [normalise_header(h) for h in rows[0]]
    result = []
    for line_no, row in enumerate(rows[1:], start=2):
        record = {"_line": line_no}
        for header, value in zip(headers, row):
            if header:
                record[header] = value.strip() if isinstance(value, str) else value
        result.append(record)
    return result


def workbook_bytes(sheets):
    """sheets: list of (title, headers, rows)."""
    workbook = Workbook()
    workbook.remove(workbook.active)
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="193657")
    for title, headers, rows in sheets:
        sheet = workbook.create_sheet(title=re.sub(r"[\[\]:*?/\\]", "-", title)[:31])
        sheet.append(list(headers))
        for cell in sheet[1]:
            cell.font = header_font
            cell.fill = header_fill
        for row in rows:
            sheet.append([_cell(v) for v in row])
        for index, header in enumerate(headers, start=1):
            width = max([len(str(header))] + [len(str(r[index - 1] if index - 1 < len(r) else ""))
                                              for r in rows[:200]])
            sheet.column_dimensions[get_column_letter(index)].width = min(max(width + 2, 8), 50)
        sheet.freeze_panes = "A2"
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _cell(value):
    from decimal import Decimal
    if isinstance(value, Decimal):
        return float(value)
    if value is None:
        return ""
    # Neutralise spreadsheet formula injection from user-entered text.
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@"):
        return "'" + value
    return value


def xlsx_response(filename, sheets):
    return Response(
        workbook_bytes(sheets),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def csv_response(filename, headers, rows):
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(headers)
    for row in rows:
        writer.writerow([_cell(v) for v in row])
    return Response(
        buffer.getvalue(), mimetype="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
