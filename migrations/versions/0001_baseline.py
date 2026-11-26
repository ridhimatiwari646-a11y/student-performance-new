"""Baseline: the schema from the original DATABASE.SQL.

An EXISTING database that was created from DATABASE.SQL already has these
tables. Do not run this migration on it; mark it as applied instead:

    flask db stamp 0001_baseline
    flask db upgrade

Revision ID: 0001_baseline
Revises:
"""
import sqlalchemy as sa
from alembic import op

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("email", sa.String(100), nullable=False),
        sa.Column("password", sa.String(255), nullable=False),
        sa.Column("role", sa.Enum("student", "teacher", "admin", name="user_role"),
                  nullable=False),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )

    for table, extra in (
        ("students", [
            sa.Column("roll_no", sa.String(30), nullable=False),
            sa.Column("department", sa.String(50), nullable=False),
            sa.Column("semester", sa.Integer(), nullable=False),
            sa.UniqueConstraint("roll_no", name="uq_students_roll_no"),
        ]),
        ("teachers", [
            sa.Column("employee_id", sa.String(30), nullable=False),
            sa.Column("department", sa.String(50), nullable=False),
            sa.Column("designation", sa.String(60), nullable=False),
            sa.UniqueConstraint("employee_id", name="uq_teachers_employee_id"),
        ]),
        ("admins", [
            sa.Column("employee_id", sa.String(30), nullable=False),
            sa.Column("department", sa.String(50), nullable=False),
            sa.Column("designation", sa.String(60), nullable=False),
            sa.UniqueConstraint("employee_id", name="uq_admins_employee_id"),
        ]),
    ):
        op.create_table(
            table,
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), nullable=False),
            *extra,
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE",
                                    name=f"fk_{table}_user_id_users"),
            sa.UniqueConstraint("user_id", name=f"uq_{table}_user_id"),
        )

    op.create_table(
        "courses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("course_name", sa.String(100), nullable=False),
        sa.Column("course_code", sa.String(20), nullable=False),
        sa.Column("credits", sa.Integer(), nullable=False, server_default="4"),
        sa.UniqueConstraint("course_code", name="uq_courses_course_code"),
    )

    op.create_table(
        "marks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("course_id", sa.Integer(), nullable=False),
        sa.Column("marks", sa.Numeric(5, 2), nullable=False),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="CASCADE",
                                name="fk_marks_student_id_students"),
        sa.ForeignKeyConstraint(["course_id"], ["courses.id"], ondelete="CASCADE",
                                name="fk_marks_course_id_courses"),
        sa.UniqueConstraint("student_id", "course_id", name="uq_marks_student_course"),
    )


def downgrade():
    for table in ("marks", "courses", "admins", "teachers", "students", "users"):
        op.drop_table(table)
