"""Smoke test: seed the full demo dataset and load every page as every role."""
import pytest
from flask import g

from app.cli import build_demo_data
from app.extensions import db
from app.models import (
    AcademicTerm, ClassSession, Course, CourseOffering, Department, Enrollment,
    Student, User,
)

DEMO_PASSWORD = "Demopass123"


@pytest.fixture
def demo(app):
    from app.models import GradeBoundary
    GradeBoundary.query.delete()
    db.session.commit()
    build_demo_data(DEMO_PASSWORD)
    return app


def as_user(app, email):
    client = app.test_client()
    g.pop("_login_user", None)
    r = client.post("/login", data={"email": email, "password": DEMO_PASSWORD})
    assert r.status_code == 302, email
    g.pop("_login_user", None)
    return client


def check(client, url, status=200):
    g.pop("_login_user", None)
    r = client.get(url)
    assert r.status_code == status, f"{url} -> {r.status_code}\n{r.data[:600]!r}"
    return r


def test_demo_data_is_realistic(demo):
    assert Student.query.count() == 54
    assert User.query.filter_by(email="sagar@demo.test").one().name == "Sagar"
    published = CourseOffering.query.filter_by(marks_status="published").count()
    assert published > 20
    assert Enrollment.query.filter(Enrollment.final_percent.isnot(None)).count() > 400
    assert ClassSession.query.count() > 100


def test_student_pages(demo):
    c = as_user(demo, "student@demo.test")
    student = User.query.filter_by(email="student@demo.test").one().student
    term = AcademicTerm.query.filter_by(name="2025-26 Odd").one()
    for url in ["/student/dashboard", "/student/results", "/student/attendance",
                "/student/profile", "/analytics/me", "/account/",
                "/account/notifications", "/account/announcements", "/account/password",
                "/account/2fa", "/api/v1/me", "/api/v1/me/results", "/api/v1/me/attendance"]:
        check(c, url)
    for e in student.enrollments[:3]:
        check(c, f"/student/courses/{e.id}")
    pdf = check(c, f"/student/gradecard/{term.id}.pdf")
    assert pdf.data[:4] == b"%PDF"
    assert check(c, "/student/transcript.pdf").data[:4] == b"%PDF"
    # forbidden areas
    for url in ["/admin/dashboard", "/teacher/dashboard", "/hod/dashboard",
                "/analytics/institution"]:
        check(c, url, 403)
    other = Student.query.filter(Student.id != student.id).first()
    check(c, f"/analytics/students/{other.id}", 403)
    other_enrollment = Enrollment.query.filter(Enrollment.student_id != student.id).first()
    check(c, f"/student/courses/{other_enrollment.id}", 404)


def test_teacher_pages(demo):
    c = as_user(demo, "teacher@demo.test")
    teacher = User.query.filter_by(email="teacher@demo.test").one().teacher
    for url in ["/teacher/dashboard", "/teacher/reevaluations", "/analytics/teaching"]:
        check(c, url)
    for o in teacher.offerings[:4]:
        for url in [f"/teacher/offerings/{o.id}", f"/teacher/offerings/{o.id}/marks",
                    f"/teacher/offerings/{o.id}/attendance", f"/analytics/offerings/{o.id}",
                    f"/api/v1/offerings/{o.id}/stats"]:
            check(c, url)
        if o.sessions:
            check(c, f"/teacher/offerings/{o.id}/attendance/{o.sessions[0].id}")
        r = check(c, f"/analytics/offerings/{o.id}/export.xlsx")
        assert r.data[:2] == b"PK"
        r = check(c, f"/teacher/offerings/{o.id}/marks/template.xlsx")
        assert r.data[:2] == b"PK"
    foreign = CourseOffering.query.filter(CourseOffering.teacher_id != teacher.id).join(Course) \
        .filter(Course.department_id != teacher.department_id).first()
    check(c, f"/teacher/offerings/{foreign.id}", 403)
    check(c, "/hod/dashboard", 403)


def test_hod_pages(demo):
    c = as_user(demo, "hod.cse@demo.test")
    dept = Department.query.filter_by(code="CSE").one()
    other = Department.query.filter_by(code="ECE").one()
    for url in ["/hod/dashboard", f"/analytics/departments/{dept.id}",
                f"/api/v1/departments/{dept.id}/stats"]:
        check(c, url)
    assert check(c, f"/analytics/departments/{dept.id}/export.xlsx").data[:2] == b"PK"
    check(c, f"/analytics/departments/{other.id}", 403)
    # HOD can view any offering in the department
    o = CourseOffering.query.join(Course).filter(Course.department_id == dept.id).first()
    check(c, f"/teacher/offerings/{o.id}")
    student = Student.query.filter_by(department_id=dept.id).first()
    check(c, f"/analytics/students/{student.id}")


def test_admin_pages(demo):
    c = as_user(demo, "admin@demo.test")
    pages = ["/admin/dashboard", "/admin/departments", "/admin/batches",
             "/admin/terms", "/admin/courses", "/admin/offerings",
             "/admin/offerings?status=published", "/admin/students",
             "/admin/students?q=CSE25&status=active", "/admin/teachers", "/admin/grading",
             "/admin/reevaluations", "/admin/reevaluations?status=", "/admin/announcements",
             "/admin/audit", "/admin/backup", "/analytics/institution",
             "/analytics/institution?term_id=1", "/hod/dashboard"]
    for url in pages:
        check(c, url)
    o = CourseOffering.query.first()
    check(c, f"/admin/offerings/{o.id}")
    check(c, f"/teacher/offerings/{o.id}")
    check(c, f"/admin/courses/{o.course_id}")
    for d in Department.query.all():
        check(c, f"/analytics/departments/{d.id}")
    s = Student.query.first()
    check(c, f"/admin/users/{s.user_id}")
    check(c, f"/analytics/students/{s.id}")
    t = User.query.filter_by(role="teacher").first()
    check(c, f"/admin/users/{t.id}")
    assert check(c, "/admin/export.xlsx").data[:2] == b"PK"
    assert check(c, "/analytics/institution/export.xlsx").data[:2] == b"PK"
    for role in ("student", "teacher"):
        assert check(c, f"/admin/import/{role}/template.xlsx").data[:2] == b"PK"


def test_analytics_index_redirects_by_role(demo):
    expectations = {"student@demo.test": "/analytics/me",
                    "teacher@demo.test": "/analytics/teaching",
                    "hod.cse@demo.test": "/analytics/departments/",
                    "admin@demo.test": "/analytics/institution"}
    for email, target in expectations.items():
        c = as_user(demo, email)
        g.pop("_login_user", None)
        r = c.get("/analytics/")
        assert r.status_code == 302 and target in r.headers["Location"], email
