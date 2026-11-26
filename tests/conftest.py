from datetime import date

import pytest

from app import create_app
from app.extensions import db as _db
from app.models import (
    AcademicTerm, Admin, AssessmentComponent, Batch, Course, CourseOffering,
    Department, Enrollment, GradeBoundary, Program, Student, Teacher, User,
)
from app.services import grading

PASSWORD = "Testpass123"


@pytest.fixture
def app():
    app = create_app("testing")
    with app.app_context():
        _db.create_all()
        for b in grading.DEFAULT_SCHEME:
            _db.session.add(GradeBoundary(grade=b.grade, min_percent=b.min_percent,
                                          grade_point=b.grade_point, is_pass=b.is_pass))
        _db.session.commit()
        yield app
        _db.session.remove()
        _db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def db(app):
    return _db


@pytest.fixture
def dept(app):
    d = Department(code="CSE", name="Computer Science")
    _db.session.add(d)
    _db.session.commit()
    return d


@pytest.fixture
def batch(app, dept):
    p = Program(code="BT", name="B.Tech", department=dept, duration_years=4,
                total_semesters=8)
    b = Batch(name="BT 2025 A", program=p, admission_year=2025, section="A",
              current_semester=1)
    _db.session.add_all([p, b])
    _db.session.commit()
    return b


@pytest.fixture
def term(app):
    t = AcademicTerm(name="2026-27 Odd", academic_year="2026-27", term_type="odd",
                     start_date=date(2026, 7, 1), end_date=date(2026, 12, 1),
                     is_current=True)
    _db.session.add(t)
    _db.session.commit()
    return t


def make_user(role, email, name="Test User", department=None, batch=None, **profile):
    user = User(name=name, email=email, role=role, email_verified=True)
    user.set_password(PASSWORD)
    if role == "student":
        user.student = Student(roll_no=profile.get("roll_no", "R001"), semester=1,
                               department_id=department.id if department else None,
                               batch_id=batch.id if batch else None)
    elif role == "teacher":
        user.teacher = Teacher(employee_id=profile.get("employee_id", "T1"),
                               department_id=department.id if department else None,
                               designation="Professor")
    else:
        user.admin = Admin(employee_id="A1", department="Admin",
                           designation="Administrator")
    _db.session.add(user)
    _db.session.commit()
    return user


@pytest.fixture
def student(app, dept, batch):
    return make_user("student", "student@test.test", name="Asha Rao",
                     department=dept, batch=batch)


@pytest.fixture
def teacher(app, dept):
    return make_user("teacher", "teacher@test.test", name="Ravi Kumar", department=dept)


@pytest.fixture
def hod(app, dept):
    u = make_user("teacher", "hod@test.test", name="Head Person", department=dept,
                  employee_id="H1")
    dept.hod_id = u.teacher.id
    _db.session.commit()
    return u


@pytest.fixture
def admin(app):
    return make_user("admin", "admin@test.test", name="Main Admin")


@pytest.fixture
def course(app, dept):
    c = Course(course_code="CS101", course_name="Python", credits=4,
               department_id=dept.id, semester=1)
    _db.session.add(c)
    _db.session.commit()
    return c


@pytest.fixture
def offering(app, course, term, batch, teacher, student):
    o = CourseOffering(course=course, term=term, batch=batch, teacher=teacher.teacher)
    _db.session.add(o)
    _db.session.flush()
    _db.session.add(Enrollment(offering=o, student=student.student))
    _db.session.add_all([
        AssessmentComponent(offering=o, name="Mid", kind="internal", max_marks=50,
                            weightage=40, position=0),
        AssessmentComponent(offering=o, name="End", kind="external", max_marks=100,
                            weightage=60, position=1),
    ])
    _db.session.commit()
    return o


def login(client, email, password=PASSWORD):
    # Tests keep one app context open, so Flask-Login's per-context cache of
    # the current user (g._login_user) would leak between test clients.
    from flask import g
    g.pop("_login_user", None)
    return client.post("/login", data={"email": email, "password": password})
