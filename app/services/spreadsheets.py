"""Reading uploaded CSV/Excel files and producing Excel/CSV downloads."""
import csv
import io
import re

from flask import Response
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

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
