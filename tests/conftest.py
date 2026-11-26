import pytest

from app import create_app
from app.extensions import db as _db
from app.models import Admin, Course, Mark, Student, Teacher, User

PASSWORD = "Testpass123"


@pytest.fixture
def app():
    app = create_app("testing")
    with app.app_context():
        _db.create_all()
        yield app
        _db.session.remove()
        _db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def db(app):
    return _db


def make_user(role, email, name="Test User", **profile):
    user = User(name=name, email=email, role=role)
    user.set_password(PASSWORD)
    if role == "student":
        user.student = Student(roll_no=profile.get("roll_no", "R001"),
                               department="CSE", semester=3)
    elif role == "teacher":
        user.teacher = Teacher(employee_id=profile.get("employee_id", "T1"),
                               department="CSE", designation="Professor")
    else:
        user.admin = Admin(employee_id="A1", department="Admin",
                           designation="Administrator")
    _db.session.add(user)
    _db.session.commit()
    return user


@pytest.fixture
def student(app):
    return make_user("student", "student@test.test", name="Asha Rao")


@pytest.fixture
def teacher(app):
    return make_user("teacher", "teacher@test.test", name="Ravi Kumar")


@pytest.fixture
def admin(app):
    return make_user("admin", "admin@test.test", name="Main Admin")


@pytest.fixture
def course(app):
    course = Course(course_code="CS101", course_name="Python", credits=4)
    _db.session.add(course)
    _db.session.commit()
    return course


def login(client, email, password=PASSWORD):
    # Tests keep one app context open, so Flask-Login's per-context cache of
    # the current user (g._login_user) would leak between test clients.
    from flask import g
    g.pop("_login_user", None)
    return client.post("/login", data={"email": email, "password": password})
