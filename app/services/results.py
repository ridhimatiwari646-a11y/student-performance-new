"""Results: marks matrices, result snapshots, SGPA / CGPA / backlogs."""
from collections import OrderedDict
from datetime import datetime

from ..extensions import db
from ..models import (
    AcademicTerm, ComponentMark, CourseOffering, Enrollment,
)
from . import grading


# ---------------------------------------------------------------------------
# Offering level
# ---------------------------------------------------------------------------

def marks_matrix(offering):
    """{enrollment_id: {component_id: ComponentMark}} for one offering."""
    matrix = {e.id: {} for e in offering.enrollments}
    rows = (ComponentMark.query
            .join(Enrollment, ComponentMark.enrollment_id == Enrollment.id)
            .filter(Enrollment.offering_id == offering.id).all())
    for mark in rows:
        matrix.setdefault(mark.enrollment_id, {})[mark.component_id] = mark
    return matrix


def enrollment_percent(enrollment, components, matrix):
    cells = matrix.get(enrollment.id, {})
    parts = []
    for c in components:
        cell = cells.get(c.id)
        parts.append((cell.marks if cell else None, c.max_marks, c.weightage,
                      cell.is_absent if cell else False))
    return grading.weighted_percent(parts)


def provisional_results(offering, scheme=None):
    """Live results (not stored) for every enrollment in an offering."""
    scheme = scheme or grading.load_scheme()
    components = list(offering.components)
    matrix = marks_matrix(offering)
    results = {}
    for e in offering.enrollments:
        percent = enrollment_percent(e, components, matrix)
        boundary = grading.grade_for(percent, scheme)
        results[e.id] = {"percent": percent, "grade": boundary.grade,
                         "grade_point": boundary.grade_point,
                         "passed": boundary.is_pass}
    return results


def snapshot_results(offering):
    """Store final percent/grade on each enrollment (on approval)."""
    for enrollment_id, r in provisional_results(offering).items():
        e = db.session.get(Enrollment, enrollment_id)
        e.final_percent = r["percent"]
        e.grade = r["grade"]
        e.grade_point = r["grade_point"]
        e.passed = r["passed"]


def clear_results(offering):
    for e in offering.enrollments:
        e.final_percent = e.grade = e.grade_point = e.passed = None


def weightage_total(offering):
    return sum(grading.D(c.weightage) for c in offering.components)


def completeness(offering):
    """(cells filled, cells expected) for the marks grid."""
    components = list(offering.components)
    expected = len(components) * len(offering.enrollments)
    if not expected:
        return 0, 0
    filled = (ComponentMark.query
              .join(Enrollment, ComponentMark.enrollment_id == Enrollment.id)
              .filter(Enrollment.offering_id == offering.id)
              .filter(db.or_(ComponentMark.marks.isnot(None),
                             ComponentMark.is_absent.is_(True)))
              .count())
    return filled, expected


# ---------------------------------------------------------------------------
# Student level
# ---------------------------------------------------------------------------

def published_enrollments(student):
    return (Enrollment.query
            .join(CourseOffering, Enrollment.offering_id == CourseOffering.id)
            .join(AcademicTerm, CourseOffering.term_id == AcademicTerm.id)
            .filter(Enrollment.student_id == student.id,
                    CourseOffering.marks_status == "published")
            .order_by(AcademicTerm.start_date.is_(None), AcademicTerm.start_date,
                      AcademicTerm.id)
            .all())


def term_results(student):
    """Ordered {term: {"rows": [...], "sgpa": x, "credits": n}} of published results."""
    terms = OrderedDict()
    for e in published_enrollments(student):
        term = e.offering.term
        bucket = terms.setdefault(term, {"rows": [], "sgpa": 0.0, "credits": 0,
                                         "earned": 0})
        bucket["rows"].append(e)
    for term, bucket in terms.items():
        bucket["rows"].sort(key=lambda e: e.offering.course.course_code)
        bucket["sgpa"] = grading.gpa(
            (e.grade_point, e.offering.course.credits) for e in bucket["rows"])
        bucket["credits"] = sum(e.offering.course.credits for e in bucket["rows"])
        bucket["earned"] = sum(e.offering.course.credits for e in bucket["rows"]
                               if e.passed)
    return terms


def latest_attempts(student):
    """Latest published attempt per course (for CGPA and backlogs)."""
    latest = {}
    for e in published_enrollments(student):  # ordered oldest -> newest
        latest[e.offering.course_id] = e
    return latest


def cgpa(student):
    return grading.gpa((e.grade_point, e.offering.course.credits)
                       for e in latest_attempts(student).values())


def backlogs(student):
    return [e for e in latest_attempts(student).values() if e.passed is False]


def credits_earned(student):
    return sum(e.offering.course.credits for e in latest_attempts(student).values()
               if e.passed)


def current_enrollments(student, term=None):
    term = term or AcademicTerm.current()
    if term is None:
        return []
    return (Enrollment.query
            .join(CourseOffering, Enrollment.offering_id == CourseOffering.id)
            .filter(Enrollment.student_id == student.id,
                    CourseOffering.term_id == term.id)
            .all())


def visible_component_marks(enrollment):
    """Component marks a student may see.

    Internal marks are shown as soon as they are entered; external marks only
    after publication.
    """
    offering = enrollment.offering
    cells = {m.component_id: m for m in enrollment.component_marks}
    rows = []
    for c in offering.components:
        cell = cells.get(c.id)
        hidden = c.kind == "external" and not offering.is_published
        rows.append({"component": c, "mark": None if hidden else cell,
                     "hidden": hidden})
    return rows


def required_for_target(enrollment, target_percent):
    """What-if: average % needed in the remaining (unmarked) components.

    Returns None when nothing remains, or a percentage (may exceed 100,
    meaning the target is out of reach).
    """
    offering = enrollment.offering
    cells = {m.component_id: m for m in enrollment.component_marks}
    total_weight = sum(grading.D(c.weightage) for c in offering.components)
    if not total_weight:
        return None
    secured = grading.D(0)
    remaining = grading.D(0)
    for c in offering.components:
        cell = cells.get(c.id)
        visible = not (c.kind == "external" and not offering.is_published)
        if cell is not None and visible and (cell.marks is not None or cell.is_absent):
            if cell.marks is not None and not cell.is_absent:
                secured += grading.D(cell.marks) / grading.D(c.max_marks) * grading.D(c.weightage)
        else:
            remaining += grading.D(c.weightage)
    if remaining == 0:
        return None
    needed_points = grading.D(target_percent) * total_weight / 100 - secured
    return float(grading.q2(max(needed_points, 0) / remaining * 100))


def mark_offering_status(offering, status, user=None, note=None):
    now = datetime.utcnow()
    offering.marks_status = status
    if status == "draft":
        offering.submitted_at = offering.approved_at = offering.published_at = None
        offering.approved_by_id = None
        clear_results(offering)
    elif status == "submitted":
        offering.submitted_at = now
    elif status == "approved":
        offering.approved_at = now
        offering.approved_by_id = user.id if user else None
        snapshot_results(offering)
    elif status == "published":
        if offering.approved_at is None:
            offering.approved_at = now
            snapshot_results(offering)
        offering.published_at = now
    if note is not None:
        offering.review_note = note or None
