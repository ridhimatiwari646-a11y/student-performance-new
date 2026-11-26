"""Command-line tools.

    flask create-admin      create an administrator account
    flask seed-demo         fill an EMPTY development database with demo data
    flask backup            create a database backup in instance/backups/
    flask set-current-term  mark a term as the current one
"""
import random
from datetime import date, datetime, timedelta

import click

from .extensions import db
from .models import (
    AcademicTerm, Admin, Announcement, AssessmentComponent, AttendanceRecord, Batch,
    ClassSession, ComponentMark, Course, CourseFeedback, CourseOffering, Department,
    Enrollment, GradeBoundary, Program, ReevaluationRequest, Student, Teacher, User,
)
from .security import hash_password, password_error_message
from .services import grading, results


def register_cli(app):

    @app.cli.command("create-admin")
    @click.option("--name", prompt="Admin name")
    @click.option("--email", prompt="Admin email")
    @click.option("--employee-id", prompt="Admin employee ID")
    @click.option("--department", prompt="Department", default="Administration")
    @click.password_option("--password", prompt="Admin password")
    @click.option("--force", is_flag=True,
                  help="Create even if another admin already exists.")
    def create_admin(name, email, employee_id, department, password, force):
        """Create an administrator account (the first one, unless --force)."""
        email = email.strip().lower()
        if Admin.query.count() and not force:
            raise click.ClickException("An admin already exists. Use --force to add another.")
        if User.query.filter_by(email=email).first():
            raise click.ClickException("This email already exists.")
        if Admin.query.filter_by(employee_id=employee_id).first():
            raise click.ClickException("This employee ID already exists.")
        problem = password_error_message(password, email, name)
        if problem:
            raise click.ClickException(problem)
        user = User(name=name.strip(), email=email, role="admin", email_verified=True)
        user.set_password(password)
        user.admin = Admin(employee_id=employee_id.strip(), department=department.strip(),
                           designation="Administrator")
        db.session.add(user)
        _ensure_grading_scheme()
        db.session.commit()
        click.echo(f"Admin account created for {email}.")

    @app.cli.command("backup")
    @click.option("--keep", default=14, show_default=True, help="Backups to keep.")
    def backup_command(keep):
        """Create a database backup (schedule this daily)."""
        from .services.backup import BackupError, create_backup
        try:
            path = create_backup(keep=keep)
        except BackupError as exc:
            raise click.ClickException(str(exc))
        click.echo(f"Backup written to {path}")

    @app.cli.command("set-current-term")
    @click.argument("name")
    def set_current_term(name):
        """Mark the term called NAME as current."""
        term = AcademicTerm.query.filter_by(name=name).first()
        if term is None:
            raise click.ClickException(f"No term named {name!r}.")
        AcademicTerm.query.update({AcademicTerm.is_current: False})
        term.is_current = True
        db.session.commit()
        click.echo(f"{name} is now the current term.")

    @app.cli.command("seed-demo")
    @click.password_option("--password", prompt="Password for all demo accounts")
    def seed_demo(password):
        """Fill an EMPTY development database with realistic demo data."""
        if app.config["ENV_NAME"] not in ("development", "testing"):
            raise click.ClickException("seed-demo only runs in development.")
        if User.query.count():
            raise click.ClickException("Database is not empty; refusing to seed.")
        problem = password_error_message(password)
        if problem:
            raise click.ClickException(problem)
        summary = build_demo_data(password)
        click.echo(summary)


def _ensure_grading_scheme():
    if GradeBoundary.query.count() == 0:
        for b in grading.DEFAULT_SCHEME:
            db.session.add(GradeBoundary(grade=b.grade, min_percent=b.min_percent,
                                         grade_point=b.grade_point, is_pass=b.is_pass))


# ---------------------------------------------------------------------------
# Demo data
# ---------------------------------------------------------------------------

FIRST = ["Aarav", "Vivaan", "Aditya", "Vihaan", "Arjun", "Sai", "Reyansh", "Krishna",
         "Ishaan", "Rohan", "Ananya", "Diya", "Aadhya", "Saanvi", "Pari", "Anika", "Navya",
         "Myra", "Sara", "Ira", "Kabir", "Dhruv", "Riya", "Meera", "Tanvi", "Nikhil",
         "Pooja", "Rahul", "Sneha", "Karan", "Neha", "Yash", "Priya", "Manav", "Kavya"]
LAST = ["Sharma", "Verma", "Gupta", "Singh", "Kumar", "Patel", "Reddy", "Nair", "Iyer",
        "Chaudhary", "Mehta", "Joshi", "Das", "Bose", "Khan", "Rao", "Pillai", "Malhotra"]

COURSES = {
    "CSE": {
        1: [("CS101", "Programming in Python", 4, "theory", 0),
            ("MA101", "Engineering Mathematics I", 4, "theory", -6),
            ("PH101", "Engineering Physics", 3, "theory", -3),
            ("CS191", "Python Programming Lab", 2, "lab", 8)],
        2: [("CS102", "Data Structures", 4, "theory", -5),
            ("MA102", "Engineering Mathematics II", 4, "theory", -8),
            ("EE101", "Basic Electrical Engineering", 3, "theory", -2),
            ("CS192", "Data Structures Lab", 2, "lab", 6)],
        3: [("CS201", "Object Oriented Programming", 4, "theory", -2),
            ("CS202", "Database Management Systems", 4, "theory", -4),
            ("CS203", "Discrete Mathematics", 3, "theory", -9),
            ("CS291", "DBMS Lab", 2, "lab", 7)],
    },
    "ECE": {
        1: [("EC101", "Basic Electronics", 4, "theory", -3),
            ("MA111", "Applied Mathematics I", 4, "theory", -6),
            ("CH101", "Engineering Chemistry", 3, "theory", -1),
            ("EC191", "Electronics Workshop", 2, "lab", 8)],
        2: [("EC102", "Network Analysis", 4, "theory", -7),
            ("MA112", "Applied Mathematics II", 4, "theory", -8),
            ("CS111", "Programming in C", 3, "theory", -2),
            ("EC192", "Circuits Lab", 2, "lab", 6)],
        3: [("EC201", "Analog Circuits", 4, "theory", -6),
            ("EC202", "Digital Electronics", 4, "theory", -3),
            ("EC203", "Signals and Systems", 3, "theory", -9),
            ("EC291", "Digital Electronics Lab", 2, "lab", 7)],
    },
}

THEORY_COMPONENTS = [("Mid-term exam", "internal", 30, 20), ("Assignments", "internal", 20, 10),
                     ("Quizzes", "internal", 10, 10), ("End-term exam", "external", 100, 60)]
LAB_COMPONENTS = [("Lab record", "internal", 20, 30), ("Lab performance", "internal", 30, 30),
                  ("Lab exam", "external", 50, 40)]


def build_demo_data(password, seed=42):
    rng = random.Random(seed)
    pw_hash = hash_password(password)  # hash once; every demo account shares it
    now = datetime.utcnow()

    def user(name, email, role):
        u = User(name=name, email=email, role=role, email_verified=True,
                 password_hash=pw_hash, password_changed_at=now)
        db.session.add(u)
        return u

    _ensure_grading_scheme()
    db.session.flush()
    scheme = grading.load_scheme()

    admin = user("Exam Cell Admin", "admin@demo.test", "admin")
    admin.admin = Admin(employee_id="ADM-001", department="Examination Cell",
                        designation="Controller of Examinations")

    cse = Department(code="CSE", name="Computer Science & Engineering")
    ece = Department(code="ECE", name="Electronics & Communication Engineering")
    db.session.add_all([cse, ece])
    db.session.flush()

    teacher_specs = {
        "CSE": [("Dr. Meenakshi Iyer", "Professor & HOD", "hod.cse@demo.test"),
                ("Prof. Rakesh Verma", "Associate Professor", "teacher@demo.test"),
                ("Dr. Sunita Rao", "Assistant Professor", "sunita.rao@demo.test"),
                ("Mr. Imran Khan", "Assistant Professor", "imran.khan@demo.test")],
        "ECE": [("Dr. Arvind Nair", "Professor & HOD", "hod.ece@demo.test"),
                ("Dr. Kavita Joshi", "Associate Professor", "kavita.joshi@demo.test"),
                ("Mr. Deepak Das", "Assistant Professor", "deepak.das@demo.test")],
    }
    teachers = {}
    emp = 100
    for code, specs in teacher_specs.items():
        dept = cse if code == "CSE" else ece
        teachers[code] = []
        for name, designation, email in specs:
            emp += 1
            u = user(name, email, "teacher")
            u.teacher = Teacher(employee_id=f"EMP{emp}", department=dept,
                                designation=designation)
            teachers[code].append(u.teacher)
    db.session.flush()
    cse.hod_id = teachers["CSE"][0].id
    ece.hod_id = teachers["ECE"][0].id

    programs = {
        "CSE": Program(code="BTCSE", name="B.Tech Computer Science & Engineering",
                       department=cse, duration_years=4, total_semesters=8),
        "ECE": Program(code="BTECE", name="B.Tech Electronics & Communication",
                       department=ece, duration_years=4, total_semesters=8),
    }
    db.session.add_all(programs.values())

    terms = [
        AcademicTerm(name="2025-26 Odd", academic_year="2025-26", term_type="odd",
                     start_date=date(2025, 7, 21), end_date=date(2025, 12, 5)),
        AcademicTerm(name="2025-26 Even", academic_year="2025-26", term_type="even",
                     start_date=date(2026, 1, 5), end_date=date(2026, 5, 15)),
        AcademicTerm(name="2026-27 Odd", academic_year="2026-27", term_type="odd",
                     start_date=date(2026, 7, 20), end_date=date(2026, 12, 4),
                     is_current=True),
    ]
    db.session.add_all(terms)

    courses = {}
    for code, by_sem in COURSES.items():
        dept = cse if code == "CSE" else ece
        for sem, specs in by_sem.items():
            for ccode, name, credits, ctype, difficulty in specs:
                c = Course(course_code=ccode, course_name=name, credits=credits,
                           course_type=ctype, department=dept, semester=sem)
                db.session.add(c)
                courses[ccode] = (c, difficulty)
    db.session.flush()

    batch_specs = [("CSE", "A", 20), ("CSE", "B", 18), ("ECE", "A", 16)]
    batches, students = [], []
    roll_counter = {}
    used_names = set()
    first_student = True
    for code, section, size in batch_specs:
        program = programs[code]
        b = Batch(name=f"{program.code} 2025-29 {section}", program=program,
                  admission_year=2025, section=section, current_semester=3)
        db.session.add(b)
        batches.append((code, b))
        for _ in range(size):
            roll_counter[code] = roll_counter.get(code, 0) + 1
            roll = f"{code}25{roll_counter[code]:03d}"
            while True:
                name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
                if name not in used_names:
                    used_names.add(name)
                    break
            email = "student@demo.test" if first_student else f"{roll.lower()}@demo.test"
            first_student = False
            u = user(name, email, "student")
            u.student = Student(roll_no=roll, batch=b, department=program.department,
                                semester=3, admission_year=2025,
                                phone=f"98{rng.randint(10000000, 99999999)}",
                                guardian_name=f"{rng.choice(FIRST)} {name.split()[1]}")
            ability = min(max(rng.gauss(66, 13), 25), 97)
            regularity = min(max(rng.gauss(84, 9), 45), 100)
            students.append((u.student, b, ability, regularity))
    # Make a few clear at-risk profiles for the analytics demo.
    for index in (3, 24, 45):
        s, b, _, _ = students[index]
        students[index] = (s, b, rng.uniform(32, 42), rng.uniform(55, 66))
    db.session.flush()

    by_batch = {}
    for s, b, ability, regularity in students:
        by_batch.setdefault(b.id, []).append((s, ability, regularity))

    def make_offering(course, difficulty, term, batch, teacher, status, sessions_count,
                      external_done):
        o = CourseOffering(course=course, term=term, batch=batch, teacher=teacher)
        db.session.add(o)
        spec = LAB_COMPONENTS if course.course_type == "lab" else THEORY_COMPONENTS
        components = []
        for pos, (name, kind, max_marks, weight) in enumerate(spec):
            c = AssessmentComponent(offering=o, name=name, kind=kind, max_marks=max_marks,
                                    weightage=weight, position=pos)
            db.session.add(c)
            components.append(c)
        roster = by_batch[batch.id]
        enrollments = []
        for s, ability, regularity in roster:
            e = Enrollment(offering=o, student=s)
            db.session.add(e)
            enrollments.append((e, ability, regularity))
            for c in components:
                if c.kind == "external" and not external_done:
                    continue
                if rng.random() < 0.015:
                    db.session.add(ComponentMark(component=c, enrollment=e, is_absent=True,
                                                 updated_by_id=teacher.user_id))
                    continue
                pct = ability + difficulty + rng.gauss(0, 9) + \
                    (4 if c.kind == "internal" else 0)
                pct = min(max(pct, 0), 100)
                value = round(pct / 100 * c.max_marks * 2) / 2
                db.session.add(ComponentMark(component=c, enrollment=e, marks=value,
                                             updated_by_id=teacher.user_id))
        # attendance
        start = term.start_date
        day = start
        for n in range(sessions_count):
            day = day + timedelta(days=rng.choice([2, 2, 3, 5]))
            if day > date.today():
                break
            session = ClassSession(offering=o, held_on=day, period=str(1 + n % 2),
                                   topic=f"Lecture {n + 1}", created_by_id=teacher.user_id)
            db.session.add(session)
            for e, ability, regularity in enrollments:
                r = rng.random() * 100
                mark = ("present" if r < regularity else
                        "late" if r < regularity + 3 else
                        "excused" if r < regularity + 5 else "absent")
                db.session.add(AttendanceRecord(session=session, enrollment=e,
                                                status=mark))
        db.session.flush()
        if status_needs_results(status):
            results.mark_offering_status(o, "submitted")
            if status in ("approved", "published"):
                results.mark_offering_status(o, "approved", user=admin)
            if status == "published":
                results.mark_offering_status(o, "published", user=admin)
                o.published_at = datetime.combine(term.end_date, datetime.min.time()) \
                    if term.end_date < date.today() else datetime.utcnow()
        elif status == "submitted":
            results.mark_offering_status(o, "submitted")
        return o

    def status_needs_results(status):
        return status in ("approved", "published")

    current_term = terms[2]
    for code, batch in batches:
        staff = teachers[code]
        for sem, term in ((1, terms[0]), (2, terms[1]), (3, current_term)):
            for i, (ccode, *_rest) in enumerate(COURSES[code][sem]):
                course, difficulty = courses[ccode]
                teacher = staff[(i + (1 if batch.section == "B" else 0)) % len(staff)]
                if term is current_term:
                    status = "draft"
                    if code == "CSE" and batch.section == "A" and i == 0:
                        status = "submitted"
                    if code == "ECE" and i == 3:
                        status = "published"
                    external = status != "draft"
                    make_offering(course, difficulty, term, batch, teacher, status,
                                  rng.randint(22, 28), external)
                else:
                    make_offering(course, difficulty, term, batch, teacher, "published",
                                  rng.randint(30, 38), True)
    db.session.flush()

    weakest, _, _, _ = students[3]
    # Feedback and a re-evaluation request.
    for e in Enrollment.query.join(CourseOffering).filter(
            CourseOffering.term_id == terms[1].id).limit(60).all():
        if rng.random() < 0.6:
            db.session.add(CourseFeedback(offering_id=e.offering_id, student_id=e.student_id,
                                          rating=rng.choice([3, 4, 4, 5, 5, 2]),
                                          comment=rng.choice([None, "Clear explanations.",
                                                              "More examples please.",
                                                              "Labs were very useful."])))
    recent = (Enrollment.query.join(CourseOffering)
              .filter(CourseOffering.marks_status == "published",
                      CourseOffering.term_id == terms[1].id,
                      Enrollment.student_id == weakest.id).first())
    if recent:
        db.session.add(ReevaluationRequest(
            enrollment_id=recent.id, status="pending",
            reason="I believe question 4 of the end-term paper was not evaluated."))

    db.session.add_all([
        Announcement(author_id=admin.id, audience="all", title="End-term examinations",
                     body="End-term examinations for the 2026-27 odd term begin on "
                          "1 December 2026. Hall tickets will be issued from 25 November."),
        Announcement(author_id=teachers["CSE"][0].user_id, department_id=cse.id,
                     audience="students", title="CSE industry talk",
                     body="Guest lecture on cloud computing this Friday at 3 PM in Seminar Hall 2."),
    ])
    db.session.commit()

    return ("Demo data created:\n"
            f"  {len(students)} students, {sum(len(t) for t in teachers.values())} teachers, "
            f"{len(courses)} courses, {CourseOffering.query.count()} course offerings\n"
            "  Accounts: admin@demo.test (admin), hod.cse@demo.test (HOD), "
            "teacher@demo.test (teacher), student@demo.test (student)")
