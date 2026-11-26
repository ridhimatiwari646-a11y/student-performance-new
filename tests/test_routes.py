from app.models import Mark, Student, User
from .conftest import PASSWORD, login, make_user


# --- registration ---------------------------------------------------------

def register(client, **overrides):
    data = dict(name="New Student", email="new@test.test", password="Strong123x",
                roll_no="R900", department="CSE", semester="3")
    data.update(overrides)
    return client.post("/register", data=data)


def test_register_creates_student(client, app):
    response = register(client)
    assert response.status_code == 302
    user = User.query.filter_by(email="new@test.test").one()
    assert user.role == "student"
    assert user.student.roll_no == "R900"


def test_register_rejects_weak_password(client):
    response = register(client, password="password")
    assert response.status_code == 400
    assert b"Password must" in response.data
    assert User.query.count() == 0


def test_register_rejects_duplicate_roll_no(client, student):
    response = register(client, roll_no=student.student.roll_no)
    assert response.status_code == 400
    assert b"roll number is already registered" in response.data


def test_register_keeps_entered_values_on_error(client):
    response = register(client, password="weak")
    assert b'value="New Student"' in response.data


# --- login / logout / access control -------------------------------------

def test_login_redirects_by_role(client, student, teacher, admin):
    for user, path in ((student, "/student/dashboard"),
                       (teacher, "/teacher/dashboard"),
                       (admin, "/admin/dashboard")):
        c = client.application.test_client()
        response = login(c, user.email)
        assert response.headers["Location"].endswith(path)
        assert c.get(path).status_code == 200


def test_wrong_password_and_unknown_email_look_identical(client, student):
    a = login(client, student.email, "wrong-pass1")
    b = login(client, "nobody@test.test", "wrong-pass1")
    assert a.status_code == b.status_code == 302
    assert a.headers["Location"] == b.headers["Location"]


def test_anonymous_redirected_to_login(client):
    response = client.get("/admin/dashboard")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_wrong_role_gets_403(client, student):
    login(client, student.email)
    assert client.get("/admin/dashboard").status_code == 403
    assert client.get("/teacher/dashboard").status_code == 403
    assert client.post("/admin/courses", data={}).status_code == 403


def test_logout_requires_post(client, student):
    login(client, student.email)
    assert client.get("/logout").status_code == 405
    client.post("/logout")
    assert client.get("/student/dashboard").status_code == 302


def test_404_page(client):
    response = client.get("/no-such-page")
    assert response.status_code == 404
    assert b"Page not found" in response.data


# --- dashboards -----------------------------------------------------------

def test_student_dashboard_shows_marks_and_sgpa(client, db, student, course):
    db.session.add(Mark(student_id=student.student.id, course_id=course.id,
                        marks=92))
    db.session.commit()
    login(client, student.email)
    page = client.get("/student/dashboard").data
    assert b"CS101" in page
    assert b"92.00/100" in page
    assert b"<h2>10.0</h2>" in page  # SGPA


def test_teacher_dashboard_course_average(client, db, teacher, student, course):
    other = make_user("student", "s2@test.test", roll_no="R002")
    db.session.add_all([
        Mark(student_id=student.student.id, course_id=course.id, marks=80),
        Mark(student_id=other.student.id, course_id=course.id, marks=60),
    ])
    db.session.commit()
    login(client, teacher.email)
    page = client.get(f"/teacher/dashboard?course_id={course.id}").data
    assert b"70.0%" in page


# --- admin actions --------------------------------------------------------

def test_admin_add_course(client, admin):
    login(client, admin.email)
    client.post("/admin/courses", data={"course_name": "Maths",
                                        "course_code": "ma101", "credits": "3"})
    page = client.get("/admin/dashboard").data
    assert b"MA101" in page


def test_admin_add_teacher(client, admin):
    login(client, admin.email)
    client.post("/admin/teachers", data={
        "name": "New Teacher", "email": "nt@test.test", "password": "Teach1234x",
        "employee_id": "T77", "department": "CSE", "designation": "Lecturer"})
    user = User.query.filter_by(email="nt@test.test").one()
    assert user.role == "teacher" and user.teacher.employee_id == "T77"
    # The new teacher can log in.
    c = client.application.test_client()
    assert login(c, "nt@test.test", "Teach1234x").headers["Location"].endswith(
        "/teacher/dashboard")


def test_admin_save_marks_inserts_then_updates(client, admin, student, course):
    login(client, admin.email)
    data = {"roll_no": student.student.roll_no, "course_id": course.id,
            "marks": "55.5"}
    client.post("/admin/marks", data=data)
    data["marks"] = "77"
    client.post("/admin/marks", data=data)
    marks = Mark.query.all()
    assert len(marks) == 1 and float(marks[0].marks) == 77.0


def test_admin_rejects_invalid_marks(client, admin, student, course):
    login(client, admin.email)
    for bad in ("101", "-1", "abc", "NaN", "Infinity", ""):
        response = client.post("/admin/marks", data={
            "roll_no": student.student.roll_no, "course_id": course.id,
            "marks": bad})
        assert response.status_code == 302, bad
    assert Mark.query.count() == 0


def test_admin_delete_student_cascades(client, db, admin, student, course):
    db.session.add(Mark(student_id=student.student.id, course_id=course.id,
                        marks=50))
    db.session.commit()
    student_id = student.student.id
    login(client, admin.email)
    client.post(f"/admin/students/{student_id}/delete")
    assert Student.query.count() == 0
    assert User.query.filter_by(role="student").count() == 0
    assert Mark.query.count() == 0


def test_admin_delete_course_cascades(client, db, admin, student, course):
    db.session.add(Mark(student_id=student.student.id, course_id=course.id,
                        marks=50))
    db.session.commit()
    login(client, admin.email)
    client.post(f"/admin/courses/{course.id}/delete")
    assert Mark.query.count() == 0


def test_admin_delete_missing_returns_404(client, admin):
    login(client, admin.email)
    assert client.post("/admin/courses/999/delete").status_code == 404
