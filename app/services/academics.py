"""Academic rules: grading scheme, results (SGPA/CGPA/backlogs) and attendance.

Pure, testable logic used by every role's pages.
"""
from collections import namedtuple, OrderedDict, defaultdict
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from ..extensions import db
from ..models import (
    AcademicTerm,
    ComponentMark,
    CourseOffering,
    Enrollment,
    AttendanceRecord,
    ClassSession,
)


# ==========================================================================
# grading: Grading: turning component marks into a percentage, grade and grade point.
# ==========================================================================

Boundary = namedtuple("Boundary", "grade min_percent grade_point is_pass")


DEFAULT_SCHEME = (
    Boundary("O", Decimal(90), Decimal(10), True),
    Boundary("A+", Decimal(80), Decimal(9), True),
    Boundary("A", Decimal(70), Decimal(8), True),
    Boundary("B+", Decimal(60), Decimal(7), True),
    Boundary("B", Decimal(50), Decimal(6), True),
    Boundary("C", Decimal(40), Decimal(5), True),
    Boundary("F", Decimal(0), Decimal(0), False),
)


PASS_MARK = 40


MAX_MARKS = 100


TWO = Decimal("0.01")


def D(value):
    return value if isinstance(value, Decimal) else Decimal(str(value))


def q2(value):
    return D(value).quantize(TWO, rounding=ROUND_HALF_UP)


def load_scheme():
    """Grade boundaries from the database, highest first."""
    from ..models import GradeBoundary
    rows = GradeBoundary.query.order_by(GradeBoundary.min_percent.desc()).all()
    if not rows:
        return DEFAULT_SCHEME
    return tuple(Boundary(r.grade, D(r.min_percent), D(r.grade_point), r.is_pass)
                 for r in rows)


def grade_for(percent, scheme=DEFAULT_SCHEME):
    percent = D(percent)
    for boundary in sorted(scheme, key=lambda b: b.min_percent, reverse=True):
        if percent >= boundary.min_percent:
            return boundary
    lowest = min(scheme, key=lambda b: b.min_percent)
    return Boundary(lowest.grade, lowest.min_percent, Decimal(0), False)


def weighted_percent(parts):
    """Final percentage from components.

    `parts` is an iterable of (obtained or None, max_marks, weightage, is_absent).
    Missing or absent marks count as zero. Weightages are normalised, so they
    do not have to add up to exactly 100.
    """
    total_weight = Decimal(0)
    score = Decimal(0)
    for obtained, max_marks, weightage, is_absent in parts:
        max_marks, weightage = D(max_marks), D(weightage)
        if max_marks <= 0 or weightage <= 0:
            continue
        total_weight += weightage
        if obtained is not None and not is_absent:
            score += min(D(obtained), max_marks) / max_marks * weightage
    if total_weight == 0:
        return Decimal(0)
    return q2(score / total_weight * 100)


def gpa(records):
    """Credit-weighted grade point average. records: (grade_point, credits)."""
    weighted = Decimal(0)
    credits_total = 0
    for points, credits in records:
        if points is None:
            continue
        weighted += D(points) * int(credits)
        credits_total += int(credits)
    if not credits_total:
        return 0.0
    return float(q2(weighted / credits_total))


def grade_point(marks):
    return int(grade_for(marks).grade_point)


def is_pass(marks, scheme=DEFAULT_SCHEME):
    return grade_for(marks, scheme).is_pass


def percentage(marks_list):
    marks_list = [D(m) for m in marks_list]
    if not marks_list:
        return 0.0
    return float(q2(sum(marks_list) / (len(marks_list) * MAX_MARKS) * 100))


def sgpa(records):
    """records: (marks out of 100, credits)."""
    return gpa((grade_for(m).grade_point, c) for m, c in records)


def average(marks_list):
    marks_list = [D(m) for m in marks_list]
    if not marks_list:
        return None
    return float(q2(sum(marks_list) / len(marks_list)))


# ==========================================================================
# results: Results: marks matrices, result snapshots, SGPA / CGPA / backlogs.
# ==========================================================================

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
    return weighted_percent(parts)


def provisional_results(offering, scheme=None):
    """Live results (not stored) for every enrollment in an offering."""
    scheme = scheme or load_scheme()
    components = list(offering.components)
    matrix = marks_matrix(offering)
    results = {}
    for e in offering.enrollments:
        percent = enrollment_percent(e, components, matrix)
        boundary = grade_for(percent, scheme)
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
    return sum(D(c.weightage) for c in offering.components)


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
        bucket["sgpa"] = gpa(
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
    return gpa((e.grade_point, e.offering.course.credits)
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
    total_weight = sum(D(c.weightage) for c in offering.components)
    if not total_weight:
        return None
    secured = D(0)
    remaining = D(0)
    for c in offering.components:
        cell = cells.get(c.id)
        visible = not (c.kind == "external" and not offering.is_published)
        if cell is not None and visible and (cell.marks is not None or cell.is_absent):
            if cell.marks is not None and not cell.is_absent:
                secured += D(cell.marks) / D(c.max_marks) * D(c.weightage)
        else:
            remaining += D(c.weightage)
    if remaining == 0:
        return None
    needed_points = D(target_percent) * total_weight / 100 - secured
    return float(q2(max(needed_points, 0) / remaining * 100))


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


# ==========================================================================
# attendance: Attendance calculations.
# ==========================================================================

def _percent(attended, counted):
    if not counted:
        return None
    return round(attended / counted * 100, 1)


def summarise(statuses):
    counts = defaultdict(int)
    for status in statuses:
        counts[status] += 1
    counted = counts["present"] + counts["late"] + counts["absent"]
    attended = counts["present"] + counts["late"]
    return {"present": counts["present"], "late": counts["late"],
            "absent": counts["absent"], "excused": counts["excused"],
            "sessions": counted + counts["excused"],
            "percent": _percent(attended, counted)}


def enrollment_summary(enrollment):
    return summarise(r.status for r in enrollment.attendance)


def offering_summary(offering):
    """{enrollment_id: summary} for one offering, in one query."""
    rows = (db.session.query(AttendanceRecord.enrollment_id, AttendanceRecord.status)
            .join(ClassSession, AttendanceRecord.session_id == ClassSession.id)
            .filter(ClassSession.offering_id == offering.id).all())
    grouped = defaultdict(list)
    for enrollment_id, status in rows:
        grouped[enrollment_id].append(status)
    return {e.id: summarise(grouped.get(e.id, [])) for e in offering.enrollments}


def student_overall(student, enrollments=None):
    enrollments = enrollments if enrollments is not None else student.enrollments
    statuses = []
    for e in enrollments:
        statuses.extend(r.status for r in e.attendance)
    return summarise(statuses)


def session_percent(session):
    s = summarise(r.status for r in session.records)
    return s["percent"]


def offering_attendance_percent(offering):
    rows = (db.session.query(AttendanceRecord.status)
            .join(ClassSession, AttendanceRecord.session_id == ClassSession.id)
            .filter(ClassSession.offering_id == offering.id).all())
    return summarise(r[0] for r in rows)["percent"]


def enrollments_for(offering):
    return (Enrollment.query.filter_by(offering_id=offering.id).all())
