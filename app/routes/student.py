from datetime import datetime, timedelta

from flask import (
    Blueprint, Response, abort, current_app, flash, redirect, render_template, request, url_for,
)
from flask_login import current_user

from ..security import role_required
from ..extensions import db
from ..models import (
    AcademicTerm, Announcement, CourseFeedback, Enrollment,
    ReevaluationRequest,
)
from ..services import academics, activity, documents
from ..services.activity import notify
from ..utils import parse_date

bp = Blueprint("student", __name__)


def _student():
    student = current_user.student
    if student is None:
        abort(403)
    return student


def _own_enrollment(enrollment_id):
    enrollment = db.session.get(Enrollment, enrollment_id) or abort(404)
    if enrollment.student_id != _student().id:
        abort(404)
    return enrollment


def announcements_for_student(student, limit=5):
    offering_ids = [e.offering_id for e in academics.current_enrollments(student)]
    q = Announcement.query.filter(Announcement.audience.in_(("all", "students")))
    conditions = [db.and_(Announcement.offering_id.is_(None),
                          Announcement.department_id.is_(None))]
    if student.department_id:
        conditions.append(db.and_(Announcement.offering_id.is_(None),
                                  Announcement.department_id == student.department_id))
    if offering_ids:
        conditions.append(Announcement.offering_id.in_(offering_ids))
    return (q.filter(db.or_(*conditions))
            .order_by(Announcement.created_at.desc()).limit(limit).all())


@bp.route("/dashboard")
@role_required("student")
def dashboard():
    student = _student()
    terms = academics.term_results(student)
    current = academics.current_enrollments(student)
    threshold = current_app.config["ATTENDANCE_THRESHOLD"]
    current_rows = []
    for e in current:
        summary = academics.enrollment_summary(e)
        current_rows.append({"enrollment": e, "attendance": summary,
                             "low": summary["percent"] is not None
                             and summary["percent"] < threshold})
    overall = academics.student_overall(student, current)
    last_sgpa = list(terms.values())[-1]["sgpa"] if terms else None

    return render_template(
        "student/dashboard.html",
        student=student,
        cgpa=academics.cgpa(student),
        last_sgpa=last_sgpa,
        backlogs=academics.backlogs(student),
        credits=academics.credits_earned(student),
        current_rows=current_rows,
        overall_attendance=overall,
        threshold=threshold,
        term=AcademicTerm.current(),
        announcements=announcements_for_student(student),
        trend=[{"label": t.name, "value": b["sgpa"]} for t, b in terms.items()],
    )


@bp.route("/results")
@role_required("student")
def results_page():
    student = _student()
    return render_template(
        "student/results.html",
        student=student,
        terms=academics.term_results(student),
        cgpa=academics.cgpa(student),
        backlogs=academics.backlogs(student),
        credits=academics.credits_earned(student),
    )


@bp.route("/courses/<int:enrollment_id>")
@role_required("student")
def course(enrollment_id):
    enrollment = _own_enrollment(enrollment_id)
    offering = enrollment.offering
    window = current_app.config["REEVALUATION_WINDOW_DAYS"]
    can_request = (offering.is_published and offering.published_at and
                   datetime.utcnow() <= offering.published_at + timedelta(days=window))
    requests_ = (ReevaluationRequest.query.filter_by(enrollment_id=enrollment.id)
                 .order_by(ReevaluationRequest.created_at.desc()).all())
    feedback = CourseFeedback.query.filter_by(offering_id=offering.id,
                                              student_id=enrollment.student_id).first()
    sessions = []
    by_session = {r.session_id: r.status for r in enrollment.attendance}
    for s in offering.sessions:
        sessions.append({"session": s, "status": by_session.get(s.id)})
    return render_template(
        "student/course.html",
        enrollment=enrollment, offering=offering,
        components=academics.visible_component_marks(enrollment),
        attendance=academics.enrollment_summary(enrollment),
        sessions=sessions,
        can_request=can_request and not any(r.status == "pending" for r in requests_),
        requests=requests_, feedback=feedback, window=window,
        announcements=Announcement.query.filter_by(offering_id=offering.id)
        .order_by(Announcement.created_at.desc()).all(),
    )


@bp.route("/attendance")
@role_required("student")
def attendance():
    student = _student()
    threshold = current_app.config["ATTENDANCE_THRESHOLD"]
    rows = []
    for e in academics.current_enrollments(student):
        summary = academics.enrollment_summary(e)
        rows.append({"enrollment": e, "summary": summary,
                     "low": summary["percent"] is not None and summary["percent"] < threshold})
    return render_template("student/attendance.html", rows=rows, threshold=threshold,
                           overall=academics.student_overall(
                               student, [r["enrollment"] for r in rows]),
                           term=AcademicTerm.current())


@bp.route("/gradecard/<int:term_id>.pdf")
@role_required("student")
def grade_card(term_id):
    student = _student()
    terms = academics.term_results(student)
    match = next(((t, b) for t, b in terms.items() if t.id == term_id), None)
    if match is None:
        abort(404)
    data = documents.grade_card(current_app.config["INSTITUTION_NAME"], student, *match)
    return Response(data, mimetype="application/pdf", headers={
        "Content-Disposition":
            f'attachment; filename="gradecard-{student.roll_no}-{term_id}.pdf"'})


@bp.route("/transcript.pdf")
@role_required("student")
def transcript():
    student = _student()
    data = documents.transcript(current_app.config["INSTITUTION_NAME"], student,
                          academics.term_results(student), academics.cgpa(student),
                          academics.credits_earned(student), len(academics.backlogs(student)))
    return Response(data, mimetype="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="transcript-{student.roll_no}.pdf"'})


@bp.route("/courses/<int:enrollment_id>/reevaluation", methods=["POST"])
@role_required("student")
def request_reevaluation(enrollment_id):
    enrollment = _own_enrollment(enrollment_id)
    offering = enrollment.offering
    reason = request.form.get("reason", "").strip()
    window = current_app.config["REEVALUATION_WINDOW_DAYS"]

    if not offering.is_published or not offering.published_at or \
            datetime.utcnow() > offering.published_at + timedelta(days=window):
        flash("Re-evaluation requests are closed for this course.", "error")
    elif len(reason) < 10:
        flash("Please explain the reason (at least 10 characters).", "error")
    elif ReevaluationRequest.query.filter_by(enrollment_id=enrollment.id,
                                             status="pending").first():
        flash("You already have a pending request for this course.", "error")
    else:
        req = ReevaluationRequest(enrollment_id=enrollment.id, reason=reason[:2000])
        db.session.add(req)
        activity.record("reevaluation.requested", req, enrollment_id=enrollment.id)
        recipients = []
        if offering.teacher:
            recipients.append(offering.teacher.user)
        dept = offering.department
        if dept and dept.hod:
            recipients.append(dept.hod.user)
        notify(recipients,
               f"Re-evaluation requested by {current_user.name} for "
               f"{offering.course.course_code}", url_for("teacher.reevaluations"))
        db.session.commit()
        flash("Re-evaluation request submitted.", "success")
    return redirect(url_for("student.course", enrollment_id=enrollment.id))


@bp.route("/courses/<int:enrollment_id>/feedback", methods=["POST"])
@role_required("student")
def submit_feedback(enrollment_id):
    enrollment = _own_enrollment(enrollment_id)
    rating = request.form.get("rating", type=int)
    comment = request.form.get("comment", "").strip()[:2000]
    if rating is None or not 1 <= rating <= 5:
        flash("Choose a rating from 1 to 5.", "error")
        return redirect(url_for("student.course", enrollment_id=enrollment.id))
    feedback = CourseFeedback.query.filter_by(offering_id=enrollment.offering_id,
                                              student_id=enrollment.student_id).first()
    if feedback is None:
        feedback = CourseFeedback(offering_id=enrollment.offering_id,
                                  student_id=enrollment.student_id)
        db.session.add(feedback)
    feedback.rating = rating
    feedback.comment = comment or None
    db.session.commit()
    flash("Thank you for your feedback.", "success")
    return redirect(url_for("student.course", enrollment_id=enrollment.id))


@bp.route("/profile", methods=["GET", "POST"])
@role_required("student")
def profile():
    student = _student()
    if request.method == "POST":
        student.phone = request.form.get("phone", "").strip()[:20] or None
        student.guardian_name = request.form.get("guardian_name", "").strip()[:100] or None
        student.guardian_phone = request.form.get("guardian_phone", "").strip()[:20] or None
        student.address = request.form.get("address", "").strip()[:255] or None
        dob = request.form.get("date_of_birth", "").strip()
        if dob:
            parsed = parse_date(dob)
            if parsed is None:
                flash("Enter the date of birth as YYYY-MM-DD.", "error")
                return redirect(url_for("student.profile"))
            student.date_of_birth = parsed
        activity.record("student.profile_updated", student)
        db.session.commit()
        flash("Profile updated.", "success")
        return redirect(url_for("student.profile"))
    return render_template("student/profile.html", student=student)
