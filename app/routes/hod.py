"""Head of Department: approve marks, assign teachers, department overview."""
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from ..security import can_review_offering, get_offering_or_404, hod_required
from ..extensions import db
from ..models import AcademicTerm, CourseOffering, Department, Teacher
from ..services import academics, activity, analytics
from ..services.activity import notify

bp = Blueprint("hod", __name__)


def _departments():
    if current_user.is_admin:
        return Department.query.order_by(Department.name).all()
    return current_user.hod_departments


@bp.route("/dashboard")
@hod_required
def dashboard():
    departments = _departments()
    if not departments:
        abort(403)
    dept_id = request.args.get("department_id", type=int) or departments[0].id
    department = next((d for d in departments if d.id == dept_id), departments[0])
    terms = AcademicTerm.ordered()
    current = AcademicTerm.current()
    term_id = request.args.get("term_id", type=int) or (current.id if current else None)
    term = next((t for t in terms if t.id == term_id), current)

    offerings = analytics._department_offerings_query(department)
    if term:
        offerings = offerings.filter(CourseOffering.term_id == term.id)
    offerings = offerings.order_by(CourseOffering.marks_status != "submitted",
                                   CourseOffering.id).all()
    rows = []
    for o in offerings:
        filled, expected = academics.completeness(o)
        rows.append({"offering": o, "filled": filled, "expected": expected,
                     "students": len(o.enrollments)})
    teachers = (Teacher.query.filter_by(department_id=department.id).all()
                or Teacher.query.all())
    return render_template("hod/dashboard.html", departments=departments,
                           department=department, terms=terms, term=term, rows=rows,
                           teachers=sorted(teachers, key=lambda t: t.user.name),
                           pending=sum(1 for r in rows
                                       if r["offering"].marks_status == "submitted"))


@bp.route("/offerings/<int:offering_id>/review", methods=["POST"])
@hod_required
def review(offering_id):
    offering = get_offering_or_404(offering_id, check=can_review_offering)
    decision = request.form.get("decision")
    note = request.form.get("note", "").strip()[:500]
    teacher_user = offering.teacher.user if offering.teacher else None

    if decision == "approve" and offering.marks_status == "submitted":
        academics.mark_offering_status(offering, "approved", user=current_user, note=note)
        activity.record("marks.approved", offering, note=note)
        if teacher_user:
            notify([teacher_user], f"Marks approved: {offering.label}",
                   url_for("teacher.offering", offering_id=offering.id))
        flash("Marks approved. Results are ready for publication by the exam cell.",
              "success")
    elif decision == "return" and offering.marks_status in ("submitted", "approved"):
        if not note:
            flash("Add a note explaining what needs to change.", "error")
            return redirect(request.referrer or url_for("hod.dashboard"))
        academics.mark_offering_status(offering, "draft", note=note)
        activity.record("marks.returned", offering, note=note)
        if teacher_user:
            notify([teacher_user], f"Marks returned for correction: {offering.label}",
                   url_for("teacher.offering", offering_id=offering.id))
        flash("Marks unlocked and returned to the teacher.", "success")
    else:
        flash("That action is not available for the current status.", "error")
    db.session.commit()
    return redirect(request.referrer or url_for("hod.dashboard"))


@bp.route("/offerings/<int:offering_id>/assign", methods=["POST"])
@hod_required
def assign_teacher(offering_id):
    offering = get_offering_or_404(offering_id, check=can_review_offering)
    teacher_id = request.form.get("teacher_id", type=int)
    teacher = db.session.get(Teacher, teacher_id) if teacher_id else None
    old = offering.teacher.user.name if offering.teacher else None
    offering.teacher = teacher
    activity.record("offering.teacher_assigned", offering, old=old,
                 new=teacher.user.name if teacher else None)
    if teacher:
        notify([teacher.user], f"You have been assigned to teach {offering.label}",
               url_for("teacher.offering", offering_id=offering.id))
    db.session.commit()
    flash("Teacher assignment updated.", "success")
    return redirect(request.referrer or url_for("hod.dashboard"))
