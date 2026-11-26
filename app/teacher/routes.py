from datetime import date, datetime

from flask import abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user

from ..decorators import (
    can_edit_marks, can_review_offering, can_view_offering, get_offering_or_404,
    is_hod_of, role_required,
)
from ..extensions import db
from ..models import (
    COMPONENT_KINDS, AcademicTerm, Announcement, AssessmentComponent,
    AttendanceRecord, ClassSession, ComponentMark, CourseOffering, Enrollment,
    ReevaluationRequest,
)
from ..services import analytics, audit, grading, results, spreadsheets
from ..services import attendance as attendance_svc
from ..services.notify import notify, notify_once
from ..utils import parse_date, parse_decimal
from . import bp

STANDARD_COMPONENTS = [
    ("Mid-term exam", "internal", 30, 20),
    ("Assignments", "internal", 20, 10),
    ("Quizzes", "internal", 10, 10),
    ("End-term exam", "external", 100, 60),
]


def _teacher():
    if current_user.teacher is None:
        abort(403)
    return current_user.teacher


def _editable(offering):
    if not can_edit_marks(current_user, offering):
        flash("Marks for this course are locked (status: %s)." % offering.marks_status,
              "error")
        return False
    return True


@bp.route("/dashboard")
@role_required("teacher")
def dashboard():
    teacher = _teacher()
    current = AcademicTerm.current()
    offerings = (CourseOffering.query.filter_by(teacher_id=teacher.id)
                 .join(AcademicTerm).order_by(AcademicTerm.start_date.desc(),
                                              CourseOffering.id).all())
    current_offerings = [o for o in offerings if current and o.term_id == current.id]
    past_offerings = [o for o in offerings if not (current and o.term_id == current.id)]

    cards = []
    for o in current_offerings:
        filled, expected = results.completeness(o)
        cards.append({"offering": o, "students": len(o.enrollments),
                      "sessions": len(o.sessions),
                      "attendance": attendance_svc.offering_attendance_percent(o),
                      "filled": filled, "expected": expected})

    pending_reevals = _reevaluation_query(teacher).filter(
        ReevaluationRequest.status == "pending").count()
    return render_template("teacher/dashboard.html", teacher=teacher, term=current,
                           cards=cards, past_offerings=past_offerings,
                           pending_reevals=pending_reevals)


# ---------------------------------------------------------------------------
# Offering overview + components
# ---------------------------------------------------------------------------

@bp.route("/offerings/<int:offering_id>")
@role_required("teacher", "admin")
def offering(offering_id):
    offering = get_offering_or_404(offering_id)
    rows = analytics.offering_rows(offering)
    filled, expected = results.completeness(offering)
    return render_template(
        "teacher/offering.html", offering=offering, rows=rows,
        filled=filled, expected=expected,
        weightage_total=float(results.weightage_total(offering)),
        can_edit=can_edit_marks(current_user, offering),
        can_review=can_review_offering(current_user, offering),
        is_owner=bool(current_user.teacher and offering.teacher_id == current_user.teacher.id),
        kinds=COMPONENT_KINDS, standard=STANDARD_COMPONENTS,
        announcements=Announcement.query.filter_by(offering_id=offering.id)
        .order_by(Announcement.created_at.desc()).all(),
    )


def _component_from_form(component):
    name = request.form.get("name", "").strip()[:60]
    kind = request.form.get("kind", "internal")
    max_marks = parse_decimal(request.form.get("max_marks"), low=1, high=1000)
    weightage = parse_decimal(request.form.get("weightage"), low=0, high=100)
    if not name or kind not in COMPONENT_KINDS or max_marks is None or weightage is None:
        return "Enter a name, type, maximum marks (1–1000) and weightage (0–100)."
    component.name, component.kind = name, kind
    component.max_marks, component.weightage = max_marks, weightage
    return None


@bp.route("/offerings/<int:offering_id>/components", methods=["POST"])
@role_required("teacher", "admin")
def add_component(offering_id):
    offering = get_offering_or_404(offering_id)
    if _editable(offering):
        component = AssessmentComponent(offering_id=offering.id,
                                        position=len(offering.components))
        error = _component_from_form(component)
        if error:
            flash(error, "error")
        else:
            db.session.add(component)
            audit.record("component.created", component, offering_id=offering.id,
                         name=component.name, weightage=component.weightage)
            db.session.commit()
            flash("Assessment component added.", "success")
    return redirect(url_for("teacher.offering", offering_id=offering.id))


@bp.route("/offerings/<int:offering_id>/components/standard", methods=["POST"])
@role_required("teacher", "admin")
def standard_components(offering_id):
    offering = get_offering_or_404(offering_id)
    if _editable(offering):
        if offering.components:
            flash("Remove the existing components first.", "error")
        else:
            for position, (name, kind, max_marks, weight) in enumerate(STANDARD_COMPONENTS):
                db.session.add(AssessmentComponent(offering=offering, name=name, kind=kind,
                                                   max_marks=max_marks, weightage=weight,
                                                   position=position))
            audit.record("component.standard_template", offering)
            db.session.commit()
            flash("Standard components added. Adjust them if needed.", "success")
    return redirect(url_for("teacher.offering", offering_id=offering.id))


@bp.route("/offerings/<int:offering_id>/components/<int:component_id>",
          methods=["POST"])
@role_required("teacher", "admin")
def update_component(offering_id, component_id):
    offering = get_offering_or_404(offering_id)
    component = db.session.get(AssessmentComponent, component_id)
    if component is None or component.offering_id != offering.id:
        abort(404)
    if _editable(offering):
        if request.form.get("delete"):
            audit.record("component.deleted", component, name=component.name)
            db.session.delete(component)
            db.session.commit()
            flash("Component deleted.", "success")
        else:
            before = (component.name, str(component.max_marks), str(component.weightage))
            error = _component_from_form(component)
            if error:
                db.session.rollback()
                flash(error, "error")
            else:
                audit.record("component.updated", component, before=before,
                             after=(component.name, str(component.max_marks),
                                    str(component.weightage)))
                db.session.commit()
                flash("Component updated.", "success")
    return redirect(url_for("teacher.offering", offering_id=offering.id))


# ---------------------------------------------------------------------------
# Marks entry
# ---------------------------------------------------------------------------

def _save_cell(enrollment, component, value, absent, matrix, changes):
    cell = matrix.get(enrollment.id, {}).get(component.id)
    new_marks = None if absent else value
    if cell is None:
        if new_marks is None and not absent:
            return
        cell = ComponentMark(enrollment=enrollment, component=component)
        db.session.add(cell)
        matrix.setdefault(enrollment.id, {})[component.id] = cell
    old = (cell.marks, cell.is_absent)
    if old[0] == new_marks and bool(old[1]) == bool(absent):
        return
    cell.marks, cell.is_absent = new_marks, bool(absent)
    cell.updated_by_id = current_user.id
    cell.updated_at = datetime.utcnow()
    changes.append({"roll_no": enrollment.student.roll_no, "component": component.name,
                    "old": None if old[0] is None else str(old[0]),
                    "old_absent": bool(old[1]),
                    "new": None if new_marks is None else str(new_marks),
                    "absent": bool(absent)})


@bp.route("/offerings/<int:offering_id>/marks", methods=["GET", "POST"])
@role_required("teacher", "admin")
def marks(offering_id):
    offering = get_offering_or_404(offering_id)
    components = list(offering.components)
    enrollments = sorted(offering.enrollments, key=lambda e: e.student.roll_no)

    if request.method == "POST":
        if not _editable(offering):
            return redirect(url_for("teacher.marks", offering_id=offering.id))
        matrix = results.marks_matrix(offering)
        errors, changes = [], []
        for e in enrollments:
            for c in components:
                raw = request.form.get(f"m-{e.id}-{c.id}", "").strip()
                absent = request.form.get(f"a-{e.id}-{c.id}") == "on"
                value = None
                if raw and not absent:
                    value = parse_decimal(raw, low=0, high=c.max_marks)
                    if value is None:
                        errors.append(f"{e.student.roll_no} / {c.name}: '{raw}' must be "
                                      f"between 0 and {c.max_marks}.")
                        continue
                _save_cell(e, c, value, absent, matrix, changes)
        if errors:
            db.session.rollback()
            for message in errors[:8]:
                flash(message, "error")
            if len(errors) > 8:
                flash(f"...and {len(errors) - 8} more errors. Nothing was saved.", "error")
        else:
            if changes:
                audit.record("marks.saved", offering, changes=changes[:200],
                             count=len(changes))
            db.session.commit()
            flash(f"Saved ({len(changes)} change{'s' if len(changes) != 1 else ''}).",
                  "success")
        return redirect(url_for("teacher.marks", offering_id=offering.id))

    matrix = results.marks_matrix(offering)
    live = results.provisional_results(offering)
    return render_template("teacher/marks.html", offering=offering, components=components,
                           enrollments=enrollments, matrix=matrix, live=live,
                           can_edit=can_edit_marks(current_user, offering),
                           weightage_total=float(results.weightage_total(offering)))


@bp.route("/offerings/<int:offering_id>/marks/template.xlsx")
@role_required("teacher", "admin")
def marks_template(offering_id):
    offering = get_offering_or_404(offering_id)
    components = list(offering.components)
    matrix = results.marks_matrix(offering)
    headers = ["roll_no", "name"] + [f"{c.name} (/{c.max_marks})" for c in components]
    rows = []
    for e in sorted(offering.enrollments, key=lambda e: e.student.roll_no):
        row = [e.student.roll_no, e.student.user.name]
        for c in components:
            cell = matrix.get(e.id, {}).get(c.id)
            row.append("AB" if cell and cell.is_absent else
                       (cell.marks if cell and cell.marks is not None else ""))
        rows.append(row)
    instructions = [["Fill marks in the component columns. Type AB for absent."],
                    ["Do not change roll_no or column headers."]]
    return spreadsheets.xlsx_response(
        f"marks-{offering.course.course_code}-{offering.id}.xlsx",
        [("Marks", headers, rows), ("Instructions", ["How to use"], instructions)])


@bp.route("/offerings/<int:offering_id>/marks/upload", methods=["POST"])
@role_required("teacher", "admin")
def marks_upload(offering_id):
    offering = get_offering_or_404(offering_id)
    if not _editable(offering):
        return redirect(url_for("teacher.marks", offering_id=offering.id))
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        flash("Choose a file to upload.", "error")
        return redirect(url_for("teacher.marks", offering_id=offering.id))
    try:
        table = spreadsheets.read_table(upload)
    except spreadsheets.SpreadsheetError as exc:
        flash(str(exc), "error")
        return redirect(url_for("teacher.marks", offering_id=offering.id))

    components = list(offering.components)
    column_for = {}
    for c in components:
        key = spreadsheets.normalise_header(f"{c.name} (/{c.max_marks})")
        alt = spreadsheets.normalise_header(c.name)
        column_for[c.id] = (key, alt)
    by_roll = {e.student.roll_no.lower(): e for e in offering.enrollments}
    matrix = results.marks_matrix(offering)
    errors, changes = [], []
    for record in table:
        roll = str(record.get("roll_no", "")).strip().lower()
        enrollment = by_roll.get(roll)
        if enrollment is None:
            errors.append(f"Line {record['_line']}: roll number '{roll}' is not enrolled.")
            continue
        for c in components:
            key, alt = column_for[c.id]
            if key in record:
                raw = record[key]
            elif alt in record:
                raw = record[alt]
            else:
                continue
            raw_text = str(raw).strip() if raw is not None else ""
            if raw_text == "":
                continue
            if raw_text.upper() in ("AB", "ABSENT"):
                _save_cell(enrollment, c, None, True, matrix, changes)
                continue
            value = parse_decimal(raw_text, low=0, high=c.max_marks)
            if value is None:
                errors.append(f"Line {record['_line']} / {c.name}: '{raw_text}' is invalid.")
                continue
            _save_cell(enrollment, c, value, False, matrix, changes)

    if errors:
        db.session.rollback()
        for message in errors[:10]:
            flash(message, "error")
        flash("Upload rejected — fix the errors and try again. Nothing was saved.", "error")
    else:
        audit.record("marks.uploaded", offering, filename=upload.filename,
                     count=len(changes), changes=changes[:200])
        db.session.commit()
        flash(f"Upload complete: {len(changes)} marks updated.", "success")
    return redirect(url_for("teacher.marks", offering_id=offering.id))


@bp.route("/offerings/<int:offering_id>/submit", methods=["POST"])
@role_required("teacher", "admin")
def submit_marks(offering_id):
    offering = get_offering_or_404(offering_id)
    if not _editable(offering):
        return redirect(url_for("teacher.offering", offering_id=offering.id))
    total = results.weightage_total(offering)
    filled, expected = results.completeness(offering)
    if not offering.components:
        flash("Add assessment components before submitting.", "error")
    elif total != 100:
        flash(f"Component weightages add up to {total}; they must total 100.", "error")
    elif not offering.enrollments:
        flash("No students are enrolled in this course.", "error")
    elif filled < expected:
        flash(f"Marks are incomplete ({filled} of {expected} entries). Fill every cell "
              "or mark the student absent.", "error")
    else:
        results.mark_offering_status(offering, "submitted")
        audit.record("marks.submitted", offering)
        dept = offering.department
        if dept and dept.hod:
            notify([dept.hod.user], f"Marks submitted for approval: {offering.label}",
                   url_for("hod.dashboard"))
        db.session.commit()
        flash("Marks submitted for HOD approval. They are now locked.", "success")
    return redirect(url_for("teacher.offering", offering_id=offering.id))


# ---------------------------------------------------------------------------
# Attendance
# ---------------------------------------------------------------------------

@bp.route("/offerings/<int:offering_id>/attendance", methods=["GET", "POST"])
@role_required("teacher", "admin")
def attendance(offering_id):
    offering = get_offering_or_404(offering_id)
    if request.method == "POST":
        held_on = parse_date(request.form.get("held_on")) or date.today()
        period = request.form.get("period", "1").strip()[:20] or "1"
        topic = request.form.get("topic", "").strip()[:200] or None
        existing = ClassSession.query.filter_by(offering_id=offering.id, held_on=held_on,
                                                period=period).first()
        if existing:
            flash("A class for that date and period already exists.", "error")
            return redirect(url_for("teacher.mark_attendance", offering_id=offering.id,
                                    session_id=existing.id))
        if held_on > date.today():
            flash("Attendance cannot be taken for a future date.", "error")
            return redirect(url_for("teacher.attendance", offering_id=offering.id))
        session = ClassSession(offering=offering, held_on=held_on, period=period,
                               topic=topic, created_by_id=current_user.id)
        db.session.add(session)
        db.session.flush()
        for e in offering.enrollments:
            db.session.add(AttendanceRecord(session=session, enrollment=e, status="present"))
        audit.record("attendance.session_created", session, offering_id=offering.id,
                     held_on=held_on)
        db.session.commit()
        return redirect(url_for("teacher.mark_attendance", offering_id=offering.id,
                                session_id=session.id))

    summary = attendance_svc.offering_summary(offering)
    threshold = current_app.config["ATTENDANCE_THRESHOLD"]
    students = sorted(offering.enrollments, key=lambda e: e.student.roll_no)
    sessions = sorted(offering.sessions, key=lambda s: (s.held_on, s.period), reverse=True)
    return render_template("teacher/attendance.html", offering=offering, summary=summary,
                           students=students, sessions=sessions, threshold=threshold,
                           session_percent=attendance_svc.session_percent,
                           today=date.today().isoformat())


@bp.route("/offerings/<int:offering_id>/attendance/<int:session_id>",
          methods=["GET", "POST"])
@role_required("teacher", "admin")
def mark_attendance(offering_id, session_id):
    offering = get_offering_or_404(offering_id)
    session = db.session.get(ClassSession, session_id)
    if session is None or session.offering_id != offering.id:
        abort(404)
    records = {r.enrollment_id: r for r in session.records}
    students = sorted(offering.enrollments, key=lambda e: e.student.roll_no)

    if request.method == "POST":
        if request.form.get("delete"):
            audit.record("attendance.session_deleted", session, held_on=session.held_on)
            db.session.delete(session)
            db.session.commit()
            flash("Class session deleted.", "success")
            return redirect(url_for("teacher.attendance", offering_id=offering.id))

        changed = 0
        for e in students:
            status = request.form.get(f"s-{e.id}", "present")
            if status not in ("present", "absent", "late", "excused"):
                status = "present"
            record = records.get(e.id)
            if record is None:
                record = AttendanceRecord(session=session, enrollment=e, status=status)
                db.session.add(record)
                changed += 1
            elif record.status != status:
                record.status = status
                changed += 1
        session.topic = request.form.get("topic", "").strip()[:200] or session.topic
        audit.record("attendance.marked", session, changed=changed)
        db.session.flush()

        threshold = current_app.config["ATTENDANCE_THRESHOLD"]
        summary = attendance_svc.offering_summary(offering)
        for e in students:
            s = summary.get(e.id)
            if s and s["sessions"] >= 5 and s["percent"] is not None \
                    and s["percent"] < threshold:
                notify_once(e.student.user,
                            f"Low attendance in {offering.course.course_code}: "
                            f"below {threshold}%",
                            url_for("student.attendance"))
        db.session.commit()
        flash(f"Attendance saved for {session.held_on:%d %b %Y}.", "success")
        return redirect(url_for("teacher.attendance", offering_id=offering.id))

    return render_template("teacher/mark_attendance.html", offering=offering,
                           session=session, students=students, records=records)


# ---------------------------------------------------------------------------
# Announcements
# ---------------------------------------------------------------------------

@bp.route("/offerings/<int:offering_id>/announce", methods=["POST"])
@role_required("teacher", "admin")
def announce(offering_id):
    offering = get_offering_or_404(offering_id)
    title = request.form.get("title", "").strip()[:150]
    body = request.form.get("body", "").strip()[:5000]
    if not title or not body:
        flash("Enter a title and message.", "error")
    else:
        a = Announcement(author_id=current_user.id, offering_id=offering.id,
                         audience="students", title=title, body=body)
        db.session.add(a)
        notify([e.student.user for e in offering.enrollments],
               f"{offering.course.course_code}: {title}",
               None)
        audit.record("announcement.created", a, offering_id=offering.id)
        db.session.commit()
        flash("Announcement posted to the class.", "success")
    return redirect(url_for("teacher.offering", offering_id=offering.id))


# ---------------------------------------------------------------------------
# Re-evaluation requests
# ---------------------------------------------------------------------------

def _reevaluation_query(teacher):
    from ..models import Course, Department
    hod_dept_ids = [d.id for d in Department.query.filter_by(hod_id=teacher.id)]
    q = (ReevaluationRequest.query
         .join(Enrollment, ReevaluationRequest.enrollment_id == Enrollment.id)
         .join(CourseOffering, Enrollment.offering_id == CourseOffering.id)
         .join(Course, CourseOffering.course_id == Course.id))
    condition = CourseOffering.teacher_id == teacher.id
    if hod_dept_ids:
        condition = db.or_(condition, Course.department_id.in_(hod_dept_ids))
    return q.filter(condition)


@bp.route("/reevaluations")
@role_required("teacher")
def reevaluations():
    teacher = _teacher()
    requests_ = _reevaluation_query(teacher).order_by(
        ReevaluationRequest.status != "pending", ReevaluationRequest.created_at.desc()).all()
    return render_template("teacher/reevaluations.html", requests=requests_)


@bp.route("/reevaluations/<int:request_id>", methods=["POST"])
@role_required("teacher", "admin")
def respond_reevaluation(request_id):
    req = db.session.get(ReevaluationRequest, request_id) or abort(404)
    offering = req.enrollment.offering
    if not (can_review_offering(current_user, offering) or
            (current_user.teacher and offering.teacher_id == current_user.teacher.id)):
        abort(403)
    status = request.form.get("status")
    response = request.form.get("response", "").strip()[:2000]
    if status not in ("approved", "rejected", "completed") or not response:
        flash("Choose an outcome and write a response.", "error")
    else:
        req.status, req.response = status, response
        req.resolved_by_id, req.resolved_at = current_user.id, datetime.utcnow()
        audit.record("reevaluation.resolved", req, status=status)
        notify([req.enrollment.student.user],
               f"Re-evaluation for {offering.course.course_code}: {status}",
               url_for("student.course", enrollment_id=req.enrollment_id))
        db.session.commit()
        flash("Response saved and the student notified.", "success")
    return redirect(request.referrer or url_for("teacher.reevaluations"))
