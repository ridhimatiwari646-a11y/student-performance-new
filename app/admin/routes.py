"""Admin / examination cell control panel."""
import os
from datetime import datetime

from flask import (
    abort, current_app, flash, redirect, render_template, request, send_file, url_for,
)
from flask_login import current_user
from sqlalchemy.exc import IntegrityError

from ..decorators import role_required
from ..extensions import db
from ..models import (
    AUDIENCES, COURSE_TYPES, AcademicTerm, Announcement, AuditLog, Batch,
    ComponentMark, Course, CourseOffering, Department, Enrollment, GradeBoundary,
    Program, ReevaluationRequest, Student, Teacher, User,
)
from ..services import accounts, audit, results, spreadsheets
from ..services import backup as backup_svc
from ..services.notify import notify
from ..utils import is_valid_email, parse_date, parse_decimal, parse_int
from . import bp

PER_PAGE = 25


def _back(endpoint="admin.dashboard", **values):
    return redirect(request.referrer or url_for(endpoint, **values))


def _get(model, object_id):
    return db.session.get(model, object_id) or abort(404)


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------

@bp.route("/dashboard")
@role_required("admin")
def dashboard():
    term = AcademicTerm.current()
    by_status = {}
    if term:
        for status, count in (db.session.query(CourseOffering.marks_status,
                                               db.func.count(CourseOffering.id))
                              .filter(CourseOffering.term_id == term.id)
                              .group_by(CourseOffering.marks_status)):
            by_status[status] = count
    return render_template(
        "admin/dashboard.html", term=term, by_status=by_status,
        counts={
            "students": Student.query.count(), "teachers": Teacher.query.count(),
            "courses": Course.query.count(), "departments": Department.query.count(),
            "batches": Batch.query.filter_by(is_active=True).count(),
            "inactive": User.query.filter_by(is_active=False).count(),
        },
        ready=(CourseOffering.query.filter_by(marks_status="approved")
               .order_by(CourseOffering.approved_at).limit(10).all()),
        pending_reevals=ReevaluationRequest.query.filter_by(status="pending").count(),
        recent=AuditLog.query.order_by(AuditLog.created_at.desc()).limit(8).all(),
        unassigned=(CourseOffering.query.filter_by(teacher_id=None,
                                                   term_id=term.id).count()
                    if term else 0),
    )


# ---------------------------------------------------------------------------
# Departments, programs, batches, terms
# ---------------------------------------------------------------------------

@bp.route("/departments", methods=["GET", "POST"])
@role_required("admin")
def departments():
    if request.method == "POST":
        code = request.form.get("code", "").strip().upper()[:20]
        name = request.form.get("name", "").strip()[:100]
        if not code or not name:
            flash("Enter a code and name.", "error")
        elif Department.query.filter(db.or_(Department.code == code,
                                            Department.name == name)).first():
            flash("A department with that code or name already exists.", "error")
        else:
            d = Department(code=code, name=name)
            db.session.add(d)
            audit.record("department.created", d, code=code, name=name)
            db.session.commit()
            flash("Department created.", "success")
        return redirect(url_for("admin.departments"))
    items = Department.query.order_by(Department.name).all()
    teachers = Teacher.query.join(User).order_by(User.name).all()
    stats = {d.id: {"students": Student.query.filter_by(department_id=d.id).count(),
                    "teachers": Teacher.query.filter_by(department_id=d.id).count(),
                    "courses": Course.query.filter_by(department_id=d.id).count()}
             for d in items}
    return render_template("admin/departments.html", departments=items, teachers=teachers,
                           stats=stats)


@bp.route("/departments/<int:department_id>", methods=["POST"])
@role_required("admin")
def update_department(department_id):
    d = _get(Department, department_id)
    if request.form.get("delete"):
        in_use = (Student.query.filter_by(department_id=d.id).count()
                  + Teacher.query.filter_by(department_id=d.id).count()
                  + Course.query.filter_by(department_id=d.id).count()
                  + Program.query.filter_by(department_id=d.id).count())
        if in_use:
            flash("Department is in use and cannot be deleted.", "error")
        else:
            audit.record("department.deleted", d, code=d.code)
            db.session.delete(d)
            db.session.commit()
            flash("Department deleted.", "success")
        return redirect(url_for("admin.departments"))
    name = request.form.get("name", "").strip()[:100]
    code = request.form.get("code", "").strip().upper()[:20]
    hod_id = request.form.get("hod_id", type=int)
    if name:
        d.name = name
    if code:
        d.code = code
    old_hod = d.hod_id
    d.hod_id = hod_id or None
    try:
        audit.record("department.updated", d, name=d.name, code=d.code,
                     hod_old=old_hod, hod_new=d.hod_id)
        db.session.commit()
        if d.hod_id and d.hod_id != old_hod:
            notify([d.hod.user], f"You are now Head of Department: {d.name}",
                   url_for("hod.dashboard"))
            db.session.commit()
        flash("Department updated.", "success")
    except IntegrityError:
        db.session.rollback()
        flash("That code or name is already used.", "error")
    return redirect(url_for("admin.departments"))


@bp.route("/programs", methods=["GET", "POST"])
@role_required("admin")
def programs():
    if request.method == "POST":
        if request.form.get("delete_id"):
            p = _get(Program, request.form.get("delete_id", type=int))
            if p.batches:
                flash("Program has batches and cannot be deleted.", "error")
            else:
                audit.record("program.deleted", p, code=p.code)
                db.session.delete(p)
                db.session.commit()
                flash("Program deleted.", "success")
            return redirect(url_for("admin.programs"))
        code = request.form.get("code", "").strip().upper()[:20]
        name = request.form.get("name", "").strip()[:100]
        department = db.session.get(Department, request.form.get("department_id", type=int))
        years = parse_int(request.form.get("duration_years"), 1, 6)
        semesters = parse_int(request.form.get("total_semesters"), 1, 12)
        if not (code and name and department and years and semesters):
            flash("Complete all program fields.", "error")
        elif Program.query.filter_by(code=code).first():
            flash("Program code already exists.", "error")
        else:
            p = Program(code=code, name=name, department=department,
                        duration_years=years, total_semesters=semesters)
            db.session.add(p)
            audit.record("program.created", p, code=code)
            db.session.commit()
            flash("Program created.", "success")
        return redirect(url_for("admin.programs"))
    return render_template("admin/programs.html",
                           programs=Program.query.order_by(Program.code).all(),
                           departments=Department.query.order_by(Department.name).all())


@bp.route("/batches", methods=["GET", "POST"])
@role_required("admin")
def batches():
    if request.method == "POST":
        program = db.session.get(Program, request.form.get("program_id", type=int))
        year = parse_int(request.form.get("admission_year"), 1990, 2100)
        section = request.form.get("section", "A").strip().upper()[:10] or "A"
        semester = parse_int(request.form.get("current_semester"), 1, 12) or 1
        if not program or not year:
            flash("Choose a program and admission year.", "error")
            return redirect(url_for("admin.batches"))
        name = request.form.get("name", "").strip()[:100] or \
            f"{program.code} {year}-{str(year + program.duration_years)[-2:]} {section}"
        if Batch.query.filter_by(name=name).first():
            flash("A batch with that name already exists.", "error")
        else:
            b = Batch(name=name, program=program, admission_year=year, section=section,
                      current_semester=semester)
            db.session.add(b)
            audit.record("batch.created", b, name=name)
            db.session.commit()
            flash(f"Batch {name} created.", "success")
        return redirect(url_for("admin.batches"))
    return render_template("admin/batches.html",
                           batches=Batch.query.order_by(Batch.is_active.desc(),
                                                        Batch.name).all(),
                           programs=Program.query.order_by(Program.code).all(),
                           this_year=datetime.utcnow().year)


@bp.route("/batches/<int:batch_id>/promote", methods=["POST"])
@role_required("admin")
def promote_batch(batch_id):
    b = _get(Batch, batch_id)
    limit = b.program.total_semesters
    if b.current_semester >= limit:
        b.is_active = False
        audit.record("batch.graduated", b)
        flash(f"{b.name} has completed all semesters and was marked inactive.", "success")
    else:
        b.current_semester += 1
        moved = 0
        for s in b.students:
            if s.semester < b.current_semester:
                s.semester = b.current_semester
                moved += 1
        audit.record("batch.promoted", b, semester=b.current_semester, students=moved)
        notify([s.user for s in b.students],
               f"You have been promoted to semester {b.current_semester}.")
        flash(f"{b.name} promoted to semester {b.current_semester} ({moved} students).",
              "success")
    db.session.commit()
    return redirect(url_for("admin.batches"))


@bp.route("/batches/<int:batch_id>/toggle", methods=["POST"])
@role_required("admin")
def toggle_batch(batch_id):
    b = _get(Batch, batch_id)
    b.is_active = not b.is_active
    audit.record("batch.toggled", b, active=b.is_active)
    db.session.commit()
    return redirect(url_for("admin.batches"))


@bp.route("/terms", methods=["GET", "POST"])
@role_required("admin")
def terms():
    if request.method == "POST":
        name = request.form.get("name", "").strip()[:50]
        year = request.form.get("academic_year", "").strip()[:9]
        term_type = request.form.get("term_type", "odd")
        start = parse_date(request.form.get("start_date"))
        end = parse_date(request.form.get("end_date"))
        if not name or not year or term_type not in ("odd", "even", "summer"):
            flash("Enter a name, academic year and term type.", "error")
        elif start and end and end < start:
            flash("End date must be after the start date.", "error")
        elif AcademicTerm.query.filter_by(name=name).first():
            flash("A term with that name already exists.", "error")
        else:
            t = AcademicTerm(name=name, academic_year=year, term_type=term_type,
                             start_date=start, end_date=end)
            db.session.add(t)
            audit.record("term.created", t, name=name)
            db.session.commit()
            flash("Term created.", "success")
        return redirect(url_for("admin.terms"))
    items = AcademicTerm.ordered()
    counts = {t.id: CourseOffering.query.filter_by(term_id=t.id).count() for t in items}
    return render_template("admin/terms.html", terms=list(reversed(items)), counts=counts)


@bp.route("/terms/<int:term_id>/current", methods=["POST"])
@role_required("admin")
def set_current_term(term_id):
    t = _get(AcademicTerm, term_id)
    AcademicTerm.query.update({AcademicTerm.is_current: False})
    t.is_current = True
    audit.record("term.set_current", t)
    db.session.commit()
    flash(f"{t.name} is now the current term.", "success")
    return redirect(url_for("admin.terms"))


@bp.route("/terms/<int:term_id>/delete", methods=["POST"])
@role_required("admin")
def delete_term(term_id):
    t = _get(AcademicTerm, term_id)
    if CourseOffering.query.filter_by(term_id=t.id).count():
        flash("Term has course offerings and cannot be deleted.", "error")
    else:
        audit.record("term.deleted", t, name=t.name)
        db.session.delete(t)
        db.session.commit()
        flash("Term deleted.", "success")
    return redirect(url_for("admin.terms"))


# ---------------------------------------------------------------------------
# Courses
# ---------------------------------------------------------------------------

def _course_from_form(course):
    name = request.form.get("course_name", "").strip()[:100]
    code = request.form.get("course_code", "").strip().upper()[:20]
    credits = parse_int(request.form.get("credits"), 1, 30)
    semester = parse_int(request.form.get("semester"), 1, 12) \
        if request.form.get("semester") else None
    course_type = request.form.get("course_type", "theory")
    department = db.session.get(Department, request.form.get("department_id", type=int)) \
        if request.form.get("department_id") else None
    if not name or not code or not credits or course_type not in COURSE_TYPES:
        return "Enter a name, code, credits (1–30) and type."
    clash = Course.query.filter(Course.course_code == code, Course.id != (course.id or 0)).first()
    if clash:
        return "A course with this code already exists."
    course.course_name, course.course_code, course.credits = name, code, credits
    course.semester, course.course_type = semester, course_type
    course.department_id = department.id if department else None
    return None


@bp.route("/courses", methods=["GET", "POST"])
@role_required("admin")
def courses():
    if request.method == "POST":
        course = Course()
        error = _course_from_form(course)
        if error:
            flash(error, "error")
        else:
            db.session.add(course)
            audit.record("course.created", course, code=course.course_code)
            db.session.commit()
            flash("Course added.", "success")
        return redirect(url_for("admin.courses"))
    q = Course.query
    dept_id = request.args.get("department_id", type=int)
    search = request.args.get("q", "").strip()
    if dept_id:
        q = q.filter_by(department_id=dept_id)
    if search:
        like = f"%{search}%"
        q = q.filter(db.or_(Course.course_code.ilike(like), Course.course_name.ilike(like)))
    page = q.order_by(Course.course_code).paginate(per_page=PER_PAGE)
    return render_template("admin/courses.html", page=page, types=COURSE_TYPES,
                           departments=Department.query.order_by(Department.name).all(),
                           dept_id=dept_id, search=search)


@bp.route("/courses/<int:course_id>", methods=["GET", "POST"])
@role_required("admin")
def edit_course(course_id):
    course = _get(Course, course_id)
    if request.method == "POST":
        if request.form.get("delete"):
            has_marks = (ComponentMark.query.join(Enrollment)
                         .join(CourseOffering, Enrollment.offering_id == CourseOffering.id)
                         .filter(CourseOffering.course_id == course.id).count())
            if has_marks:
                flash("This course has recorded marks and cannot be deleted.", "error")
                return redirect(url_for("admin.edit_course", course_id=course.id))
            audit.record("course.deleted", course, code=course.course_code)
            db.session.delete(course)
            db.session.commit()
            flash("Course deleted.", "success")
            return redirect(url_for("admin.courses"))
        error = _course_from_form(course)
        if error:
            db.session.rollback()
            flash(error, "error")
        else:
            audit.record("course.updated", course, code=course.course_code)
            db.session.commit()
            flash("Course updated.", "success")
        return redirect(url_for("admin.edit_course", course_id=course.id))
    return render_template("admin/course_edit.html", course=course, types=COURSE_TYPES,
                           departments=Department.query.order_by(Department.name).all())


# ---------------------------------------------------------------------------
# Offerings, enrolment, publishing
# ---------------------------------------------------------------------------

@bp.route("/offerings")
@role_required("admin")
def offerings():
    terms_list = list(reversed(AcademicTerm.ordered()))
    current = AcademicTerm.current()
    term_id = request.args.get("term_id", type=int) or (current.id if current else None)
    status = request.args.get("status", "")
    q = CourseOffering.query
    if term_id:
        q = q.filter_by(term_id=term_id)
    if status:
        q = q.filter_by(marks_status=status)
    items = q.join(Course).order_by(Course.course_code).all()
    return render_template(
        "admin/offerings.html", offerings=items, terms=terms_list, term_id=term_id,
        status=status, courses=Course.query.order_by(Course.course_code).all(),
        batches=Batch.query.filter_by(is_active=True).order_by(Batch.name).all(),
        teachers=Teacher.query.join(User).order_by(User.name).all())


def _enroll_batch(offering):
    if not offering.batch:
        return 0
    existing = {e.student_id for e in offering.enrollments}
    added = 0
    for s in offering.batch.students:
        if s.id not in existing and s.user.is_active:
            db.session.add(Enrollment(offering=offering, student=s))
            added += 1
    return added


@bp.route("/offerings/create", methods=["POST"])
@role_required("admin")
def create_offering():
    course = db.session.get(Course, request.form.get("course_id", type=int))
    term = db.session.get(AcademicTerm, request.form.get("term_id", type=int))
    batch = db.session.get(Batch, request.form.get("batch_id", type=int)) \
        if request.form.get("batch_id") else None
    teacher = db.session.get(Teacher, request.form.get("teacher_id", type=int)) \
        if request.form.get("teacher_id") else None
    if not course or not term:
        flash("Choose a course and term.", "error")
        return _back("admin.offerings")
    if CourseOffering.query.filter_by(course_id=course.id, term_id=term.id,
                                      batch_id=batch.id if batch else None).first():
        flash("That course is already offered to this batch in this term.", "error")
        return _back("admin.offerings")
    o = CourseOffering(course=course, term=term, batch=batch, teacher=teacher)
    db.session.add(o)
    db.session.flush()
    added = _enroll_batch(o)
    audit.record("offering.created", o, course=course.course_code, term=term.name,
                 batch=batch.name if batch else None, enrolled=added)
    if teacher:
        notify([teacher.user], f"You have been assigned to teach {o.label}",
               url_for("teacher.offering", offering_id=o.id))
    db.session.commit()
    flash(f"Offering created and {added} students enrolled.", "success")
    return redirect(url_for("admin.offerings", term_id=term.id))


@bp.route("/offerings/bulk", methods=["POST"])
@role_required("admin")
def bulk_offerings():
    """Create offerings for every course of the batch's department + semester."""
    batch = db.session.get(Batch, request.form.get("batch_id", type=int))
    term = db.session.get(AcademicTerm, request.form.get("term_id", type=int))
    if not batch or not term:
        flash("Choose a batch and term.", "error")
        return _back("admin.offerings")
    dept = batch.department
    course_list = Course.query.filter_by(department_id=dept.id if dept else None,
                                         semester=batch.current_semester).all()
    created = enrolled = 0
    for course in course_list:
        if CourseOffering.query.filter_by(course_id=course.id, term_id=term.id,
                                          batch_id=batch.id).first():
            continue
        o = CourseOffering(course=course, term=term, batch=batch)
        db.session.add(o)
        db.session.flush()
        enrolled += _enroll_batch(o)
        created += 1
    audit.record("offering.bulk_created", batch, term=term.name, created=created)
    db.session.commit()
    if not course_list:
        flash(f"No courses are set for {dept.name if dept else 'this department'} "
              f"semester {batch.current_semester}. Set the department and semester on "
              "each course first.", "error")
    else:
        flash(f"Created {created} offerings ({enrolled} enrolments). "
              "Assign teachers next.", "success")
    return redirect(url_for("admin.offerings", term_id=term.id))


@bp.route("/offerings/<int:offering_id>", methods=["GET", "POST"])
@role_required("admin")
def manage_offering(offering_id):
    o = _get(CourseOffering, offering_id)
    if request.method == "POST":
        action = request.form.get("action")
        if action == "teacher":
            teacher = db.session.get(Teacher, request.form.get("teacher_id", type=int)) \
                if request.form.get("teacher_id") else None
            o.teacher = teacher
            audit.record("offering.teacher_assigned", o,
                         teacher=teacher.user.name if teacher else None)
            if teacher:
                notify([teacher.user], f"You have been assigned to teach {o.label}",
                       url_for("teacher.offering", offering_id=o.id))
            flash("Teacher updated.", "success")
        elif action == "enroll_batch":
            added = _enroll_batch(o)
            audit.record("offering.batch_enrolled", o, added=added)
            flash(f"{added} students enrolled.", "success")
        elif action == "enroll":
            roll = request.form.get("roll_no", "").strip()
            s = Student.query.filter(db.func.lower(Student.roll_no) == roll.lower()).first()
            if s is None:
                flash("Roll number not found.", "error")
            elif Enrollment.query.filter_by(offering_id=o.id, student_id=s.id).first():
                flash("Student is already enrolled.", "error")
            else:
                db.session.add(Enrollment(offering=o, student=s))
                audit.record("offering.student_enrolled", o, roll_no=s.roll_no)
                flash(f"{s.user.name} enrolled.", "success")
        elif action == "unenroll":
            e = db.session.get(Enrollment, request.form.get("enrollment_id", type=int))
            if e and e.offering_id == o.id:
                if o.is_locked:
                    flash("Results are locked; reopen the offering first.", "error")
                else:
                    audit.record("offering.student_removed", o, roll_no=e.student.roll_no)
                    db.session.delete(e)
                    flash("Student removed from the course.", "success")
        elif action == "publish":
            if o.marks_status != "approved":
                flash("Only approved results can be published.", "error")
            else:
                _publish(o)
                flash("Results published and students notified.", "success")
        elif action == "approve":
            if o.marks_status != "submitted":
                flash("Only submitted marks can be approved.", "error")
            else:
                results.mark_offering_status(o, "approved", user=current_user)
                audit.record("marks.approved", o)
                flash("Marks approved.", "success")
        elif action == "reopen":
            note = request.form.get("note", "").strip()[:500] or "Reopened by exam cell"
            results.mark_offering_status(o, "draft", note=note)
            audit.record("marks.reopened", o, note=note)
            if o.teacher:
                notify([o.teacher.user], f"Marks reopened for {o.label}: {note}",
                       url_for("teacher.offering", offering_id=o.id))
            flash("Offering reopened for editing. Students no longer see these results "
                  "until they are published again.", "success")
        elif action == "delete":
            has_marks = (ComponentMark.query.join(Enrollment)
                         .filter(Enrollment.offering_id == o.id).count())
            if has_marks:
                flash("Marks exist for this offering; it cannot be deleted.", "error")
            else:
                term_id = o.term_id
                audit.record("offering.deleted", o, label=o.label)
                db.session.delete(o)
                db.session.commit()
                flash("Offering deleted.", "success")
                return redirect(url_for("admin.offerings", term_id=term_id))
        db.session.commit()
        return redirect(url_for("admin.manage_offering", offering_id=o.id))

    return render_template(
        "admin/offering.html", offering=o,
        enrollments=sorted(o.enrollments, key=lambda e: e.student.roll_no),
        teachers=Teacher.query.join(User).order_by(User.name).all())


def _publish(offering):
    results.mark_offering_status(offering, "published", user=current_user)
    audit.record("results.published", offering, students=len(offering.enrollments))
    for e in offering.enrollments:
        notify([e.student.user],
               f"Results published: {offering.course.course_code} — grade {e.grade}",
               url_for("student.course", enrollment_id=e.id))


@bp.route("/offerings/publish-approved", methods=["POST"])
@role_required("admin")
def publish_approved():
    term = db.session.get(AcademicTerm, request.form.get("term_id", type=int))
    q = CourseOffering.query.filter_by(marks_status="approved")
    if term:
        q = q.filter_by(term_id=term.id)
    items = q.all()
    for o in items:
        _publish(o)
    db.session.commit()
    flash(f"Published {len(items)} course results.", "success")
    return _back("admin.offerings")


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------

def _user_list(role):
    q = User.query.filter_by(role=role)
    search = request.args.get("q", "").strip()
    dept_id = request.args.get("department_id", type=int)
    batch_id = request.args.get("batch_id", type=int)
    status = request.args.get("status", "")
    if role == "student":
        q = q.join(Student)
        if search:
            like = f"%{search}%"
            q = q.filter(db.or_(User.name.ilike(like), User.email.ilike(like),
                                Student.roll_no.ilike(like)))
        if dept_id:
            q = q.filter(Student.department_id == dept_id)
        if batch_id:
            q = q.filter(Student.batch_id == batch_id)
        q = q.order_by(Student.roll_no)
    else:
        q = q.join(Teacher)
        if search:
            like = f"%{search}%"
            q = q.filter(db.or_(User.name.ilike(like), User.email.ilike(like),
                                Teacher.employee_id.ilike(like)))
        if dept_id:
            q = q.filter(Teacher.department_id == dept_id)
        q = q.order_by(User.name)
    if status == "active":
        q = q.filter(User.is_active.is_(True))
    elif status == "inactive":
        q = q.filter(User.is_active.is_(False))
    return q.paginate(per_page=PER_PAGE), dict(q=search, department_id=dept_id,
                                                   batch_id=batch_id, status=status)


@bp.route("/students", methods=["GET", "POST"])
@role_required("admin")
def students():
    if request.method == "POST":
        batch = db.session.get(Batch, request.form.get("batch_id", type=int)) \
            if request.form.get("batch_id") else None
        department = db.session.get(Department, request.form.get("department_id", type=int)) \
            if request.form.get("department_id") else None
        user, temp, errors = accounts.create_student(
            request.form.get("name"), request.form.get("email"),
            request.form.get("roll_no"), request.form.get("semester"),
            department=department, batch=batch,
            password=request.form.get("password") or None,
            phone=request.form.get("phone"))
        if errors:
            flash("Could not create student: " + "; ".join(errors) + ".", "error")
            return redirect(url_for("admin.students"))
        audit.record("student.created", user, roll_no=user.student.roll_no)
        db.session.commit()
        if temp:
            return render_template("admin/credentials.html", created=[
                {"name": user.name, "email": user.email, "id": user.student.roll_no,
                 "password": temp}], back=url_for("admin.students"))
        flash("Student created.", "success")
        return redirect(url_for("admin.students"))
    page, filters = _user_list("student")
    return render_template("admin/students.html", page=page, filters=filters,
                           departments=Department.query.order_by(Department.name).all(),
                           batches=Batch.query.order_by(Batch.name).all())


@bp.route("/teachers", methods=["GET", "POST"])
@role_required("admin")
def teachers():
    if request.method == "POST":
        department = db.session.get(Department, request.form.get("department_id", type=int)) \
            if request.form.get("department_id") else None
        user, temp, errors = accounts.create_teacher(
            request.form.get("name"), request.form.get("email"),
            request.form.get("employee_id"), request.form.get("designation"),
            department=department, password=request.form.get("password") or None,
            phone=request.form.get("phone"))
        if errors:
            flash("Could not create teacher: " + "; ".join(errors) + ".", "error")
            return redirect(url_for("admin.teachers"))
        audit.record("teacher.created", user, employee_id=user.teacher.employee_id)
        db.session.commit()
        if temp:
            return render_template("admin/credentials.html", created=[
                {"name": user.name, "email": user.email, "id": user.teacher.employee_id,
                 "password": temp}], back=url_for("admin.teachers"))
        flash("Teacher created.", "success")
        return redirect(url_for("admin.teachers"))
    page, filters = _user_list("teacher")
    return render_template("admin/teachers.html", page=page, filters=filters,
                           departments=Department.query.order_by(Department.name).all())


IMPORT_COLUMNS = {
    "student": ["name", "email", "roll_no", "batch", "department", "semester", "phone"],
    "teacher": ["name", "email", "employee_id", "department", "designation", "phone"],
}


@bp.route("/import/<role>/template.xlsx")
@role_required("admin")
def import_template(role):
    if role not in IMPORT_COLUMNS:
        abort(404)
    example = {
        "student": [["Asha Rao", "asha@college.edu", "CS2025001", "BTCSE 2025-29 A", "CSE",
                     1, "9876543210"]],
        "teacher": [["Dr. Ravi Kumar", "ravi@college.edu", "EMP101", "CSE",
                     "Associate Professor", "9876543210"]],
    }[role]
    return spreadsheets.xlsx_response(f"{role}-import-template.xlsx",
                                      [(f"{role.title()}s", IMPORT_COLUMNS[role], example)])


@bp.route("/import/<role>", methods=["POST"])
@role_required("admin")
def import_users(role):
    if role not in IMPORT_COLUMNS:
        abort(404)
    back = url_for("admin.students" if role == "student" else "admin.teachers")
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        flash("Choose a file to import.", "error")
        return redirect(back)
    try:
        table = spreadsheets.read_table(upload)
    except spreadsheets.SpreadsheetError as exc:
        flash(str(exc), "error")
        return redirect(back)

    created, errors = [], []
    seen_emails, seen_ids = set(), set()
    for row in table:
        email = str(row.get("email", "")).strip().lower()
        ident = str(row.get("roll_no" if role == "student" else "employee_id", "")).strip()
        if email in seen_emails or ident.lower() in seen_ids:
            errors.append(f"Line {row['_line']}: duplicate email or ID within the file.")
            continue
        seen_emails.add(email)
        seen_ids.add(ident.lower())
        department = accounts.find_department(row.get("department"))
        if role == "student":
            batch = accounts.find_batch(row.get("batch"))
            if row.get("batch") and batch is None:
                errors.append(f"Line {row['_line']}: batch '{row.get('batch')}' not found.")
                continue
            user, temp, problems = accounts.create_student(
                row.get("name"), email, ident, row.get("semester"), department=department,
                batch=batch, phone=row.get("phone"))
        else:
            user, temp, problems = accounts.create_teacher(
                row.get("name"), email, ident, row.get("designation"),
                department=department, phone=row.get("phone"))
        if problems:
            errors.append(f"Line {row['_line']}: " + "; ".join(problems) + ".")
            continue
        created.append({"name": user.name, "email": user.email, "id": ident,
                        "password": temp})

    if errors:
        db.session.rollback()
        for message in errors[:15]:
            flash(message, "error")
        if len(errors) > 15:
            flash(f"...and {len(errors) - 15} more problems.", "error")
        flash("Import cancelled — nothing was created. Fix the file and try again.", "error")
        return redirect(back)
    audit.record(f"{role}.imported", entity_type="User", count=len(created),
                 filename=upload.filename)
    db.session.commit()
    return render_template("admin/credentials.html", created=created, back=back)


@bp.route("/users/<int:user_id>", methods=["GET", "POST"])
@role_required("admin")
def edit_user(user_id):
    user = _get(User, user_id)
    if user.role == "admin" and user.id != current_user.id:
        abort(403)
    if request.method == "POST":
        action = request.form.get("action", "save")
        if action == "toggle":
            if user.id == current_user.id:
                flash("You cannot deactivate your own account.", "error")
            else:
                user.is_active = not user.is_active
                audit.record("user.toggled", user, active=user.is_active)
                db.session.commit()
                flash(f"Account {'activated' if user.is_active else 'deactivated'}.",
                      "success")
            return redirect(url_for("admin.edit_user", user_id=user.id))
        if action == "unlock":
            user.locked_until = None
            user.failed_login_attempts = 0
            audit.record("user.unlocked", user)
            db.session.commit()
            flash("Account unlocked.", "success")
            return redirect(url_for("admin.edit_user", user_id=user.id))
        if action == "reset_password":
            temp = accounts.temporary_password()
            user.set_password(temp)
            user.must_change_password = True
            user.locked_until = None
            audit.record("user.password_reset_by_admin", user)
            db.session.commit()
            ident = (user.student.roll_no if user.student else
                     user.teacher.employee_id if user.teacher else "")
            return render_template("admin/credentials.html", created=[
                {"name": user.name, "email": user.email, "id": ident, "password": temp}],
                back=url_for("admin.edit_user", user_id=user.id), reset=True)
        if action == "delete":
            if user.id == current_user.id:
                flash("You cannot delete your own account.", "error")
                return redirect(url_for("admin.edit_user", user_id=user.id))
            role = user.role
            if user.teacher:
                Department.query.filter_by(hod_id=user.teacher.id).update({"hod_id": None})
            audit.record("user.deleted", user, email=user.email, role=role)
            db.session.delete(user)
            db.session.commit()
            flash("Account deleted permanently.", "success")
            return redirect(url_for("admin.students" if role == "student"
                                    else "admin.teachers"))

        # save profile
        name = request.form.get("name", "").strip()[:100]
        email = request.form.get("email", "").strip().lower()
        if not name or not is_valid_email(email):
            flash("Enter a valid name and email.", "error")
            return redirect(url_for("admin.edit_user", user_id=user.id))
        if User.query.filter(User.email == email, User.id != user.id).first():
            flash("That email is used by another account.", "error")
            return redirect(url_for("admin.edit_user", user_id=user.id))
        user.name, user.email = name, email
        dept_id = request.form.get("department_id", type=int)
        if user.student:
            s = user.student
            roll = request.form.get("roll_no", "").strip()[:30]
            if roll and roll != s.roll_no:
                if Student.query.filter(Student.roll_no == roll, Student.id != s.id).first():
                    flash("That roll number is already used.", "error")
                    return redirect(url_for("admin.edit_user", user_id=user.id))
                s.roll_no = roll
            batch_id = request.form.get("batch_id", type=int)
            s.batch_id = batch_id or None
            s.department_id = dept_id or (s.batch.department.id if s.batch else None)
            s.semester = parse_int(request.form.get("semester"), 1, 12) or s.semester
            s.phone = request.form.get("phone", "").strip()[:20] or None
            s.guardian_name = request.form.get("guardian_name", "").strip()[:100] or None
            s.guardian_phone = request.form.get("guardian_phone", "").strip()[:20] or None
        elif user.teacher:
            t = user.teacher
            emp = request.form.get("employee_id", "").strip()[:30]
            if emp and emp != t.employee_id:
                if Teacher.query.filter(Teacher.employee_id == emp, Teacher.id != t.id).first():
                    flash("That employee ID is already used.", "error")
                    return redirect(url_for("admin.edit_user", user_id=user.id))
                t.employee_id = emp
            t.department_id = dept_id or None
            t.designation = request.form.get("designation", "").strip()[:60] or t.designation
            t.phone = request.form.get("phone", "").strip()[:20] or None
        audit.record("user.updated", user)
        db.session.commit()
        flash("Account updated.", "success")
        return redirect(url_for("admin.edit_user", user_id=user.id))

    return render_template(
        "admin/user_edit.html", user=user,
        departments=Department.query.order_by(Department.name).all(),
        batches=Batch.query.order_by(Batch.name).all(),
        history=(AuditLog.query.filter_by(entity_type="User", entity_id=user.id)
                 .order_by(AuditLog.created_at.desc()).limit(20).all()),
        backlogs=results.backlogs(user.student) if user.student else [],
        cgpa=results.cgpa(user.student) if user.student else None)


# ---------------------------------------------------------------------------
# Grading scheme
# ---------------------------------------------------------------------------

@bp.route("/grading", methods=["GET", "POST"])
@role_required("admin")
def grading_scheme():
    if request.method == "POST":
        rows = []
        for i in range(int(request.form.get("count", 0) or 0) + 1):
            grade = request.form.get(f"grade-{i}", "").strip().upper()[:4]
            if not grade:
                continue
            minimum = parse_decimal(request.form.get(f"min-{i}"), 0, 100)
            points = parse_decimal(request.form.get(f"gp-{i}"), 0, 10)
            if minimum is None or points is None:
                flash(f"Grade {grade}: minimum must be 0–100 and points 0–10.", "error")
                return redirect(url_for("admin.grading_scheme"))
            rows.append((grade, minimum, points, request.form.get(f"pass-{i}") == "on"))
        grades = [r[0] for r in rows]
        if len(set(grades)) != len(grades):
            flash("Each grade letter must be unique.", "error")
        elif not any(r[1] == 0 for r in rows):
            flash("One grade must start at 0% so every mark gets a grade.", "error")
        else:
            old = [(b.grade, str(b.min_percent), str(b.grade_point), b.is_pass)
                   for b in GradeBoundary.query.order_by(GradeBoundary.min_percent.desc())]
            GradeBoundary.query.delete()
            for grade, minimum, points, passing in rows:
                db.session.add(GradeBoundary(grade=grade, min_percent=minimum,
                                             grade_point=points, is_pass=passing))
            audit.record("grading.updated", entity_type="GradeBoundary", old=old,
                         new=[(g, str(m), str(p), ok) for g, m, p, ok in rows])
            db.session.commit()
            flash("Grading scheme saved. It applies to results approved from now on; "
                  "already-approved results keep their grades.", "success")
        return redirect(url_for("admin.grading_scheme"))
    return render_template("admin/grading.html",
                           boundaries=GradeBoundary.query.order_by(
                               GradeBoundary.min_percent.desc()).all())


# ---------------------------------------------------------------------------
# Re-evaluation, announcements, audit, export, backup
# ---------------------------------------------------------------------------

@bp.route("/reevaluations")
@role_required("admin")
def reevaluations():
    status = request.args.get("status", "pending")
    q = ReevaluationRequest.query
    if status:
        q = q.filter_by(status=status)
    return render_template("admin/reevaluations.html", status=status,
                           requests=q.order_by(ReevaluationRequest.created_at.desc()).all())


@bp.route("/announcements", methods=["GET", "POST"])
@role_required("admin")
def announcements():
    if request.method == "POST":
        if request.form.get("delete_id"):
            a = _get(Announcement, request.form.get("delete_id", type=int))
            audit.record("announcement.deleted", a, title=a.title)
            db.session.delete(a)
            db.session.commit()
            flash("Announcement deleted.", "success")
            return redirect(url_for("admin.announcements"))
        title = request.form.get("title", "").strip()[:150]
        body = request.form.get("body", "").strip()[:5000]
        audience = request.form.get("audience", "all")
        department = db.session.get(Department, request.form.get("department_id", type=int)) \
            if request.form.get("department_id") else None
        if not title or not body or audience not in AUDIENCES:
            flash("Enter a title, message and audience.", "error")
        else:
            a = Announcement(author_id=current_user.id, title=title, body=body,
                             audience=audience,
                             department_id=department.id if department else None)
            db.session.add(a)
            q = User.query.filter_by(is_active=True)
            if audience == "students":
                q = q.filter_by(role="student")
            elif audience == "teachers":
                q = q.filter_by(role="teacher")
            recipients = q.all()
            if department:
                recipients = [u for u in recipients if
                              (u.student and u.student.department_id == department.id) or
                              (u.teacher and u.teacher.department_id == department.id)]
            notify(recipients, f"Announcement: {title}", url_for("account.announcements"))
            audit.record("announcement.created", a, audience=audience,
                         recipients=len(recipients))
            db.session.commit()
            flash(f"Announcement sent to {len(recipients)} users.", "success")
        return redirect(url_for("admin.announcements"))
    return render_template("admin/announcements.html", audiences=AUDIENCES,
                           departments=Department.query.order_by(Department.name).all(),
                           items=Announcement.query.order_by(
                               Announcement.created_at.desc()).limit(50).all())


@bp.route("/audit")
@role_required("admin")
def audit_log():
    q = AuditLog.query
    action = request.args.get("action", "").strip()
    user_id = request.args.get("user_id", type=int)
    if action:
        q = q.filter(AuditLog.action.ilike(f"{action}%"))
    if user_id:
        q = q.filter_by(user_id=user_id)
    page = q.order_by(AuditLog.created_at.desc()).paginate(per_page=50)
    actions = [a for (a,) in db.session.query(AuditLog.action).distinct()
               .order_by(AuditLog.action)]
    return render_template("admin/audit.html", page=page, action=action, user_id=user_id,
                           actions=actions)


@bp.route("/export.xlsx")
@role_required("admin")
def export_all():
    students = Student.query.join(User).order_by(Student.roll_no).all()
    teachers = Teacher.query.join(User).order_by(User.name).all()
    courses_ = Course.query.order_by(Course.course_code).all()
    enrollments = (Enrollment.query.join(CourseOffering)
                   .filter(CourseOffering.marks_status.in_(("approved", "published")))
                   .all())
    audit.record("data.exported", entity_type="Export")
    db.session.commit()
    return spreadsheets.xlsx_response(
        f"spa-export-{datetime.utcnow():%Y%m%d}.xlsx",
        [
            ("Students", ["Roll No", "Name", "Email", "Department", "Batch", "Semester",
                          "Phone", "Active", "CGPA", "Backlogs"],
             [[s.roll_no, s.user.name, s.user.email,
               s.department.name if s.department else "", s.batch.name if s.batch else "",
               s.semester, s.phone, s.user.is_active, results.cgpa(s),
               len(results.backlogs(s))] for s in students]),
            ("Teachers", ["Employee ID", "Name", "Email", "Department", "Designation",
                          "Active"],
             [[t.employee_id, t.user.name, t.user.email,
               t.department.name if t.department else "", t.designation, t.user.is_active]
              for t in teachers]),
            ("Courses", ["Code", "Name", "Credits", "Department", "Semester", "Type"],
             [[c.course_code, c.course_name, c.credits,
               c.department.name if c.department else "", c.semester, c.course_type]
              for c in courses_]),
            ("Results", ["Term", "Course", "Batch", "Roll No", "Name", "Percent", "Grade",
                         "Grade Point", "Passed", "Status"],
             [[e.offering.term.name, e.offering.course.course_code,
               e.offering.batch.name if e.offering.batch else "", e.student.roll_no,
               e.student.user.name, e.final_percent, e.grade, e.grade_point, e.passed,
               e.offering.marks_status] for e in enrollments]),
        ])


@bp.route("/backup", methods=["GET", "POST"])
@role_required("admin")
def backup():
    if request.method == "POST":
        try:
            path = backup_svc.create_backup()
            audit.record("data.backup_created", entity_type="Database",
                         file=os.path.basename(path))
            db.session.commit()
            flash(f"Backup created: {os.path.basename(path)}", "success")
        except backup_svc.BackupError as exc:
            flash(f"Backup failed: {exc}", "error")
        return redirect(url_for("admin.backup"))
    name = request.args.get("download")
    if name:
        items = {b["name"] for b in backup_svc.list_backups()}
        if name not in items:
            abort(404)
        audit.record("data.backup_downloaded", entity_type="Database", file=name)
        db.session.commit()
        return send_file(os.path.join(backup_svc.backup_dir(), name), as_attachment=True,
                         download_name=name)
    return render_template("admin/backup.html", backups=backup_svc.list_backups(),
                           backend=db.engine.url.get_backend_name())
