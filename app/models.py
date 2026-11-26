"""Database models.

The table and column names match the original DATABASE.SQL schema, so an
existing MySQL database can be adopted with `flask db stamp 0001_baseline`
followed by `flask db upgrade` (see README).
"""
from datetime import datetime, timedelta

from flask_login import UserMixin
from werkzeug.security import check_password_hash

from .extensions import db
from .security import hash_password

ROLES = ("student", "teacher", "admin")


def utcnow():
    return datetime.utcnow()


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(100), nullable=False, unique=True)
    # Column is still called "password" in the database; it stores a hash.
    password_hash = db.Column("password", db.String(255), nullable=False)
    role = db.Column(db.Enum(*ROLES, name="user_role"), nullable=False)

    # Added in migration 0002 (account security).
    is_active = db.Column(
        db.Boolean, nullable=False, default=True, server_default=db.true()
    )
    failed_login_attempts = db.Column(
        db.Integer, nullable=False, default=0, server_default="0"
    )
    locked_until = db.Column(db.DateTime, nullable=True)
    last_login_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=True, default=utcnow)

    student = db.relationship(
        "Student", back_populates="user", uselist=False,
        cascade="all, delete-orphan", passive_deletes=True,
    )
    teacher = db.relationship(
        "Teacher", back_populates="user", uselist=False,
        cascade="all, delete-orphan", passive_deletes=True,
    )
    admin = db.relationship(
        "Admin", back_populates="user", uselist=False,
        cascade="all, delete-orphan", passive_deletes=True,
    )

    # --- passwords -------------------------------------------------------
    def set_password(self, password):
        self.password_hash = hash_password(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    # --- lockout ---------------------------------------------------------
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

    # --- profile ---------------------------------------------------------
    @property
    def profile(self):
        return {"student": self.student, "teacher": self.teacher,
                "admin": self.admin}.get(self.role)

    def __repr__(self):
        return f"<User {self.id} {self.email} ({self.role})>"


class Student(db.Model):
    __tablename__ = "students"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False, unique=True,
    )
    roll_no = db.Column(db.String(30), nullable=False, unique=True)
    department = db.Column(db.String(50), nullable=False)
    semester = db.Column(db.Integer, nullable=False)

    user = db.relationship("User", back_populates="student")
    marks = db.relationship(
        "Mark", back_populates="student",
        cascade="all, delete-orphan", passive_deletes=True,
    )


class Teacher(db.Model):
    __tablename__ = "teachers"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False, unique=True,
    )
    employee_id = db.Column(db.String(30), nullable=False, unique=True)
    department = db.Column(db.String(50), nullable=False)
    designation = db.Column(db.String(60), nullable=False)

    user = db.relationship("User", back_populates="teacher")


class Admin(db.Model):
    __tablename__ = "admins"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False, unique=True,
    )
    employee_id = db.Column(db.String(30), nullable=False, unique=True)
    department = db.Column(db.String(50), nullable=False)
    designation = db.Column(db.String(60), nullable=False)

    user = db.relationship("User", back_populates="admin")


class Course(db.Model):
    __tablename__ = "courses"

    id = db.Column(db.Integer, primary_key=True)
    course_name = db.Column(db.String(100), nullable=False)
    course_code = db.Column(db.String(20), nullable=False, unique=True)
    credits = db.Column(db.Integer, nullable=False, default=4,
                        server_default="4")

    marks = db.relationship(
        "Mark", back_populates="course",
        cascade="all, delete-orphan", passive_deletes=True,
    )


class Mark(db.Model):
    __tablename__ = "marks"
    __table_args__ = (
        db.UniqueConstraint("student_id", "course_id",
                            name="uq_marks_student_course"),
    )

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(
        db.Integer, db.ForeignKey("students.id", ondelete="CASCADE"),
        nullable=False,
    )
    course_id = db.Column(
        db.Integer, db.ForeignKey("courses.id", ondelete="CASCADE"),
        nullable=False,
    )
    marks = db.Column(db.Numeric(5, 2), nullable=False)

    student = db.relationship("Student", back_populates="marks")
    course = db.relationship("Course", back_populates="marks")
