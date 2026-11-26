"""Read-only JSON API (v1) for a future mobile app or integrations.

Authentication uses the same login session cookie as the website. All
responses follow the same permission rules as the web pages.
"""
from functools import wraps

from flask import jsonify
from flask_login import current_user

from ..decorators import can_view_department, can_view_offering
from ..extensions import csrf, db
from ..models import CourseOffering, Department
from ..services import analytics, results
from ..services import attendance as attendance_svc
from . import bp

csrf.exempt(bp)  # read-only GET endpoints


def api_login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not current_user.is_authenticated:
            return jsonify(error="authentication required"), 401
        return view(*args, **kwargs)
    return wrapper


def _num(value):
    return None if value is None else float(value)


@bp.route("/health")
def health():
    return jsonify(status="ok", version="v1")


@bp.route("/me")
@api_login_required
def me():
    data = {"id": current_user.id, "name": current_user.name, "email": current_user.email,
            "role": current_user.role, "is_hod": current_user.is_hod,
            "unread_notifications": current_user.unread_notifications}
    if current_user.student:
        s = current_user.student
        data["student"] = {"roll_no": s.roll_no, "semester": s.semester,
                           "batch": s.batch.name if s.batch else None,
                           "department": s.department.name if s.department else None,
                           "cgpa": results.cgpa(s), "backlogs": len(results.backlogs(s))}
    return jsonify(data)


@bp.route("/me/results")
@api_login_required
def my_results():
    if not current_user.student:
        return jsonify(error="students only"), 403
    terms = results.term_results(current_user.student)
    return jsonify(cgpa=results.cgpa(current_user.student), terms=[
        {"term": t.name, "sgpa": b["sgpa"], "credits": b["credits"], "courses": [
            {"code": e.offering.course.course_code, "name": e.offering.course.course_name,
             "credits": e.offering.course.credits, "percent": _num(e.final_percent),
             "grade": e.grade, "grade_point": _num(e.grade_point), "passed": e.passed}
            for e in b["rows"]]}
        for t, b in terms.items()])


@bp.route("/me/attendance")
@api_login_required
def my_attendance():
    if not current_user.student:
        return jsonify(error="students only"), 403
    return jsonify(courses=[
        {"code": e.offering.course.course_code, **attendance_svc.enrollment_summary(e)}
        for e in results.current_enrollments(current_user.student)])


@bp.route("/offerings/<int:offering_id>/stats")
@api_login_required
def offering_stats(offering_id):
    offering = db.session.get(CourseOffering, offering_id)
    if offering is None:
        return jsonify(error="not found"), 404
    if not can_view_offering(current_user, offering):
        return jsonify(error="forbidden"), 403
    data = analytics.offering_analytics(offering)
    return jsonify(offering=offering.label, status=offering.marks_status,
                   summary=data["summary"], grades=data["grades"],
                   histogram=data["histogram"], components=data["components"],
                   attendance=data["attendance_avg"], at_risk=len(data["at_risk"]))


@bp.route("/departments/<int:department_id>/stats")
@api_login_required
def department_stats(department_id):
    department = db.session.get(Department, department_id)
    if department is None:
        return jsonify(error="not found"), 404
    if not can_view_department(current_user, department):
        return jsonify(error="forbidden"), 403
    data = analytics.department_analytics(department)
    return jsonify(department=department.name, summary=data["summary"],
                   difficulty=data["difficulty"], batches=data["batches"],
                   trend=data["trend"], backlogs=data["backlogs"])
