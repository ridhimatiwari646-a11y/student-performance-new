"""Analytics: statistics and data bundles behind the analytics dashboards.

Privacy rule: functions that return data for a student view only expose that
student's own records plus anonymous aggregates (averages, distributions).
"""
import statistics
from collections import OrderedDict, defaultdict

from flask import current_app

from ..extensions import db
from ..models import (
    AcademicTerm, AttendanceRecord, Batch, ClassSession, Course, CourseOffering,
    Department, Enrollment, Program, Student, Teacher, User,
)
from . import attendance as attendance_svc
from . import grading, results


# ---------------------------------------------------------------------------
# Generic statistics
# ---------------------------------------------------------------------------

def describe(values, pass_mark=None):
    values = [float(v) for v in values if v is not None]
    if not values:
        return {"count": 0, "mean": None, "median": None, "min": None, "max": None,
                "stdev": None, "pass_rate": None}
    out = {
        "count": len(values),
        "mean": round(statistics.mean(values), 2),
        "median": round(statistics.median(values), 2),
        "min": round(min(values), 2),
        "max": round(max(values), 2),
        "stdev": round(statistics.pstdev(values), 2) if len(values) > 1 else 0.0,
        "pass_rate": None,
    }
    if pass_mark is not None:
        out["pass_rate"] = round(sum(v >= pass_mark for v in values) / len(values) * 100, 1)
    return out


def histogram(values, bins=10, low=0, high=100):
    width = (high - low) / bins
    counts = [0] * bins
    for v in values:
        if v is None:
            continue
        index = int((float(v) - low) // width)
        counts[min(max(index, 0), bins - 1)] += 1
    return [{"label": f"{int(low + i * width)}–{int(low + (i + 1) * width)}",
             "value": counts[i]} for i in range(bins)]


def grade_distribution(grades, scheme):
    order = [b.grade for b in sorted(scheme, key=lambda b: b.min_percent, reverse=True)]
    counts = OrderedDict((g, 0) for g in order)
    for g in grades:
        if g in counts:
            counts[g] += 1
    return [{"label": g, "value": c} for g, c in counts.items()]


def percentile_rank(value, values):
    values = [v for v in values if v is not None]
    if value is None or not values:
        return None
    below = sum(v < value for v in values)
    equal = sum(v == value for v in values)
    return round((below + 0.5 * equal) / len(values) * 100, 1)


def risk_assessment(attendance_percent, internal_percent, threshold=75):
    """Simple, explainable early-warning score from 0 (safe) to 100 (high risk)."""
    reasons = []
    score = 0.0
    if attendance_percent is not None:
        if attendance_percent < threshold:
            gap = (threshold - attendance_percent) / threshold
            score += 45 * min(gap * 2.5, 1)
            reasons.append(f"attendance {attendance_percent:.0f}%")
    if internal_percent is not None:
        if internal_percent < 50:
            gap = (50 - internal_percent) / 50
            score += 55 * min(gap * 1.6, 1)
            reasons.append(f"internal marks {internal_percent:.0f}%")
    score = round(min(score, 100))
    level = "high" if score >= 50 else "medium" if score >= 25 else "low"
    return {"score": score, "level": level, "reasons": reasons}


# ---------------------------------------------------------------------------
# Course offering (teacher / HOD / admin)
# ---------------------------------------------------------------------------

def _internal_percent(enrollment, components, matrix):
    internal = [c for c in components if c.kind == "internal"]
    cells = matrix.get(enrollment.id, {})
    marked = [c for c in internal if c.id in cells and
              (cells[c.id].marks is not None or cells[c.id].is_absent)]
    if not marked:
        return None
    parts = [(cells[c.id].marks, c.max_marks, c.weightage, cells[c.id].is_absent)
             for c in marked]
    return float(grading.weighted_percent(parts))


def offering_rows(offering, scheme=None):
    """One row per enrolled student with marks, result, attendance and risk."""
    scheme = scheme or grading.load_scheme()
    components = list(offering.components)
    matrix = results.marks_matrix(offering)
    live = results.provisional_results(offering, scheme)
    att = attendance_svc.offering_summary(offering)
    threshold = current_app.config.get("ATTENDANCE_THRESHOLD", 75)
    rows = []
    for e in offering.enrollments:
        if e.final_percent is not None:
            percent, grade, gp, passed = (float(e.final_percent), e.grade,
                                          float(e.grade_point), e.passed)
        else:
            r = live[e.id]
            percent, grade, gp, passed = (float(r["percent"]), r["grade"],
                                          float(r["grade_point"]), r["passed"])
        internal = _internal_percent(e, components, matrix)
        a = att.get(e.id, {})
        rows.append({
            "enrollment": e, "student": e.student, "name": e.student.user.name,
            "roll_no": e.student.roll_no, "percent": percent, "grade": grade,
            "grade_point": gp, "passed": passed, "internal": internal,
            "attendance": a.get("percent"),
            "risk": risk_assessment(a.get("percent"), internal, threshold),
            "cells": matrix.get(e.id, {}),
        })
    rows.sort(key=lambda r: r["roll_no"])
    return rows


def offering_analytics(offering):
    scheme = grading.load_scheme()
    rows = offering_rows(offering, scheme)
    percents = [r["percent"] for r in rows]
    pass_mark = float(min((b.min_percent for b in scheme if b.is_pass), default=40))

    component_stats = []
    for c in offering.components:
        values = []
        for r in rows:
            cell = r["cells"].get(c.id)
            if cell is not None and (cell.marks is not None or cell.is_absent):
                values.append(0.0 if cell.is_absent or cell.marks is None
                              else float(cell.marks) / float(c.max_marks) * 100)
        d = describe(values)
        component_stats.append({"label": c.name, "value": d["mean"] or 0,
                                "count": d["count"], "kind": c.kind,
                                "max_marks": float(c.max_marks),
                                "weightage": float(c.weightage)})

    ranked = sorted(rows, key=lambda r: r["percent"], reverse=True)
    at_risk = sorted([r for r in rows if r["risk"]["level"] != "low"],
                     key=lambda r: r["risk"]["score"], reverse=True)

    # Other sections of the same course in the same term.
    sections = []
    siblings = CourseOffering.query.filter_by(course_id=offering.course_id,
                                              term_id=offering.term_id).all()
    for o in siblings:
        values = [r["percent"] for r in offering_rows(o, scheme)] if o.id != offering.id \
            else percents
        sections.append({"label": o.batch.name if o.batch else "Open",
                         "value": describe(values)["mean"] or 0,
                         "highlight": o.id == offering.id,
                         "note": "this section" if o.id == offering.id else None})

    # Same course in earlier terms (published only).
    history = []
    for o in (CourseOffering.query.filter_by(course_id=offering.course_id,
                                             marks_status="published")
              .join(AcademicTerm).order_by(AcademicTerm.start_date).all()):
        vals = [float(e.final_percent) for e in o.enrollments if e.final_percent is not None]
        if vals:
            history.append({"label": f"{o.term.name}" + (f" ({o.batch.section})" if o.batch else ""),
                            "value": describe(vals)["mean"]})

    feedback = [f for f in offering_feedback(offering)]
    return {
        "rows": rows,
        "summary": describe(percents, pass_mark),
        "histogram": histogram(percents),
        "grades": grade_distribution([r["grade"] for r in rows], scheme),
        "components": component_stats,
        "top": ranked[:10],
        "bottom": list(reversed(ranked[-10:])) if len(ranked) > 10 else [],
        "at_risk": at_risk,
        "scatter": [{"x": r["attendance"], "y": r["percent"], "label": r["roll_no"]}
                    for r in rows if r["attendance"] is not None],
        "sections": sections,
        "history": history,
        "attendance_avg": attendance_svc.offering_attendance_percent(offering),
        "feedback": feedback,
        "feedback_avg": round(statistics.mean([f.rating for f in feedback]), 2)
        if feedback else None,
    }


def offering_feedback(offering):
    from ..models import CourseFeedback
    return CourseFeedback.query.filter_by(offering_id=offering.id).all()


# ---------------------------------------------------------------------------
# Student (self view)
# ---------------------------------------------------------------------------

def cgpa_map(student_ids):
    """{student_id: cgpa} using latest published attempt per course, one query."""
    if not student_ids:
        return {}
    rows = (db.session.query(Enrollment.student_id, CourseOffering.course_id,
                             Enrollment.grade_point, Course.credits,
                             AcademicTerm.start_date, AcademicTerm.id)
            .join(CourseOffering, Enrollment.offering_id == CourseOffering.id)
            .join(Course, CourseOffering.course_id == Course.id)
            .join(AcademicTerm, CourseOffering.term_id == AcademicTerm.id)
            .filter(Enrollment.student_id.in_(student_ids),
                    CourseOffering.marks_status == "published")
            .all())
    latest = {}
    for sid, cid, gp, credits, start, tid in rows:
        key = (sid, cid)
        order = (start is not None, start, tid)
        if key not in latest or order > latest[key][0]:
            latest[key] = (order, gp, credits)
    per_student = defaultdict(list)
    for (sid, _), (_, gp, credits) in latest.items():
        per_student[sid].append((gp, credits))
    return {sid: grading.gpa(per_student.get(sid, [])) for sid in student_ids
            if per_student.get(sid)}


def student_analytics(student):
    terms = results.term_results(student)
    trend = [{"label": t.name, "value": b["sgpa"]} for t, b in terms.items()]
    cgpa = results.cgpa(student)

    # Subject comparison for the latest published term.
    comparison, radar = [], []
    if terms:
        last_term, bucket = list(terms.items())[-1]
        for e in bucket["rows"]:
            class_vals = [float(x.final_percent) for x in e.offering.enrollments
                          if x.final_percent is not None]
            stats = describe(class_vals)
            comparison.append({"label": e.offering.course.course_code,
                               "you": float(e.final_percent or 0),
                               "average": stats["mean"] or 0,
                               "top": stats["max"] or 0})
            radar.append({"label": e.offering.course.course_code,
                          "value": float(e.final_percent or 0)})

    # Rank among batch-mates by CGPA (anonymous).
    rank = percentile = None
    cohort_size = 0
    if student.batch_id:
        mates = [s.id for s in Student.query.filter_by(batch_id=student.batch_id)]
        cgpas = cgpa_map(mates)
        cohort_size = len(cgpas)
        if student.id in cgpas:
            mine = cgpas[student.id]
            rank = 1 + sum(v > mine for v in cgpas.values())
            percentile = percentile_rank(mine, list(cgpas.values()))

    # Current term: attendance per course and what-if.
    threshold = current_app.config.get("ATTENDANCE_THRESHOLD", 75)
    current = []
    scheme = grading.load_scheme()
    for e in results.current_enrollments(student):
        summary = attendance_svc.enrollment_summary(e)
        targets = []
        for b in sorted(scheme, key=lambda b: b.min_percent, reverse=True):
            if not b.is_pass and b.min_percent == 0:
                continue
            need = results.required_for_target(e, b.min_percent)
            if need is not None:
                targets.append({"grade": b.grade, "need": need})
        current.append({"enrollment": e, "attendance": summary, "targets": targets,
                        "low": summary["percent"] is not None and summary["percent"] < threshold})

    return {
        "terms": terms, "trend": trend, "cgpa": cgpa,
        "comparison": comparison, "radar": radar,
        "rank": rank, "percentile": percentile, "cohort_size": cohort_size,
        "current": current,
        "attendance_chart": [{"label": c["enrollment"].offering.course.course_code,
                              "value": c["attendance"]["percent"] or 0}
                             for c in current],
        "threshold": threshold,
    }


# ---------------------------------------------------------------------------
# Department / institution
# ---------------------------------------------------------------------------

def _department_offerings_query(department):
    return (CourseOffering.query
            .join(Course, CourseOffering.course_id == Course.id)
            .outerjoin(Batch, CourseOffering.batch_id == Batch.id)
            .outerjoin(Program, Batch.program_id == Program.id)
            .filter(db.or_(Course.department_id == department.id,
                           Program.department_id == department.id)))


def _result_enrollments(offerings):
    """Enrollments with a stored result (approved or published offerings)."""
    ids = [o.id for o in offerings if o.marks_status in ("approved", "published")]
    if not ids:
        return []
    return Enrollment.query.filter(Enrollment.offering_id.in_(ids),
                                   Enrollment.final_percent.isnot(None)).all()


def department_analytics(department, term=None):
    query = _department_offerings_query(department)
    all_offerings = query.all()
    offerings = [o for o in all_offerings if term is None or o.term_id == term.id]
    enrollments = _result_enrollments(offerings)
    scheme = grading.load_scheme()

    # Subject difficulty: failure rate per course.
    by_course = defaultdict(list)
    for e in enrollments:
        by_course[e.offering.course].append(e)
    difficulty = sorted(
        ({"label": c.course_code, "name": c.course_name,
          "fail_rate": round(sum(not e.passed for e in es) / len(es) * 100, 1),
          "average": describe([e.final_percent for e in es])["mean"],
          "count": len(es)} for c, es in by_course.items()),
        key=lambda r: r["fail_rate"], reverse=True)

    # Faculty-wise pass rate (to be read alongside course difficulty).
    by_teacher = defaultdict(list)
    for e in enrollments:
        if e.offering.teacher:
            by_teacher[e.offering.teacher].append(e)
    faculty = sorted(
        ({"label": t.user.name,
          "value": round(sum(bool(e.passed) for e in es) / len(es) * 100, 1),
          "courses": len({e.offering_id for e in es}), "count": len(es)}
         for t, es in by_teacher.items()),
        key=lambda r: r["label"])

    # Batch average CGPA and backlog counts.
    batches = (Batch.query.join(Program).filter(Program.department_id == department.id)
               .order_by(Batch.name).all())
    batch_rows = []
    total_backlogs = 0
    for b in batches:
        ids = [s.id for s in b.students]
        cgpas = cgpa_map(ids)
        backlog_count = sum(len(results.backlogs(s)) for s in b.students)
        total_backlogs += backlog_count
        batch_rows.append({"label": b.name, "value": describe(cgpas.values())["mean"] or 0,
                           "students": len(ids), "backlogs": backlog_count,
                           "semester": b.current_semester})

    # Year-on-year trend across terms.
    trend = term_trend(all_offerings)

    # Attendance heatmap: batch x month.
    heatmap = attendance_heatmap(offerings)

    pass_mark = float(min((b.min_percent for b in scheme if b.is_pass), default=40))
    return {
        "difficulty_chart": [{"label": d["label"], "value": d["fail_rate"],
                              "note": f'{d["name"]}, {d["count"]} results'}
                             for d in difficulty],
        "batch_chart": [{"label": b["label"], "value": b["value"],
                         "note": f'{b["students"]} students, {b["backlogs"]} backlogs'}
                        for b in batch_rows],
        "department": department,
        "summary": describe([e.final_percent for e in enrollments], pass_mark),
        "grades": grade_distribution([e.grade for e in enrollments], scheme),
        "difficulty": difficulty,
        "faculty": faculty,
        "batches": batch_rows,
        "backlogs": total_backlogs,
        "trend": trend,
        "heatmap": heatmap,
        "offerings": offerings,
        "students": Student.query.filter_by(department_id=department.id).count(),
        "teachers": Teacher.query.filter_by(department_id=department.id).count(),
    }


def term_trend(offerings):
    by_term = defaultdict(list)
    for e in _result_enrollments(offerings):
        by_term[e.offering.term].append(e)
    ordered = sorted(by_term.items(),
                     key=lambda kv: (kv[0].start_date is not None, kv[0].start_date, kv[0].id))
    return [{"label": t.name,
             "pass_rate": round(sum(bool(e.passed) for e in es) / len(es) * 100, 1),
             "avg_gp": grading.gpa((e.grade_point, e.offering.course.credits) for e in es),
             "avg_percent": describe([e.final_percent for e in es])["mean"]}
            for t, es in ordered]


def attendance_heatmap(offerings):
    ids = [o.id for o in offerings]
    if not ids:
        return {"rows": [], "columns": [], "values": {}}
    records = (db.session.query(CourseOffering.batch_id, ClassSession.held_on,
                                AttendanceRecord.status)
               .join(ClassSession, ClassSession.offering_id == CourseOffering.id)
               .join(AttendanceRecord, AttendanceRecord.session_id == ClassSession.id)
               .filter(CourseOffering.id.in_(ids)).all())
    buckets = defaultdict(list)
    months = set()
    batch_ids = set()
    for batch_id, held_on, status in records:
        month = held_on.strftime("%Y-%m")
        months.add(month)
        batch_ids.add(batch_id)
        buckets[(batch_id, month)].append(status)
    batches = {b.id: b.name for b in Batch.query.filter(Batch.id.in_(
        [b for b in batch_ids if b is not None])).all()}
    columns = sorted(months)
    rows = sorted(batch_ids, key=lambda b: batches.get(b, "Open"))
    values = {}
    for (batch_id, month), statuses in buckets.items():
        values[f"{batches.get(batch_id, 'Open')}|{month}"] = \
            attendance_svc.summarise(statuses)["percent"]
    return {"rows": [batches.get(b, "Open") for b in rows], "columns": columns,
            "values": values}


def institution_analytics(term=None):
    departments = Department.query.order_by(Department.name).all()
    dept_rows = []
    for d in departments:
        offerings = [o for o in _department_offerings_query(d).all()
                     if term is None or o.term_id == term.id]
        enrollments = _result_enrollments(offerings)
        pass_rate = (round(sum(bool(e.passed) for e in enrollments) / len(enrollments) * 100, 1)
                     if enrollments else None)
        student_ids = [s.id for s in Student.query.filter_by(department_id=d.id)]
        cgpas = cgpa_map(student_ids)
        dept_rows.append({
            "id": d.id, "label": d.code, "name": d.name, "pass_rate": pass_rate,
            "avg_cgpa": describe(cgpas.values())["mean"],
            "students": len(student_ids),
            "backlogs": sum(len(results.backlogs(s)) for s in
                            Student.query.filter_by(department_id=d.id)),
        })
    all_offerings = [o for o in CourseOffering.query.all()]
    scheme = grading.load_scheme()
    enrollments = _result_enrollments(
        [o for o in all_offerings if term is None or o.term_id == term.id])
    return {
        "departments": dept_rows,
        "dept_pass_chart": [{"label": d["label"], "value": d["pass_rate"], "note": d["name"]}
                            for d in dept_rows if d["pass_rate"] is not None],
        "dept_cgpa_chart": [{"label": d["label"], "value": d["avg_cgpa"], "note": d["name"]}
                            for d in dept_rows if d["avg_cgpa"] is not None],
        "trend": term_trend(all_offerings),
        "grades": grade_distribution([e.grade for e in enrollments], scheme),
        "summary": describe([e.final_percent for e in enrollments], 40),
        "counts": {
            "students": Student.query.count(),
            "teachers": Teacher.query.count(),
            "courses": Course.query.count(),
            "offerings": len(all_offerings),
            "active_users": User.query.filter_by(is_active=True).count(),
        },
    }
