"""Academic structure: departments, programs, batches, terms, offerings,
assessment components, attendance, grading scheme, audit log, notifications,
re-evaluation requests and course feedback.

Existing data is carried over:
* department text on students/teachers -> rows in `departments`
* the old one-mark-per-course `marks` table -> a published "Legacy" term with
  one 100% "Final" component per course, then the old table is dropped.

Back up your database before running this on real data.

Revision ID: 0003_academic_structure
Revises: 0002_auth_security
"""
import re
from datetime import date, datetime
from decimal import Decimal

import sqlalchemy as sa
from alembic import op

revision = "0003_academic_structure"
down_revision = "0002_auth_security"
branch_labels = None
depends_on = None

DEFAULT_GRADES = [
    # grade, min %, grade point, pass
    ("O", 90, 10, True),
    ("A+", 80, 9, True),
    ("A", 70, 8, True),
    ("B+", 60, 7, True),
    ("B", 50, 6, True),
    ("C", 40, 5, True),
    ("F", 0, 0, False),
]


def _now():
    return datetime.utcnow()


def _department_code(name, used):
    words = re.findall(r"[A-Za-z0-9]+", name)
    base = "".join(w[0] for w in words).upper() if len(words) > 1 else \
        (words[0][:6].upper() if words else "DEPT")
    base = base[:16] or "DEPT"
    code, n = base, 2
    while code in used:
        code = f"{base}{n}"
        n += 1
    used.add(code)
    return code


def upgrade():
    conn = op.get_bind()

    # ---------------------------------------------------------------- tables
    op.create_table(
        "departments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(20), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("hod_id", sa.Integer(), nullable=True),
        sa.UniqueConstraint("code", name="uq_departments_code"),
        sa.UniqueConstraint("name", name="uq_departments_name"),
    )
    op.create_table(
        "programs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(20), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("department_id", sa.Integer(), nullable=False),
        sa.Column("duration_years", sa.Integer(), nullable=False),
        sa.Column("total_semesters", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["department_id"], ["departments.id"],
                                name="fk_programs_department_id_departments"),
        sa.UniqueConstraint("code", name="uq_programs_code"),
    )
    op.create_index("ix_programs_department_id", "programs", ["department_id"])

    op.create_table(
        "batches",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("program_id", sa.Integer(), nullable=False),
        sa.Column("admission_year", sa.Integer(), nullable=False),
        sa.Column("section", sa.String(10), nullable=False),
        sa.Column("current_semester", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.ForeignKeyConstraint(["program_id"], ["programs.id"],
                                name="fk_batches_program_id_programs"),
        sa.UniqueConstraint("name", name="uq_batches_name"),
    )
    op.create_index("ix_batches_program_id", "batches", ["program_id"])

    op.create_table(
        "academic_terms",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(50), nullable=False),
        sa.Column("academic_year", sa.String(9), nullable=False),
        sa.Column("term_type", sa.String(10), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("is_current", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.UniqueConstraint("name", name="uq_academic_terms_name"),
    )

    # users ----------------------------------------------------------------
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("email_verified", sa.Boolean(), nullable=False,
                                   server_default=sa.false()))
        batch.add_column(sa.Column("must_change_password", sa.Boolean(),
                                   nullable=False, server_default=sa.false()))
        batch.add_column(sa.Column("password_changed_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("totp_secret", sa.String(64), nullable=True))
        batch.add_column(sa.Column("totp_enabled", sa.Boolean(), nullable=False,
                                   server_default=sa.false()))
    # Accounts that already exist were created by trusted processes.
    conn.execute(sa.text("UPDATE users SET email_verified = :t"), {"t": True})

    # departments from existing free-text values ---------------------------
    names = set()
    for table in ("students", "teachers"):
        for (value,) in conn.execute(sa.text(f"SELECT DISTINCT department FROM {table}")):
            if value and value.strip():
                names.add(value.strip())

    departments = sa.table("departments", sa.column("id", sa.Integer),
                           sa.column("code", sa.String), sa.column("name", sa.String))
    used_codes, name_to_id, seen_lower = set(), {}, {}
    for name in sorted(names, key=str.lower):
        key = name.lower()
        if key in seen_lower:
            name_to_id[name] = seen_lower[key]
            continue
        conn.execute(departments.insert().values(
            code=_department_code(name, used_codes), name=name[:100]))
        new_id = conn.execute(sa.text("SELECT id FROM departments WHERE name = :n"),
                              {"n": name[:100]}).scalar()
        name_to_id[name] = seen_lower[key] = new_id

    # students -------------------------------------------------------------
    with op.batch_alter_table("students") as batch:
        batch.add_column(sa.Column("department_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("batch_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("admission_year", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("phone", sa.String(20), nullable=True))
        batch.add_column(sa.Column("date_of_birth", sa.Date(), nullable=True))
        batch.add_column(sa.Column("guardian_name", sa.String(100), nullable=True))
        batch.add_column(sa.Column("guardian_phone", sa.String(20), nullable=True))
        batch.add_column(sa.Column("address", sa.String(255), nullable=True))

    # teachers -------------------------------------------------------------
    with op.batch_alter_table("teachers") as batch:
        batch.add_column(sa.Column("department_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("phone", sa.String(20), nullable=True))

    for table in ("students", "teachers"):
        for name, dept_id in name_to_id.items():
            conn.execute(
                sa.text(f"UPDATE {table} SET department_id = :d "
                        f"WHERE TRIM(department) = :n"),
                {"d": dept_id, "n": name},
            )

    with op.batch_alter_table("students") as batch:
        batch.drop_column("department")
        batch.create_foreign_key("fk_students_department_id_departments",
                                 "departments", ["department_id"], ["id"])
        batch.create_foreign_key("fk_students_batch_id_batches",
                                 "batches", ["batch_id"], ["id"])
        batch.create_index("ix_students_department_id", ["department_id"])
        batch.create_index("ix_students_batch_id", ["batch_id"])

    with op.batch_alter_table("teachers") as batch:
        batch.drop_column("department")
        batch.create_foreign_key("fk_teachers_department_id_departments",
                                 "departments", ["department_id"], ["id"])
        batch.create_index("ix_teachers_department_id", ["department_id"])

    with op.batch_alter_table("departments") as batch:
        batch.create_foreign_key("fk_departments_hod_id_teachers", "teachers",
                                 ["hod_id"], ["id"], ondelete="SET NULL")

    # courses --------------------------------------------------------------
    with op.batch_alter_table("courses") as batch:
        batch.add_column(sa.Column("department_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("semester", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("course_type", sa.String(10), nullable=False,
                                   server_default="theory"))
        batch.create_foreign_key("fk_courses_department_id_departments",
                                 "departments", ["department_id"], ["id"])
        batch.create_index("ix_courses_department_id", ["department_id"])

    # offerings and results --------------------------------------------------
    op.create_table(
        "course_offerings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("course_id", sa.Integer(), nullable=False),
        sa.Column("term_id", sa.Integer(), nullable=False),
        sa.Column("batch_id", sa.Integer(), nullable=True),
        sa.Column("teacher_id", sa.Integer(), nullable=True),
        sa.Column("marks_status", sa.String(12), nullable=False, server_default="draft"),
        sa.Column("submitted_at", sa.DateTime(), nullable=True),
        sa.Column("approved_at", sa.DateTime(), nullable=True),
        sa.Column("approved_by_id", sa.Integer(), nullable=True),
        sa.Column("published_at", sa.DateTime(), nullable=True),
        sa.Column("review_note", sa.String(500), nullable=True),
        sa.ForeignKeyConstraint(["course_id"], ["courses.id"], ondelete="CASCADE",
                                name="fk_course_offerings_course_id_courses"),
        sa.ForeignKeyConstraint(["term_id"], ["academic_terms.id"],
                                name="fk_course_offerings_term_id_academic_terms"),
        sa.ForeignKeyConstraint(["batch_id"], ["batches.id"],
                                name="fk_course_offerings_batch_id_batches"),
        sa.ForeignKeyConstraint(["teacher_id"], ["teachers.id"], ondelete="SET NULL",
                                name="fk_course_offerings_teacher_id_teachers"),
        sa.ForeignKeyConstraint(["approved_by_id"], ["users.id"], ondelete="SET NULL",
                                name="fk_course_offerings_approved_by_id_users"),
        sa.UniqueConstraint("course_id", "term_id", "batch_id",
                            name="uq_offering_course_term_batch"),
    )
    for col in ("course_id", "term_id", "batch_id", "teacher_id"):
        op.create_index(f"ix_course_offerings_{col}", "course_offerings", [col])

    op.create_table(
        "assessment_components",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("offering_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("max_marks", sa.Numeric(6, 2), nullable=False),
        sa.Column("weightage", sa.Numeric(5, 2), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["offering_id"], ["course_offerings.id"],
                                ondelete="CASCADE",
                                name="fk_assessment_components_offering_id_course_offerings"),
    )
    op.create_index("ix_assessment_components_offering_id",
                    "assessment_components", ["offering_id"])

    op.create_table(
        "enrollments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("offering_id", sa.Integer(), nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("enrolled_at", sa.DateTime(), nullable=True),
        sa.Column("final_percent", sa.Numeric(5, 2), nullable=True),
        sa.Column("grade", sa.String(4), nullable=True),
        sa.Column("grade_point", sa.Numeric(4, 2), nullable=True),
        sa.Column("passed", sa.Boolean(), nullable=True),
        sa.ForeignKeyConstraint(["offering_id"], ["course_offerings.id"],
                                ondelete="CASCADE",
                                name="fk_enrollments_offering_id_course_offerings"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="CASCADE",
                                name="fk_enrollments_student_id_students"),
        sa.UniqueConstraint("offering_id", "student_id",
                            name="uq_enrollment_offering_student"),
    )
    op.create_index("ix_enrollments_offering_id", "enrollments", ["offering_id"])
    op.create_index("ix_enrollments_student_id", "enrollments", ["student_id"])

    op.create_table(
        "component_marks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("component_id", sa.Integer(), nullable=False),
        sa.Column("enrollment_id", sa.Integer(), nullable=False),
        sa.Column("marks", sa.Numeric(6, 2), nullable=True),
        sa.Column("is_absent", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("updated_by_id", sa.Integer(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["component_id"], ["assessment_components.id"],
                                ondelete="CASCADE",
                                name="fk_component_marks_component_id_assessment_components"),
        sa.ForeignKeyConstraint(["enrollment_id"], ["enrollments.id"],
                                ondelete="CASCADE",
                                name="fk_component_marks_enrollment_id_enrollments"),
        sa.ForeignKeyConstraint(["updated_by_id"], ["users.id"], ondelete="SET NULL",
                                name="fk_component_marks_updated_by_id_users"),
        sa.UniqueConstraint("component_id", "enrollment_id", name="uq_component_mark"),
    )
    op.create_index("ix_component_marks_component_id", "component_marks", ["component_id"])
    op.create_index("ix_component_marks_enrollment_id", "component_marks", ["enrollment_id"])

    op.create_table(
        "grade_boundaries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("grade", sa.String(4), nullable=False),
        sa.Column("min_percent", sa.Numeric(5, 2), nullable=False),
        sa.Column("grade_point", sa.Numeric(4, 2), nullable=False),
        sa.Column("is_pass", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("grade", name="uq_grade_boundaries_grade"),
    )

    # attendance -------------------------------------------------------------
    op.create_table(
        "class_sessions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("offering_id", sa.Integer(), nullable=False),
        sa.Column("held_on", sa.Date(), nullable=False),
        sa.Column("period", sa.String(20), nullable=False),
        sa.Column("topic", sa.String(200), nullable=True),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["offering_id"], ["course_offerings.id"],
                                ondelete="CASCADE",
                                name="fk_class_sessions_offering_id_course_offerings"),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL",
                                name="fk_class_sessions_created_by_id_users"),
        sa.UniqueConstraint("offering_id", "held_on", "period",
                            name="uq_session_offering_date_period"),
    )
    op.create_index("ix_class_sessions_offering_id", "class_sessions", ["offering_id"])

    op.create_table(
        "attendance_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.Integer(), nullable=False),
        sa.Column("enrollment_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.ForeignKeyConstraint(["session_id"], ["class_sessions.id"], ondelete="CASCADE",
                                name="fk_attendance_records_session_id_class_sessions"),
        sa.ForeignKeyConstraint(["enrollment_id"], ["enrollments.id"], ondelete="CASCADE",
                                name="fk_attendance_records_enrollment_id_enrollments"),
        sa.UniqueConstraint("session_id", "enrollment_id",
                            name="uq_attendance_session_enrollment"),
    )
    op.create_index("ix_attendance_records_session_id", "attendance_records", ["session_id"])
    op.create_index("ix_attendance_records_enrollment_id", "attendance_records",
                    ["enrollment_id"])

    # communication / audit --------------------------------------------------
    op.create_table(
        "announcements",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("author_id", sa.Integer(), nullable=True),
        sa.Column("offering_id", sa.Integer(), nullable=True),
        sa.Column("department_id", sa.Integer(), nullable=True),
        sa.Column("audience", sa.String(10), nullable=False),
        sa.Column("title", sa.String(150), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["author_id"], ["users.id"], ondelete="SET NULL",
                                name="fk_announcements_author_id_users"),
        sa.ForeignKeyConstraint(["offering_id"], ["course_offerings.id"],
                                ondelete="CASCADE",
                                name="fk_announcements_offering_id_course_offerings"),
        sa.ForeignKeyConstraint(["department_id"], ["departments.id"],
                                name="fk_announcements_department_id_departments"),
    )
    for col in ("offering_id", "department_id", "created_at"):
        op.create_index(f"ix_announcements_{col}", "announcements", [col])

    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("message", sa.String(255), nullable=False),
        sa.Column("link", sa.String(255), nullable=True),
        sa.Column("is_read", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE",
                                name="fk_notifications_user_id_users"),
    )
    op.create_index("ix_notifications_user_id", "notifications", ["user_id"])
    op.create_index("ix_notifications_created_at", "notifications", ["created_at"])

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("action", sa.String(50), nullable=False),
        sa.Column("entity_type", sa.String(50), nullable=True),
        sa.Column("entity_id", sa.Integer(), nullable=True),
        sa.Column("details", sa.Text(), nullable=True),
        sa.Column("ip_address", sa.String(45), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL",
                                name="fk_audit_logs_user_id_users"),
    )
    op.create_index("ix_audit_logs_user_id", "audit_logs", ["user_id"])
    op.create_index("ix_audit_logs_action", "audit_logs", ["action"])
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"])

    op.create_table(
        "reevaluation_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("enrollment_id", sa.Integer(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("response", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("resolved_by_id", sa.Integer(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["enrollment_id"], ["enrollments.id"], ondelete="CASCADE",
                                name="fk_reevaluation_requests_enrollment_id_enrollments"),
        sa.ForeignKeyConstraint(["resolved_by_id"], ["users.id"], ondelete="SET NULL",
                                name="fk_reevaluation_requests_resolved_by_id_users"),
    )
    op.create_index("ix_reevaluation_requests_enrollment_id", "reevaluation_requests",
                    ["enrollment_id"])

    op.create_table(
        "course_feedback",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("offering_id", sa.Integer(), nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("rating", sa.Integer(), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["offering_id"], ["course_offerings.id"],
                                ondelete="CASCADE",
                                name="fk_course_feedback_offering_id_course_offerings"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="CASCADE",
                                name="fk_course_feedback_student_id_students"),
        sa.UniqueConstraint("offering_id", "student_id",
                            name="uq_feedback_offering_student"),
    )
    op.create_index("ix_course_feedback_offering_id", "course_feedback", ["offering_id"])

    # default grading scheme -------------------------------------------------
    grades = sa.table("grade_boundaries", sa.column("grade", sa.String),
                      sa.column("min_percent", sa.Numeric),
                      sa.column("grade_point", sa.Numeric),
                      sa.column("is_pass", sa.Boolean))
    op.bulk_insert(grades, [
        {"grade": g, "min_percent": m, "grade_point": p, "is_pass": ok}
        for g, m, p, ok in DEFAULT_GRADES
    ])

    _migrate_legacy_marks(conn)
    op.drop_table("marks")


def _grade_for(percent):
    for grade, minimum, points, ok in DEFAULT_GRADES:
        if percent >= minimum:
            return grade, points, ok
    return "F", 0, False


def _migrate_legacy_marks(conn):
    rows = conn.execute(sa.text(
        "SELECT student_id, course_id, marks FROM marks ORDER BY course_id")).fetchall()
    if not rows:
        return

    today = date.today()
    start_year = today.year if today.month >= 7 else today.year - 1
    conn.execute(sa.text(
        "INSERT INTO academic_terms (name, academic_year, term_type, is_current) "
        "VALUES (:n, :y, 'odd', :c)"),
        {"n": "Legacy (imported)", "y": f"{start_year}-{str(start_year + 1)[-2:]}",
         "c": False})
    term_id = conn.execute(sa.text(
        "SELECT id FROM academic_terms WHERE name = 'Legacy (imported)'")).scalar()

    now = _now()
    offering_for_course = {}
    for student_id, course_id, marks in rows:
        if course_id not in offering_for_course:
            conn.execute(sa.text(
                "INSERT INTO course_offerings (course_id, term_id, marks_status, "
                "approved_at, published_at) VALUES (:c, :t, 'published', :now, :now)"),
                {"c": course_id, "t": term_id, "now": now})
            offering_id = conn.execute(sa.text(
                "SELECT id FROM course_offerings WHERE course_id = :c AND term_id = :t"),
                {"c": course_id, "t": term_id}).scalar()
            conn.execute(sa.text(
                "INSERT INTO assessment_components (offering_id, name, kind, max_marks, "
                "weightage, position) VALUES (:o, 'Final', 'external', 100, 100, 0)"),
                {"o": offering_id})
            component_id = conn.execute(sa.text(
                "SELECT id FROM assessment_components WHERE offering_id = :o"),
                {"o": offering_id}).scalar()
            offering_for_course[course_id] = (offering_id, component_id)

        offering_id, component_id = offering_for_course[course_id]
        percent = Decimal(str(marks))
        grade, points, ok = _grade_for(percent)
        conn.execute(sa.text(
            "INSERT INTO enrollments (offering_id, student_id, enrolled_at, final_percent, "
            "grade, grade_point, passed) VALUES (:o, :s, :now, :p, :g, :gp, :ok)"),
            {"o": offering_id, "s": student_id, "now": now, "p": str(percent), "g": grade,
             "gp": points, "ok": ok})
        enrollment_id = conn.execute(sa.text(
            "SELECT id FROM enrollments WHERE offering_id = :o AND student_id = :s"),
            {"o": offering_id, "s": student_id}).scalar()
        conn.execute(sa.text(
            "INSERT INTO component_marks (component_id, enrollment_id, marks, is_absent, "
            "updated_at) VALUES (:c, :e, :m, :f, :now)"),
            {"c": component_id, "e": enrollment_id, "m": str(percent), "f": False, "now": now})


def downgrade():
    raise NotImplementedError(
        "0003 reshapes existing data and cannot be reversed automatically. "
        "Restore the backup taken before upgrading.")
