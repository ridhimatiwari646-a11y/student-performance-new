"""Admin control panel.

Each action has its own POST endpoint instead of one endpoint switching on a
hidden "action" field. Every change is logged with the admin's user id; the
full audit-log table arrives in a later phase.
"""
from decimal import Decimal, InvalidOperation

from flask import (
    abort, current_app, flash, redirect, render_template, request, url_for,
)
from flask_login import current_user
from sqlalchemy.exc import IntegrityError

from ..decorators import role_required
from ..extensions import db
from ..models import Course, Mark, Student, Teacher, User
from ..security import password_error_message
from . import bp


def _audit(message, *args):
    current_app.logger.info("ADMIN user_id=%s: " + message, current_user.id, *args)


def _back():
    return redirect(url_for("admin.dashboard"))


@bp.route("/dashboard")
@role_required("admin")
def dashboard():
    students = (
        db.session.query(Student, User)
        .join(User, Student.user_id == User.id)
        .order_by(Student.roll_no).all()
    )
    teachers = (
        db.session.query(Teacher, User)
        .join(User, Teacher.user_id == User.id)
        .order_by(User.name).all()
    )
    courses = Course.query.order_by(Course.course_code).all()
    marks_records = (
        db.session.query(Mark, Student, User, Course)
        .join(Student, Mark.student_id == Student.id)
        .join(User, Student.user_id == User.id)
        .join(Course, Mark.course_id == Course.id)
        .order_by(Student.roll_no, Course.course_code).all()
    )

    return render_template(
        "admin/dashboard.html",
        user=current_user,
        students=students,
        teachers=teachers,
        courses=courses,
        marks_records=marks_records,
    )


@bp.route("/courses", methods=["POST"])
@role_required("admin")
def add_course():
    course_name = request.form.get("course_name", "").strip()
    course_code = request.form.get("course_code", "").strip().upper()
    credits = request.form.get("credits", type=int)

    if not course_name or not course_code or not credits or not 1 <= credits <= 30:
        flash("Enter valid course details.", "error")
        return _back()
    if len(course_name) > 100 or len(course_code) > 20:
        flash("Course name or code is too long.", "error")
        return _back()
    if Course.query.filter_by(course_code=course_code).first():
        flash("A course with this code already exists.", "error")
        return _back()

    course = Course(course_name=course_name, course_code=course_code,
                    credits=credits)
    db.session.add(course)
    db.session.commit()
    _audit("added course id=%s code=%s", course.id, course_code)
    flash("Course added.", "success")
    return _back()


@bp.route("/courses/<int:course_id>/delete", methods=["POST"])
@role_required("admin")
def delete_course(course_id):
    course = db.session.get(Course, course_id) or abort(404)
    code = course.course_code
    db.session.delete(course)
    db.session.commit()
    _audit("deleted course id=%s code=%s", course_id, code)
    flash("Course deleted.", "success")
    return _back()


@bp.route("/teachers", methods=["POST"])
@role_required("admin")
def add_teacher():
    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    employee_id = request.form.get("employee_id", "").strip()
    department = request.form.get("department", "").strip()
    designation = request.form.get("designation", "").strip()

    if not all([name, email, password, employee_id, department, designation]):
        flash("Complete all teacher fields.", "error")
        return _back()
    if "@" not in email:
        flash("Enter a valid email address.", "error")
        return _back()

    password_error = password_error_message(password, email, name)
    if password_error:
        flash(password_error, "error")
        return _back()

    if User.query.filter_by(email=email).first():
        flash("Email is already in use.", "error")
        return _back()
    if Teacher.query.filter_by(employee_id=employee_id).first():
        flash("Employee ID is already in use.", "error")
        return _back()

    user = User(name=name, email=email, role="teacher")
    user.set_password(password)
    user.teacher = Teacher(employee_id=employee_id, department=department,
                           designation=designation)
    db.session.add(user)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash("Email or employee ID is already in use.", "error")
        return _back()

    _audit("created teacher user_id=%s employee_id=%s", user.id, employee_id)
    flash("Teacher account created successfully.", "success")
    return _back()


@bp.route("/marks", methods=["POST"])
@role_required("admin")
def save_marks():
    roll_no = request.form.get("roll_no", "").strip()
    course_id = request.form.get("course_id", type=int)
    try:
        marks = Decimal(request.form.get("marks", ""))
        marks = marks.quantize(Decimal("0.01")) if marks.is_finite() else None
    except InvalidOperation:
        marks = None

    if not roll_no or not course_id or marks is None or not 0 <= marks <= 100:
        flash("Enter valid roll number, course, and marks.", "error")
        return _back()

    student = Student.query.filter_by(roll_no=roll_no).first()
    if student is None:
        flash("Student roll number not found.", "error")
        return _back()
    if db.session.get(Course, course_id) is None:
        flash("Course not found.", "error")
        return _back()

    record = Mark.query.filter_by(student_id=student.id,
                                  course_id=course_id).first()
    if record is None:
        db.session.add(Mark(student_id=student.id, course_id=course_id,
                            marks=marks))
        old = None
    else:
        old = record.marks
        record.marks = marks
    db.session.commit()

    _audit("set marks student_id=%s course_id=%s old=%s new=%s",
           student.id, course_id, old, marks)
    flash("Marks saved.", "success")
    return _back()


@bp.route("/students/<int:student_id>/delete", methods=["POST"])
@role_required("admin")
def delete_student(student_id):
    student = db.session.get(Student, student_id) or abort(404)
    user = student.user
    roll_no = student.roll_no
    db.session.delete(user)
    db.session.commit()
    _audit("deleted student id=%s roll_no=%s", student_id, roll_no)
    flash("Student account deleted.", "success")
    return _back()
