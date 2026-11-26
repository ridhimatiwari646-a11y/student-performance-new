"""Grade calculations, kept free of Flask/database code so they are easy to test.

This is the simplified scheme the project has used so far. Phase 1 replaces
it with a configurable grading scheme stored in the database.
"""
from decimal import Decimal

PASS_MARK = 40
MAX_MARKS = 100

# (minimum marks, grade points), highest first.
GRADE_POINTS = (
    (90, 10),
    (80, 9),
    (70, 8),
    (60, 7),
    (50, 6),
    (40, 5),
)


def grade_point(marks):
    marks = Decimal(str(marks))
    for threshold, points in GRADE_POINTS:
        if marks >= threshold:
            return points
    return 0


def is_pass(marks):
    return Decimal(str(marks)) >= PASS_MARK


def percentage(marks_list):
    """Average percentage across courses, each marked out of MAX_MARKS."""
    marks_list = [Decimal(str(m)) for m in marks_list]
    if not marks_list:
        return 0.0
    total = sum(marks_list)
    return round(float(total / (len(marks_list) * MAX_MARKS) * 100), 2)


def sgpa(records):
    """Credit-weighted grade point average.

    `records` is an iterable of (marks, credits) pairs.
    """
    weighted = 0
    total_credits = 0
    for marks, credits in records:
        credits = int(credits)
        weighted += grade_point(marks) * credits
        total_credits += credits
    if not total_credits:
        return 0.0
    return round(weighted / total_credits, 2)


def average(marks_list):
    marks_list = [Decimal(str(m)) for m in marks_list]
    if not marks_list:
        return None
    return round(float(sum(marks_list) / len(marks_list)), 2)
