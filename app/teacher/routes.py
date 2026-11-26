from flask import abort, render_template, request
from flask_login import current_user

from ..decorators import role_required
from ..extensions import db
from ..models import Course, Mark, Student, User
from ..services import grading
from . import bp


@bp.route("/dashboard")
@role_required("teacher")
def dashboard():
    teacher = current_user.teacher
    if teacher is None:
        abort(403)

    courses = Course.query.order_by(Course.course_code).all()
    selected_course = request.args.get("course_id", type=int)
    records = []
    average = None

    if selected_course:
        rows = (
            db.session.query(Student.roll_no, User.name, Course.course_code,
                             Mark.marks)
            .join(Student, Mark.student_id == Student.id)
            .join(User, Student.user_id == User.id)
            .join(Course, Mark.course_id == Course.id)
            .filter(Course.id == selected_course)
            .order_by(Student.roll_no)
            .all()
        )
        records = [
            {"roll_no": r.roll_no, "name": r.name,
             "course_code": r.course_code, "marks": r.marks,
             "passed": grading.is_pass(r.marks)}
            for r in rows
        ]
        average = grading.average(r["marks"] for r in records)

    return render_template(
        "teacher/dashboard.html",
        user=current_user,
        teacher=teacher,
        courses=courses,
        records=records,
        average=average,
        selected_course=selected_course,
    )
