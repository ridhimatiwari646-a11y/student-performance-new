"""Attendance calculations.

Attendance % = (present + late) / (sessions marked - excused) * 100
"""
from collections import defaultdict

from ..extensions import db
from ..models import AttendanceRecord, ClassSession, Enrollment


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
