"""Grading: turning component marks into a percentage, grade and grade point.

The grading scheme (grade boundaries) is stored in the `grade_boundaries`
table and editable by admins. DEFAULT_SCHEME is used when the table is empty.
Functions here are pure (no Flask request needed) so they are easy to test.
"""
from collections import namedtuple
from decimal import ROUND_HALF_UP, Decimal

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


# --- small helpers kept from the first version -----------------------------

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
