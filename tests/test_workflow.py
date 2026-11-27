import io
import re
from datetime import date

from flask import g
from openpyxl import Workbook

from app.extensions import db
from app.models import (
    AuditLog, ClassSession, ComponentMark, CourseOffering, Enrollment, Notification,
    ReevaluationRequest, Student, User,
)
from app.services import accounts
from .conftest import PASSWORD, login, make_user


def fresh(app, email, password=PASSWORD):
    c = app.test_client()
    login(c, email, password)
    return c


def post(c, url, data=None, **kw):
    g.pop("_login_user", None)
    return c.post(url, data=data or {}, **kw)


def get(c, url):
    g.pop("_login_user", None)
    return c.get(url)


def marks_form(offering, values):
    enrollment = offering.enrollments[0]
    mid, end = offering.components
    return {f"m-{enrollment.id}-{mid.id}": values[0], f"m-{enrollment.id}-{end.id}": values[1]}


# --- full marks lifecycle ----------------------------------------------------

def test_marks_lifecycle_draft_to_published(app, offering, teacher, hod, admin, student):
    t = fresh(app, teacher.email)
    r = post(t, f"/teacher/offerings/{offering.id}/marks", marks_form(offering, ("40", "75")))
    assert r.status_code == 302
    assert ComponentMark.query.count() == 2
    assert AuditLog.query.filter_by(action="marks.saved").count() == 1

    # student sees internal marks but not external, and no grade yet
    s = fresh(app, student.email)
    e = offering.enrollments[0]
    page = get(s, f"/student/courses/{e.id}").data
    assert b"40.00 / 50" in page and b"After publication" in page

    # out-of-range value is rejected and nothing saved
    r = post(t, f"/teacher/offerings/{offering.id}/marks", marks_form(offering, ("51", "75")))
    assert db.session.get(ComponentMark, 1).marks == 40

    post(t, f"/teacher/offerings/{offering.id}/submit")
    db.session.refresh(offering)
    assert offering.marks_status == "submitted"
    assert Notification.query.filter_by(user_id=hod.id).count() == 1
    # locked for the teacher now
    post(t, f"/teacher/offerings/{offering.id}/marks", marks_form(offering, ("10", "10")))
    assert db.session.get(ComponentMark, 1).marks == 40

    h = fresh(app, hod.email)
    post(h, f"/hod/offerings/{offering.id}/review", {"decision": "approve"})
    db.session.refresh(offering)
    e = db.session.get(Enrollment, e.id)
    assert offering.marks_status == "approved"
    # 40/50*40 + 75/100*60 = 32 + 45 = 77 -> A
    assert float(e.final_percent) == 77.0 and e.grade == "A" and e.passed

    # student still can't see results until published
    assert b"No results have been published yet" in get(s, "/student/results").data

    a = fresh(app, admin.email)
    post(a, f"/admin/offerings/{offering.id}", {"action": "publish"})
    db.session.refresh(offering)
    assert offering.marks_status == "published"
    results_page = get(s, "/student/results").data
    assert b"CS101" in results_page and b"77.00" in results_page
    assert Notification.query.filter_by(user_id=student.id).count() >= 1
    api = get(s, "/api/v1/me/results").get_json()
    assert api["cgpa"] == 8.0 and api["terms"][0]["courses"][0]["grade"] == "A"


def test_submit_requires_complete_marks_and_weightage(app, offering, teacher):
    t = fresh(app, teacher.email)
    post(t, f"/teacher/offerings/{offering.id}/submit")
    db.session.refresh(offering)
    assert offering.marks_status == "draft"  # incomplete


def test_hod_return_requires_note_and_unlocks(app, offering, teacher, hod):
    t = fresh(app, teacher.email)
    post(t, f"/teacher/offerings/{offering.id}/marks", marks_form(offering, ("20", "50")))
    post(t, f"/teacher/offerings/{offering.id}/submit")
    h = fresh(app, hod.email)
    post(h, f"/hod/offerings/{offering.id}/review", {"decision": "return"})
    db.session.refresh(offering)
    assert offering.marks_status == "submitted"
    post(h, f"/hod/offerings/{offering.id}/review", {"decision": "return", "note": "Recheck mid"})
    db.session.refresh(offering)
    assert offering.marks_status == "draft" and offering.review_note == "Recheck mid"


def test_other_teacher_cannot_touch_offering(app, offering, dept):
    other = make_user("teacher", "other@test.test", employee_id="T9")
    c = fresh(app, other.email)
    assert get(c, f"/teacher/offerings/{offering.id}").status_code == 403
    assert post(c, f"/teacher/offerings/{offering.id}/marks", {}).status_code == 403


def test_marks_excel_upload(app, offering, teacher, student):
    wb = Workbook()
    ws = wb.active
    ws.append(["roll_no", "name", "Mid (/50.00)", "End (/100.00)"])
    ws.append([student.student.roll_no, "x", 45, "AB"])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    t = fresh(app, teacher.email)
    post(t, f"/teacher/offerings/{offering.id}/marks/upload",
         {"file": (buf, "marks.xlsx")}, content_type="multipart/form-data")
    cells = {m.component.name: m for m in ComponentMark.query.all()}
    assert float(cells["Mid"].marks) == 45 and cells["End"].is_absent


def test_marks_upload_rejects_bad_rows(app, offering, teacher):
    data = b"roll_no,Mid\nNOPE,10\n"
    t = fresh(app, teacher.email)
    post(t, f"/teacher/offerings/{offering.id}/marks/upload",
         {"file": (io.BytesIO(data), "m.csv")}, content_type="multipart/form-data")
    assert ComponentMark.query.count() == 0


# --- attendance ----------------------------------------------------------------

def test_attendance_session_and_marking(app, offering, teacher, student):
    t = fresh(app, teacher.email)
    r = post(t, f"/teacher/offerings/{offering.id}/attendance",
             {"held_on": date.today().isoformat(), "period": "1", "topic": "Intro"})
    session = ClassSession.query.one()
    assert r.headers["Location"].endswith(f"/attendance/{session.id}")
    e = offering.enrollments[0]
    post(t, f"/teacher/offerings/{offering.id}/attendance/{session.id}", {f"s-{e.id}": "absent"})
    assert session.records[0].status == "absent"
    # future dates are refused
    post(t, f"/teacher/offerings/{offering.id}/attendance", {"held_on": "2999-01-01"})
    assert ClassSession.query.count() == 1


# --- admin ---------------------------------------------------------------------

def test_admin_bulk_import_students(app, admin, batch):
    csv = (b"name,email,roll_no,batch,semester\n"
           b"A One,a1@test.test,X1,BT 2025 A,1\nB Two,b2@test.test,X2,BT 2025 A,1\n")
    c = fresh(app, admin.email)
    r = post(c, "/admin/import/student", {"file": (io.BytesIO(csv), "s.csv")},
             content_type="multipart/form-data")
    assert r.status_code == 200 and b"shown <strong>only once</strong>" in r.data
    users = User.query.filter(User.email.in_(["a1@test.test", "b2@test.test"])).all()
    assert len(users) == 2 and all(u.must_change_password for u in users)
    assert users[0].student.batch_id == batch.id
    # the temporary password works and forces a change
    temp = re.search(rb"<code>([A-Za-z0-9]{10})</code>", r.data).group(1).decode()
    s = app.test_client()
    resp = login(s, "a1@test.test", temp)
    assert resp.headers["Location"].endswith("/account/password")
    assert get(s, "/student/dashboard").status_code == 302


def test_admin_import_is_all_or_nothing(app, admin):
    csv = b"name,email,roll_no,semester\nOk,ok@test.test,Y1,1\nBad,not-an-email,Y2,1\n"
    c = fresh(app, admin.email)
    post(c, "/admin/import/student", {"file": (io.BytesIO(csv), "s.csv")},
         content_type="multipart/form-data")
    assert User.query.filter_by(email="ok@test.test").first() is None


def test_admin_bulk_offerings_and_promote(app, admin, batch, course, term, student):
    c = fresh(app, admin.email)
    post(c, "/admin/offerings/bulk", {"batch_id": batch.id, "term_id": term.id})
    o = CourseOffering.query.one()
    assert [e.student_id for e in o.enrollments] == [student.student.id]
    post(c, f"/admin/batches/{batch.id}/promote")
    assert batch.current_semester == 2 and student.student.semester == 2


def test_admin_delete_student_cascades(app, admin, offering, student):
    c = fresh(app, admin.email)
    post(c, f"/admin/users/{student.id}", {"action": "delete"})
    assert Student.query.count() == 0 and Enrollment.query.count() == 0


def test_admin_grading_scheme_edit(app, admin):
    c = fresh(app, admin.email)
    data = {"count": 3, "grade-0": "P", "min-0": "50", "gp-0": "10", "pass-0": "on",
            "grade-1": "F", "min-1": "0", "gp-1": "0"}
    post(c, "/admin/grading", data)
    from app.models import GradeBoundary
    assert {b.grade for b in GradeBoundary.query.all()} == {"P", "F"}


def test_admin_reset_password(app, admin, teacher):
    c = fresh(app, admin.email)
    r = post(c, f"/admin/users/{teacher.id}", {"action": "reset_password"})
    assert r.status_code == 200
    db.session.refresh(teacher)
    assert teacher.must_change_password and not teacher.check_password(PASSWORD)


# --- re-evaluation ----------------------------------------------------------------

def test_reevaluation_request_and_response(app, offering, teacher, admin, student):
    t = fresh(app, teacher.email)
    post(t, f"/teacher/offerings/{offering.id}/marks", marks_form(offering, ("30", "60")))
    post(t, f"/teacher/offerings/{offering.id}/submit")
    a = fresh(app, admin.email)
    post(a, f"/admin/offerings/{offering.id}", {"action": "approve"})
    post(a, f"/admin/offerings/{offering.id}", {"action": "publish"})
    e = offering.enrollments[0]
    s = fresh(app, student.email)
    post(s, f"/student/courses/{e.id}/reevaluation", {"reason": "Please recheck question 3."})
    req = ReevaluationRequest.query.one()
    post(t, f"/teacher/reevaluations/{req.id}", {"status": "completed", "response": "Rechecked"})
    db.session.refresh(req)
    assert req.status == "completed" and req.resolved_by_id == teacher.id


# --- accounts -----------------------------------------------------------------------

def test_password_reset_flow(app, student):
    c = app.test_client()
    c.post("/forgot-password", data={"email": student.email})
    mail = app.extensions["sent_mail"][-1]
    link = re.search(r"(/reset-password/\S+)", mail.get_content()).group(1)
    path = link.split("localhost")[-1]
    c.post(path, data={"password": "Brandnew123", "confirm": "Brandnew123"})
    db.session.refresh(student)
    assert student.check_password("Brandnew123")
    # single use
    r = c.post(path, data={"password": "Another123x", "confirm": "Another123x"})
    assert r.headers["Location"].endswith("/forgot-password")


def test_forgot_password_does_not_reveal_accounts(app):
    c = app.test_client()
    r = c.post("/forgot-password", data={"email": "nobody@test.test"})
    assert r.status_code == 302 and not app.extensions.get("sent_mail")


def test_two_factor_login(app, student):
    secret = accounts.generate_totp_secret()
    student.totp_secret, student.totp_enabled = secret, True
    db.session.commit()
    c = app.test_client()
    r = login(c, student.email)
    assert r.headers["Location"].endswith("/login/2fa")
    g.pop("_login_user", None)
    assert c.get("/student/dashboard").status_code == 302  # not logged in yet
    r = c.post("/login/2fa", data={"code": "000000" if accounts.totp_now(secret) != "000000" else "111111"})
    assert r.status_code == 200
    r = c.post("/login/2fa", data={"code": accounts.totp_now(secret)})
    assert r.headers["Location"].endswith("/student/dashboard")


def test_change_password(app, student):
    c = fresh(app, student.email)
    post(c, "/account/password", {"current": PASSWORD, "password": "Changed1234",
                                  "confirm": "Changed1234"})
    db.session.refresh(student)
    assert student.check_password("Changed1234")


def test_registration_with_batch(app, batch):
    c = app.test_client()
    r = c.post("/register", data={"name": "New Kid", "email": "kid@test.test",
                                  "password": "Strong123x", "roll_no": "N1",
                                  "batch_id": str(batch.id)})
    assert r.status_code == 302
    u = User.query.filter_by(email="kid@test.test").one()
    assert u.student.batch_id == batch.id and u.student.semester == 1


def test_registration_can_be_disabled(app):
    app.config["ALLOW_SELF_REGISTRATION"] = False
    assert app.test_client().get("/register").status_code == 302


def test_api_requires_login(client):
    assert client.get("/api/v1/me").status_code == 401
    assert client.get("/api/v1/health").get_json()["status"] == "ok"


def test_logout_requires_post(app, student):
    c = fresh(app, student.email)
    assert get(c, "/logout").status_code == 405
    post(c, "/logout")
    assert get(c, "/student/dashboard").status_code == 302
