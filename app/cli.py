"""Command-line tools:  flask create-admin  /  flask seed-demo"""
import click

from .extensions import db
from .models import Admin, Course, Mark, Student, Teacher, User
from .security import password_error_message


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
            raise click.ClickException(
                "An admin already exists. Use --force to add another.")
        if User.query.filter_by(email=email).first():
            raise click.ClickException("This email already exists.")
        if Admin.query.filter_by(employee_id=employee_id).first():
            raise click.ClickException("This employee ID already exists.")
        problem = password_error_message(password, email, name)
        if problem:
            raise click.ClickException(problem)

        user = User(name=name.strip(), email=email, role="admin")
        user.set_password(password)
        user.admin = Admin(employee_id=employee_id.strip(),
                           department=department.strip(),
                           designation="Administrator")
        db.session.add(user)
        db.session.commit()
        click.echo(f"Admin account created for {email}.")

    @app.cli.command("seed-demo")
    @click.password_option("--password", prompt="Password for all demo accounts")
    def seed_demo(password):
        """Fill an EMPTY development database with demo data."""
        if app.config["ENV_NAME"] not in ("development", "testing"):
            raise click.ClickException("seed-demo only runs in development.")
        if User.query.count():
            raise click.ClickException("Database is not empty; refusing to seed.")
        problem = password_error_message(password)
        if problem:
            raise click.ClickException(problem)

        def make_user(name, email, role):
            user = User(name=name, email=email, role=role)
            user.set_password(password)
            return user

        admin = make_user("Demo Admin", "admin@demo.test", "admin")
        admin.admin = Admin(employee_id="ADM-001", department="Administration",
                            designation="Administrator")
        teacher = make_user("Demo Teacher", "teacher@demo.test", "teacher")
        teacher.teacher = Teacher(employee_id="T-001",
                                  department="Computer Science",
                                  designation="Assistant Professor")

        courses = [
            Course(course_code="CS101", course_name="Programming in Python", credits=4),
            Course(course_code="CS102", course_name="Data Structures", credits=4),
            Course(course_code="MA101", course_name="Engineering Mathematics", credits=3),
            Course(course_code="CS103", course_name="Database Systems", credits=3),
        ]
        db.session.add_all([admin, teacher, *courses])

        sample_marks = [
            (91, 78, 65, 84), (72, 58, 44, 69), (55, 38, 61, 47),
            (88, 92, 79, 95), (34, 41, 52, 39),
        ]
        for i, marks in enumerate(sample_marks, start=1):
            student = make_user(f"Demo Student {i}", f"student{i}@demo.test",
                                "student")
            student.student = Student(roll_no=f"CS2025{i:03d}",
                                      department="Computer Science", semester=3)
            for course, value in zip(courses, marks):
                student.student.marks.append(Mark(course=course, marks=value))
            db.session.add(student)

        db.session.commit()
        click.echo("Demo data created. Accounts: admin@demo.test, "
                   "teacher@demo.test, student1..5@demo.test")
