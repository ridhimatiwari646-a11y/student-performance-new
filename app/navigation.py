"""Sidebar navigation per role, grouped into sections with icons."""
from flask import url_for


def _item(label, endpoint, icon, **values):
    return {"label": label, "url": url_for(endpoint, **values), "endpoint": endpoint,
            "icon": icon}


def nav_for(user):
    sections = []
    if user.role == "student":
        sections = [
            ("", [
                _item("Dashboard", "student.dashboard", "home"),
                _item("My results", "student.results_page", "award"),
                _item("Attendance", "student.attendance", "calendar"),
                _item("Analytics", "analytics.student_view", "trend"),
            ]),
            ("Me", [
                _item("Profile", "student.profile", "user"),
                _item("Announcements", "account.announcements", "megaphone"),
                _item("Account & security", "account.overview", "shield"),
            ]),
        ]
    elif user.role == "teacher":
        teaching = [
            _item("Dashboard", "teacher.dashboard", "home"),
            _item("Analytics", "analytics.teacher_view", "trend"),
            _item("Re-evaluations", "teacher.reevaluations", "refresh"),
        ]
        sections.append(("", teaching))
        if user.is_hod:
            dept = user.hod_departments[0]
            sections.append(("Head of department", [
                _item("Approvals", "hod.dashboard", "check"),
                _item("Department analytics", "analytics.department", "chart",
                      department_id=dept.id),
            ]))
        sections.append(("Me", [
            _item("Announcements", "account.announcements", "megaphone"),
            _item("Account & security", "account.overview", "shield"),
        ]))
    elif user.role == "admin":
        sections = [
            ("", [
                _item("Dashboard", "admin.dashboard", "home"),
                _item("Analytics", "analytics.institution", "trend"),
                _item("Offerings & results", "admin.offerings", "clipboard"),
            ]),
            ("People", [
                _item("Students", "admin.students", "users"),
                _item("Teachers", "admin.teachers", "teacher"),
            ]),
            ("Academics", [
                _item("Courses", "admin.courses", "book"),
                _item("Departments", "admin.departments", "building"),
                _item("Programs", "admin.programs", "cap"),
                _item("Batches", "admin.batches", "layers"),
                _item("Terms", "admin.terms", "clock"),
                _item("Grading scheme", "admin.grading_scheme", "sliders"),
            ]),
            ("Operations", [
                _item("Re-evaluations", "admin.reevaluations", "refresh"),
                _item("Announcements", "admin.announcements", "megaphone"),
                _item("Audit log", "admin.audit_log", "list"),
                _item("Backup & export", "admin.backup", "database"),
                _item("Account & security", "account.overview", "shield"),
            ]),
        ]
    return [{"title": title, "items": items} for title, items in sections]
