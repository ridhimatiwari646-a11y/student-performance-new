"""Sidebar navigation per role."""
from flask import url_for


def nav_for(user):
    items = []
    if user.role == "student":
        items = [
            ("Dashboard", url_for("student.dashboard"), "student.dashboard"),
            ("My results", url_for("student.results_page"), "student.results_page"),
            ("Attendance", url_for("student.attendance"), "student.attendance"),
            ("Analytics", url_for("analytics.student_view"), "analytics.student_view"),
            ("Profile", url_for("student.profile"), "student.profile"),
        ]
    elif user.role == "teacher":
        items = [
            ("Dashboard", url_for("teacher.dashboard"), "teacher.dashboard"),
            ("Analytics", url_for("analytics.teacher_view"), "analytics.teacher_view"),
            ("Re-evaluations", url_for("teacher.reevaluations"), "teacher.reevaluations"),
        ]
        if user.is_hod:
            items += [
                ("HOD: approvals", url_for("hod.dashboard"), "hod.dashboard"),
                ("HOD: department analytics",
                 url_for("analytics.department", department_id=user.hod_departments[0].id),
                 "analytics.department"),
            ]
    elif user.role == "admin":
        items = [
            ("Dashboard", url_for("admin.dashboard"), "admin.dashboard"),
            ("Analytics", url_for("analytics.institution"), "analytics.institution"),
            ("Offerings & results", url_for("admin.offerings"), "admin.offerings"),
            ("Students", url_for("admin.students"), "admin.students"),
            ("Teachers", url_for("admin.teachers"), "admin.teachers"),
            ("Courses", url_for("admin.courses"), "admin.courses"),
            ("Departments", url_for("admin.departments"), "admin.departments"),
            ("Programs", url_for("admin.programs"), "admin.programs"),
            ("Batches", url_for("admin.batches"), "admin.batches"),
            ("Terms", url_for("admin.terms"), "admin.terms"),
            ("Grading scheme", url_for("admin.grading_scheme"), "admin.grading_scheme"),
            ("Re-evaluations", url_for("admin.reevaluations"), "admin.reevaluations"),
            ("Announcements", url_for("admin.announcements"), "admin.announcements"),
            ("Audit log", url_for("admin.audit_log"), "admin.audit_log"),
            ("Backup & export", url_for("admin.backup"), "admin.backup"),
        ]
    items += [
        ("Announcements", url_for("account.announcements"), "account.announcements"),
        ("Account & security", url_for("account.overview"), "account.overview"),
    ] if user.role != "admin" else [
        ("Account & security", url_for("account.overview"), "account.overview"),
    ]
    return [{"label": label, "url": url, "endpoint": endpoint}
            for label, url, endpoint in items]
