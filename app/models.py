"""Database models.

Structure
---------
Department ─┬─ Program ── Batch (section) ── Student
            ├─ Teacher (one teacher may be the department's HOD)
            └─ Course

AcademicTerm + Course + Batch ──> CourseOffering (taught by a Teacher)
CourseOffering ─┬─ AssessmentComponent (mid-term, quiz, end-term ... with weightage)
                ├─ Enrollment (student in offering; stores the final result)
                │     └─ ComponentMark (marks per component)
                ├─ ClassSession ── AttendanceRecord (per enrollment)
                ├─ Announcement, CourseFeedback
                └─ marks workflow: draft -> submitted -> approved -> published

The users/students/teachers/admins/courses tables keep the names of the
original DATABASE.SQL so older databases can be upgraded with migrations.
"""
from datetime import datetime, timedelta

from flask_login import UserMixin
from werkzeug.security import check_password_hash

from .extensions import db
from .security import hash_password

ROLES = ("student", "teacher", "admin")
MARKS_STATUSES = ("draft", "submitted", "approved", "published")
ATTENDANCE_STATUSES = ("present", "absent", "late", "excused")
COMPONENT_KINDS = ("internal", "external")
COURSE_TYPES = ("theory", "lab", "project")
REEVAL_STATUSES = ("pending", "approved", "rejected", "completed")
AUDIENCES = ("all", "students", "teachers")


def utcnow():
    return datetime.utcnow()


# ---------------------------------------------------------------------------
# Accounts
# ---------------------------------------------------------------------------

class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(100), nullable=False, unique=True)
    # Column is still called "password" in the database; it stores a hash.
    password_hash = db.Column("password", db.String(255), nullable=False)
    role = db.Column(db.Enum(*ROLES, name="user_role"), nullable=False)

    is_active = db.Column(db.Boolean, nullable=False, default=True,
                          server_default=db.true())
    failed_login_attempts = db.Column(db.Integer, nullable=False, default=0,
                                      server_default="0")
    locked_until = db.Column(db.DateTime, nullable=True)
    last_login_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=True, default=utcnow)

    email_verified = db.Column(db.Boolean, nullable=False, default=False,
                               server_default=db.false())
    must_change_password = db.Column(db.Boolean, nullable=False, default=False,
                                     server_default=db.false())
    password_changed_at = db.Column(db.DateTime, nullable=True)
    totp_secret = db.Column(db.String(64), nullable=True)
    totp_enabled = db.Column(db.Boolean, nullable=False, default=False,
                             server_default=db.false())

    student = db.relationship("Student", back_populates="user", uselist=False,
                              cascade="all, delete-orphan", passive_deletes=True)
    teacher = db.relationship("Teacher", back_populates="user", uselist=False,
                              cascade="all, delete-orphan", passive_deletes=True)
    admin = db.relationship("Admin", back_populates="user", uselist=False,
                            cascade="all, delete-orphan", passive_deletes=True)
    notifications = db.relationship("Notification", back_populates="user",
                                    cascade="all, delete-orphan",
                                    passive_deletes=True, lazy="dynamic")

    # passwords ---------------------------------------------------------
    def set_password(self, password):
        self.password_hash = hash_password(password)
        self.password_changed_at = utcnow()

    def check_password(self, password):
        try:
            return check_password_hash(self.password_hash, password)
        except (AttributeError, ValueError):
            # e.g. an scrypt hash on a Python build without scrypt support
            return False

    # lockout -----------------------------------------------------------
    def is_locked(self, now=None):
        now = now or utcnow()
        return self.locked_until is not None and self.locked_until > now

    def register_failed_login(self, max_attempts, lockout_minutes, now=None):
        now = now or utcnow()
        self.failed_login_attempts = (self.failed_login_attempts or 0) + 1
        if self.failed_login_attempts >= max_attempts:
            self.locked_until = now + timedelta(minutes=lockout_minutes)
            self.failed_login_attempts = 0

    def register_successful_login(self, now=None):
        self.failed_login_attempts = 0
        self.locked_until = None
        self.last_login_at = now or utcnow()

    # roles -------------------------------------------------------------
    @property
    def profile(self):
        return {"student": self.student, "teacher": self.teacher,
                "admin": self.admin}.get(self.role)

    @property
    def is_admin(self):
        return self.role == "admin"

    @property
    def hod_departments(self):
        """Departments this user heads (teachers only)."""
        if self.role != "teacher" or self.teacher is None:
            return []
        return Department.query.filter_by(hod_id=self.teacher.id).all()

    @property
    def is_hod(self):
        return bool(self.hod_departments)

    @property
    def unread_notifications(self):
        return self.notifications.filter_by(is_read=False).count()

    def __repr__(self):
        return f"<User {self.id} {self.email} ({self.role})>"


# ---------------------------------------------------------------------------
# Institution structure
# ---------------------------------------------------------------------------

class Department(db.Model):
    __tablename__ = "departments"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), nullable=False, unique=True)
    name = db.Column(db.String(100), nullable=False, unique=True)
    hod_id = db.Column(
        db.Integer,
        db.ForeignKey("teachers.id", ondelete="SET NULL", use_alter=True,
                      name="fk_departments_hod_id_teachers"),
        nullable=True,
    )

    hod = db.relationship("Teacher", foreign_keys=[hod_id], post_update=True)
    programs = db.relationship("Program", back_populates="department",
                               order_by="Program.code")

    def __str__(self):
        return self.name


class Program(db.Model):
    __tablename__ = "programs"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), nullable=False, unique=True)
    name = db.Column(db.String(100), nullable=False)
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id"),
                              nullable=False, index=True)
    duration_years = db.Column(db.Integer, nullable=False, default=4)
    total_semesters = db.Column(db.Integer, nullable=False, default=8)

    department = db.relationship("Department", back_populates="programs")
    batches = db.relationship("Batch", back_populates="program",
                              order_by="Batch.name")


class Batch(db.Model):
    """A cohort + section, e.g. "B.Tech CSE 2023-27 A"."""
    __tablename__ = "batches"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False, unique=True)
    program_id = db.Column(db.Integer, db.ForeignKey("programs.id"),
                           nullable=False, index=True)
    admission_year = db.Column(db.Integer, nullable=False)
    section = db.Column(db.String(10), nullable=False, default="A")
    current_semester = db.Column(db.Integer, nullable=False, default=1)
    is_active = db.Column(db.Boolean, nullable=False, default=True,
                          server_default=db.true())

    program = db.relationship("Program", back_populates="batches")
    students = db.relationship("Student", back_populates="batch",
                               order_by="Student.roll_no")

    @property
    def department(self):
        return self.program.department if self.program else None


class AcademicTerm(db.Model):
    __tablename__ = "academic_terms"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), nullable=False, unique=True)
    academic_year = db.Column(db.String(9), nullable=False)  # "2025-26"
    term_type = db.Column(db.String(10), nullable=False, default="odd")
    start_date = db.Column(db.Date, nullable=True)
    end_date = db.Column(db.Date, nullable=True)
    is_current = db.Column(db.Boolean, nullable=False, default=False,
                           server_default=db.false())

    offerings = db.relationship("CourseOffering", back_populates="term")

    @classmethod
    def current(cls):
        return cls.query.filter_by(is_current=True).first()

    @classmethod
    def ordered(cls):
        return cls.query.order_by(cls.start_date.is_(None), cls.start_date,
                                  cls.id).all()


# ---------------------------------------------------------------------------
# People
# ---------------------------------------------------------------------------

class Student(db.Model):
    __tablename__ = "students"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"),
                        nullable=False, unique=True)
    roll_no = db.Column(db.String(30), nullable=False, unique=True)
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id"),
                              nullable=True, index=True)
    batch_id = db.Column(db.Integer, db.ForeignKey("batches.id"),
                         nullable=True, index=True)
    semester = db.Column(db.Integer, nullable=False)
    admission_year = db.Column(db.Integer, nullable=True)
    phone = db.Column(db.String(20), nullable=True)
    date_of_birth = db.Column(db.Date, nullable=True)
    guardian_name = db.Column(db.String(100), nullable=True)
    guardian_phone = db.Column(db.String(20), nullable=True)
    address = db.Column(db.String(255), nullable=True)

    user = db.relationship("User", back_populates="student")
    department = db.relationship("Department")
    batch = db.relationship("Batch", back_populates="students")
    enrollments = db.relationship("Enrollment", back_populates="student",
                                  cascade="all, delete-orphan",
                                  passive_deletes=True)

    @property
    def name(self):
        return self.user.name


class Teacher(db.Model):
    __tablename__ = "teachers"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"),
                        nullable=False, unique=True)
    employee_id = db.Column(db.String(30), nullable=False, unique=True)
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id"),
                              nullable=True, index=True)
    designation = db.Column(db.String(60), nullable=False)
    phone = db.Column(db.String(20), nullable=True)

    user = db.relationship("User", back_populates="teacher")
    department = db.relationship("Department", foreign_keys=[department_id])
    offerings = db.relationship("CourseOffering", back_populates="teacher")

    @property
    def name(self):
        return self.user.name


class Admin(db.Model):
    __tablename__ = "admins"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"),
                        nullable=False, unique=True)
    employee_id = db.Column(db.String(30), nullable=False, unique=True)
    department = db.Column(db.String(50), nullable=False)
    designation = db.Column(db.String(60), nullable=False)

    user = db.relationship("User", back_populates="admin")


# ---------------------------------------------------------------------------
# Courses and results
# ---------------------------------------------------------------------------

class Course(db.Model):
    __tablename__ = "courses"

    id = db.Column(db.Integer, primary_key=True)
    course_name = db.Column(db.String(100), nullable=False)
    course_code = db.Column(db.String(20), nullable=False, unique=True)
    credits = db.Column(db.Integer, nullable=False, default=4, server_default="4")
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id"),
                              nullable=True, index=True)
    semester = db.Column(db.Integer, nullable=True)
    course_type = db.Column(db.String(10), nullable=False, default="theory",
                            server_default="theory")

    department = db.relationship("Department")
    offerings = db.relationship("CourseOffering", back_populates="course",
                                cascade="all, delete-orphan",
                                passive_deletes=True)

    def __str__(self):
        return f"{self.course_code} - {self.course_name}"


class CourseOffering(db.Model):
    """A course taught to one batch in one term by one teacher."""
    __tablename__ = "course_offerings"
    __table_args__ = (
        db.UniqueConstraint("course_id", "term_id", "batch_id",
                            name="uq_offering_course_term_batch"),
    )

    id = db.Column(db.Integer, primary_key=True)
    course_id = db.Column(db.Integer,
                          db.ForeignKey("courses.id", ondelete="CASCADE"),
                          nullable=False, index=True)
    term_id = db.Column(db.Integer, db.ForeignKey("academic_terms.id"),
                        nullable=False, index=True)
    batch_id = db.Column(db.Integer, db.ForeignKey("batches.id"),
                         nullable=True, index=True)
    teacher_id = db.Column(db.Integer,
                           db.ForeignKey("teachers.id", ondelete="SET NULL"),
                           nullable=True, index=True)

    marks_status = db.Column(db.String(12), nullable=False, default="draft",
                             server_default="draft")
    submitted_at = db.Column(db.DateTime, nullable=True)
    approved_at = db.Column(db.DateTime, nullable=True)
    approved_by_id = db.Column(db.Integer,
                               db.ForeignKey("users.id", ondelete="SET NULL"),
                               nullable=True)
    published_at = db.Column(db.DateTime, nullable=True)
    review_note = db.Column(db.String(500), nullable=True)

    course = db.relationship("Course", back_populates="offerings")
    term = db.relationship("AcademicTerm", back_populates="offerings")
    batch = db.relationship("Batch")
    teacher = db.relationship("Teacher", back_populates="offerings")
    approved_by = db.relationship("User", foreign_keys=[approved_by_id])
    components = db.relationship("AssessmentComponent", back_populates="offering",
                                 order_by="AssessmentComponent.position",
                                 cascade="all, delete-orphan",
                                 passive_deletes=True)
    enrollments = db.relationship("Enrollment", back_populates="offering",
                                  cascade="all, delete-orphan",
                                  passive_deletes=True)
    sessions = db.relationship("ClassSession", back_populates="offering",
                               order_by="ClassSession.held_on",
                               cascade="all, delete-orphan",
                               passive_deletes=True)

    @property
    def department(self):
        if self.course and self.course.department:
            return self.course.department
        if self.batch:
            return self.batch.department
        return None

    @property
    def is_locked(self):
        return self.marks_status != "draft"

    @property
    def is_published(self):
        return self.marks_status == "published"

    @property
    def label(self):
        batch = self.batch.name if self.batch else "Open"
        return f"{self.course.course_code} · {batch} · {self.term.name}"


class AssessmentComponent(db.Model):
    __tablename__ = "assessment_components"

    id = db.Column(db.Integer, primary_key=True)
    offering_id = db.Column(db.Integer,
                            db.ForeignKey("course_offerings.id", ondelete="CASCADE"),
                            nullable=False, index=True)
    name = db.Column(db.String(60), nullable=False)
    kind = db.Column(db.String(10), nullable=False, default="internal")
    max_marks = db.Column(db.Numeric(6, 2), nullable=False)
    weightage = db.Column(db.Numeric(5, 2), nullable=False)
    position = db.Column(db.Integer, nullable=False, default=0)

    offering = db.relationship("CourseOffering", back_populates="components")
    marks = db.relationship("ComponentMark", back_populates="component",
                            cascade="all, delete-orphan", passive_deletes=True)


class Enrollment(db.Model):
    __tablename__ = "enrollments"
    __table_args__ = (
        db.UniqueConstraint("offering_id", "student_id",
                            name="uq_enrollment_offering_student"),
    )

    id = db.Column(db.Integer, primary_key=True)
    offering_id = db.Column(db.Integer,
                            db.ForeignKey("course_offerings.id", ondelete="CASCADE"),
                            nullable=False, index=True)
    student_id = db.Column(db.Integer,
                           db.ForeignKey("students.id", ondelete="CASCADE"),
                           nullable=False, index=True)
    enrolled_at = db.Column(db.DateTime, nullable=True, default=utcnow)

    # Result snapshot, written when the offering's marks are approved.
    final_percent = db.Column(db.Numeric(5, 2), nullable=True)
    grade = db.Column(db.String(4), nullable=True)
    grade_point = db.Column(db.Numeric(4, 2), nullable=True)
    passed = db.Column(db.Boolean, nullable=True)

    offering = db.relationship("CourseOffering", back_populates="enrollments")
    student = db.relationship("Student", back_populates="enrollments")
    component_marks = db.relationship("ComponentMark", back_populates="enrollment",
                                      cascade="all, delete-orphan",
                                      passive_deletes=True)
    attendance = db.relationship("AttendanceRecord", back_populates="enrollment",
                                 cascade="all, delete-orphan",
                                 passive_deletes=True)


class ComponentMark(db.Model):
    __tablename__ = "component_marks"
    __table_args__ = (
        db.UniqueConstraint("component_id", "enrollment_id",
                            name="uq_component_mark"),
    )

    id = db.Column(db.Integer, primary_key=True)
    component_id = db.Column(db.Integer,
                             db.ForeignKey("assessment_components.id",
                                           ondelete="CASCADE"),
                             nullable=False, index=True)
    enrollment_id = db.Column(db.Integer,
                              db.ForeignKey("enrollments.id", ondelete="CASCADE"),
                              nullable=False, index=True)
    marks = db.Column(db.Numeric(6, 2), nullable=True)
    is_absent = db.Column(db.Boolean, nullable=False, default=False,
                          server_default=db.false())
    updated_by_id = db.Column(db.Integer,
                              db.ForeignKey("users.id", ondelete="SET NULL"),
                              nullable=True)
    updated_at = db.Column(db.DateTime, nullable=True, default=utcnow,
                           onupdate=utcnow)

    component = db.relationship("AssessmentComponent", back_populates="marks")
    enrollment = db.relationship("Enrollment", back_populates="component_marks")


class GradeBoundary(db.Model):
    """Configurable grading scheme (absolute grading)."""
    __tablename__ = "grade_boundaries"

    id = db.Column(db.Integer, primary_key=True)
    grade = db.Column(db.String(4), nullable=False, unique=True)
    min_percent = db.Column(db.Numeric(5, 2), nullable=False)
    grade_point = db.Column(db.Numeric(4, 2), nullable=False)
    is_pass = db.Column(db.Boolean, nullable=False, default=True)


# ---------------------------------------------------------------------------
# Attendance
# ---------------------------------------------------------------------------

class ClassSession(db.Model):
    __tablename__ = "class_sessions"
    __table_args__ = (
        db.UniqueConstraint("offering_id", "held_on", "period",
                            name="uq_session_offering_date_period"),
    )

    id = db.Column(db.Integer, primary_key=True)
    offering_id = db.Column(db.Integer,
                            db.ForeignKey("course_offerings.id", ondelete="CASCADE"),
                            nullable=False, index=True)
    held_on = db.Column(db.Date, nullable=False)
    period = db.Column(db.String(20), nullable=False, default="1")
    topic = db.Column(db.String(200), nullable=True)
    created_by_id = db.Column(db.Integer,
                              db.ForeignKey("users.id", ondelete="SET NULL"),
                              nullable=True)

    offering = db.relationship("CourseOffering", back_populates="sessions")
    records = db.relationship("AttendanceRecord", back_populates="session",
                              cascade="all, delete-orphan", passive_deletes=True)


class AttendanceRecord(db.Model):
    __tablename__ = "attendance_records"
    __table_args__ = (
        db.UniqueConstraint("session_id", "enrollment_id",
                            name="uq_attendance_session_enrollment"),
    )

    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer,
                           db.ForeignKey("class_sessions.id", ondelete="CASCADE"),
                           nullable=False, index=True)
    enrollment_id = db.Column(db.Integer,
                              db.ForeignKey("enrollments.id", ondelete="CASCADE"),
                              nullable=False, index=True)
    status = db.Column(db.String(10), nullable=False, default="present")

    session = db.relationship("ClassSession", back_populates="records")
    enrollment = db.relationship("Enrollment", back_populates="attendance")


# ---------------------------------------------------------------------------
# Communication, requests, audit
# ---------------------------------------------------------------------------

class Announcement(db.Model):
    __tablename__ = "announcements"

    id = db.Column(db.Integer, primary_key=True)
    author_id = db.Column(db.Integer,
                          db.ForeignKey("users.id", ondelete="SET NULL"),
                          nullable=True)
    offering_id = db.Column(db.Integer,
                            db.ForeignKey("course_offerings.id", ondelete="CASCADE"),
                            nullable=True, index=True)
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id"),
                              nullable=True, index=True)
    audience = db.Column(db.String(10), nullable=False, default="all")
    title = db.Column(db.String(150), nullable=False)
    body = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    author = db.relationship("User")
    offering = db.relationship("CourseOffering")
    department = db.relationship("Department")


class Notification(db.Model):
    __tablename__ = "notifications"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"),
                        nullable=False, index=True)
    message = db.Column(db.String(255), nullable=False)
    link = db.Column(db.String(255), nullable=True)
    is_read = db.Column(db.Boolean, nullable=False, default=False,
                        server_default=db.false())
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    user = db.relationship("User", back_populates="notifications")


class AuditLog(db.Model):
    __tablename__ = "audit_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"),
                        nullable=True, index=True)
    action = db.Column(db.String(50), nullable=False, index=True)
    entity_type = db.Column(db.String(50), nullable=True)
    entity_id = db.Column(db.Integer, nullable=True)
    details = db.Column(db.Text, nullable=True)
    ip_address = db.Column(db.String(45), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    user = db.relationship("User")


class ReevaluationRequest(db.Model):
    __tablename__ = "reevaluation_requests"

    id = db.Column(db.Integer, primary_key=True)
    enrollment_id = db.Column(db.Integer,
                              db.ForeignKey("enrollments.id", ondelete="CASCADE"),
                              nullable=False, index=True)
    reason = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(10), nullable=False, default="pending")
    response = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    resolved_by_id = db.Column(db.Integer,
                               db.ForeignKey("users.id", ondelete="SET NULL"),
                               nullable=True)
    resolved_at = db.Column(db.DateTime, nullable=True)

    enrollment = db.relationship("Enrollment")
    resolved_by = db.relationship("User")


class CourseFeedback(db.Model):
    __tablename__ = "course_feedback"
    __table_args__ = (
        db.UniqueConstraint("offering_id", "student_id",
                            name="uq_feedback_offering_student"),
    )

    id = db.Column(db.Integer, primary_key=True)
    offering_id = db.Column(db.Integer,
                            db.ForeignKey("course_offerings.id", ondelete="CASCADE"),
                            nullable=False, index=True)
    student_id = db.Column(db.Integer,
                           db.ForeignKey("students.id", ondelete="CASCADE"),
                           nullable=False)
    rating = db.Column(db.Integer, nullable=False)
    comment = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    offering = db.relationship("CourseOffering")
