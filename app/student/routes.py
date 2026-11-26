from flask import abort, render_template
from flask_login import current_user

from ..decorators import role_required
from ..extensions import db
from ..models import Course, Mark
from ..services import grading
from . import bp


@bp.route("/dashboard")
@role_required("student")
def dashboard():
    student = current_user.student
    if student is None:
        abort(403)

    records = (
        db.session.query(Mark, Course)
        .join(Course, Mark.course_id == Course.id)
        .filter(Mark.student_id == student.id)
        .order_by(Course.course_code)
        .all()
    )

    rows = [
        {
            "course_code": course.course_code,
            "course_name": course.course_name,
            "credits": course.credits,
            "marks": mark.marks,
            "passed": grading.is_pass(mark.marks),
        }
        for mark, course in records
    ]

    return render_template(
        "student/dashboard.html",
        user=current_user,
        student=student,
        records=rows,
        percentage=grading.percentage(r["marks"] for r in rows),
        sgpa=grading.sgpa((r["marks"], r["credits"]) for r in rows),
    )
