"""Analytics dashboards for every role.

Students see only their own data plus anonymous class aggregates. Teachers see
their own courses, HODs their department, admins everything.
"""
from flask import abort, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from ..decorators import (
    can_view_offering, get_department_or_404, get_offering_or_404, is_hod_of,
    role_required,
)
from ..extensions import db
from ..models import AcademicTerm, CourseOffering, Department, Student
from ..services import analytics, spreadsheets
from . import bp


@bp.route("/")
@login_required
def index():
    if current_user.role == "student":
        return redirect(url_for("analytics.student_view"))
    if current_user.is_admin:
        return redirect(url_for("analytics.institution"))
    if current_user.is_hod:
        return redirect(url_for("analytics.department",
                                department_id=current_user.hod_departments[0].id))
    return redirect(url_for("analytics.teacher_view"))


def _term_from_args():
    terms = list(reversed(AcademicTerm.ordered()))
    term_id = request.args.get("term_id", type=int)
    term = next((t for t in terms if t.id == term_id), None) if term_id else None
    return terms, term


# --- student -----------------------------------------------------------------

@bp.route("/me")
@role_required("student")
def student_view():
    student = current_user.student or abort(403)
    return render_template("analytics/student.html", student=student,
                           data=analytics.student_analytics(student), self_view=True)


@bp.route("/students/<int:student_id>")
@login_required
def student_detail(student_id):
    student = db.session.get(Student, student_id) or abort(404)
    allowed = current_user.is_admin or is_hod_of(current_user, student.department)
    if not allowed and current_user.role == "teacher" and current_user.teacher:
        allowed = any(e.offering.teacher_id == current_user.teacher.id
                      for e in student.enrollments)
    if not allowed:
        abort(403)
    return render_template("analytics/student.html", student=student,
                           data=analytics.student_analytics(student), self_view=False)


# --- teacher / offering ------------------------------------------------------

@bp.route("/teaching")
@role_required("teacher")
def teacher_view():
    teacher = current_user.teacher or abort(403)
    rows = []
    for o in sorted(teacher.offerings, key=lambda o: (o.term.start_date is None,
                                                      o.term.start_date, o.id),
                    reverse=True):
        data = analytics.offering_analytics(o)
        rows.append({"offering": o, "summary": data["summary"],
                     "at_risk": len(data["at_risk"]),
                     "attendance": data["attendance_avg"],
                     "feedback": data["feedback_avg"]})
    return render_template("analytics/teacher.html", rows=rows)


@bp.route("/offerings/<int:offering_id>")
@login_required
def offering(offering_id):
    offering = get_offering_or_404(offering_id)
    return render_template("analytics/offering.html", offering=offering,
                           data=analytics.offering_analytics(offering))


@bp.route("/offerings/<int:offering_id>/export.xlsx")
@login_required
def offering_export(offering_id):
    offering = get_offering_or_404(offering_id)
    data = analytics.offering_analytics(offering)
    components = list(offering.components)
    headers = (["Roll No", "Name"] + [c.name for c in components] +
               ["Final %", "Grade", "Grade Point", "Result", "Internal %", "Attendance %",
                "Risk", "Risk reasons"])
    rows = []
    for r in data["rows"]:
        cells = []
        for c in components:
            cell = r["cells"].get(c.id)
            cells.append("AB" if cell and cell.is_absent else
                         (cell.marks if cell and cell.marks is not None else ""))
        rows.append([r["roll_no"], r["name"], *cells, r["percent"], r["grade"],
                     r["grade_point"], "Pass" if r["passed"] else "Fail", r["internal"],
                     r["attendance"], r["risk"]["level"], ", ".join(r["risk"]["reasons"])])
    s = data["summary"]
    summary = [["Students", s["count"]], ["Mean %", s["mean"]], ["Median %", s["median"]],
               ["Highest %", s["max"]], ["Lowest %", s["min"]], ["Std deviation", s["stdev"]],
               ["Pass rate %", s["pass_rate"]], ["Attendance %", data["attendance_avg"]]]
    return spreadsheets.xlsx_response(
        f"analytics-{offering.course.course_code}-{offering.id}.xlsx",
        [("Students", headers, rows), ("Summary", ["Metric", "Value"], summary),
         ("Grades", ["Grade", "Students"], [[g["label"], g["value"]] for g in data["grades"]]),
         ("Components", ["Component", "Average %"],
          [[c["label"], c["value"]] for c in data["components"]])])


# --- department / institution -----------------------------------------------

@bp.route("/departments/<int:department_id>")
@login_required
def department(department_id):
    department = get_department_or_404(department_id)
    terms, term = _term_from_args()
    departments = (Department.query.order_by(Department.name).all()
                   if current_user.is_admin else current_user.hod_departments)
    return render_template("analytics/department.html", department=department,
                           departments=departments, terms=terms, term=term,
                           data=analytics.department_analytics(department, term))


@bp.route("/departments/<int:department_id>/export.xlsx")
@login_required
def department_export(department_id):
    department = get_department_or_404(department_id)
    _, term = _term_from_args()
    data = analytics.department_analytics(department, term)
    return spreadsheets.xlsx_response(
        f"department-{department.code}.xlsx",
        [("Subject difficulty", ["Course", "Name", "Failure rate %", "Average %", "Students"],
          [[d["label"], d["name"], d["fail_rate"], d["average"], d["count"]]
           for d in data["difficulty"]]),
         ("Batches", ["Batch", "Semester", "Students", "Average CGPA", "Backlogs"],
          [[b["label"], b["semester"], b["students"], b["value"], b["backlogs"]]
           for b in data["batches"]]),
         ("Faculty", ["Teacher", "Pass rate %", "Courses", "Students"],
          [[f["label"], f["value"], f["courses"], f["count"]] for f in data["faculty"]]),
         ("Trend", ["Term", "Pass rate %", "Average GP", "Average %"],
          [[t["label"], t["pass_rate"], t["avg_gp"], t["avg_percent"]]
           for t in data["trend"]])])


@bp.route("/institution")
@role_required("admin")
def institution():
    terms, term = _term_from_args()
    return render_template("analytics/institution.html", terms=terms, term=term,
                           data=analytics.institution_analytics(term))


@bp.route("/institution/export.xlsx")
@role_required("admin")
def institution_export():
    _, term = _term_from_args()
    data = analytics.institution_analytics(term)
    return spreadsheets.xlsx_response(
        "institution-analytics.xlsx",
        [("Departments", ["Code", "Department", "Pass rate %", "Average CGPA", "Students",
                          "Backlogs"],
          [[d["label"], d["name"], d["pass_rate"], d["avg_cgpa"], d["students"],
            d["backlogs"]] for d in data["departments"]]),
         ("Trend", ["Term", "Pass rate %", "Average GP", "Average %"],
          [[t["label"], t["pass_rate"], t["avg_gp"], t["avg_percent"]]
           for t in data["trend"]])])
