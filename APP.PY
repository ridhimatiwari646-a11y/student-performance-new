
from flask import (
    Flask, render_template, request, redirect,
    url_for, session, flash
)
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash
from decimal import Decimal
import os

from DATABASE import get_db_connection, fetch_all, fetch_one

app = Flask(__name__)

app.secret_key = os.environ.get(
    "FLASK_SECRET_KEY",
    "CHANGE_THIS_TO_A_LONG_RANDOM_SECRET_FOR_LOCAL_DEVELOPMENT"
)


def login_required(role=None):
    def decorator(function):
        @wraps(function)
        def wrapper(*args, **kwargs):
            if "user_id" not in session:
                flash("Please log in first.")
                return redirect(url_for("login"))

            if role and session.get("role") != role:
                flash("You are not authorized to access this page.")
                return redirect(url_for("dashboard"))

            return function(*args, **kwargs)
        return wrapper
    return decorator


def role_dashboard(role):
    destinations = {
        "student": "student_dashboard",
        "teacher": "teacher_dashboard",
        "admin": "admin_dashboard"
    }
    return redirect(url_for(destinations.get(role, "login")))


@app.route("/")
def home():
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        roll_no = request.form.get("roll_no", "").strip()
        department = request.form.get("department", "").strip()
        semester = request.form.get("semester", type=int)

        if not all([name, email, password, roll_no, department, semester]):
            flash("Please complete all fields.")
            return redirect(url_for("register"))

        if semester < 1 or semester > 12:
            flash("Enter a valid semester.")
            return redirect(url_for("register"))

        connection = get_db_connection()
        cursor = connection.cursor()

        try:
            cursor.execute(
                "SELECT id FROM users WHERE email = %s",
                (email,)
            )
            if cursor.fetchone():
                flash("This email is already registered.")
                return redirect(url_for("register"))

            cursor.execute(
                "SELECT id FROM students WHERE roll_no = %s",
                (roll_no,)
            )
            if cursor.fetchone():
                flash("This roll number is already registered.")
                return redirect(url_for("register"))

            cursor.execute(
                """
                INSERT INTO users (name, email, password, role)
                VALUES (%s, %s, %s, 'student')
                """,
                (name, email, generate_password_hash(password))
            )

            user_id = cursor.lastrowid

            cursor.execute(
                """
                INSERT INTO students
                (user_id, roll_no, department, semester)
                VALUES (%s, %s, %s, %s)
                """,
                (user_id, roll_no, department, semester)
            )

            connection.commit()
            flash("Student account created. Please log in.")
            return redirect(url_for("login"))

        except Exception:
            connection.rollback()
            flash("Registration could not be completed. Check your details.")
        finally:
            cursor.close()
            connection.close()

    return render_template("REGISTER.HTML")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = fetch_one(
            "SELECT * FROM users WHERE email = %s",
            (email,)
        )

        if not user or not check_password_hash(user["password"], password):
            flash("Invalid email or password.")
            return redirect(url_for("login"))

        role = user["role"]

        profile_tables = {
            "student": "students",
            "teacher": "teachers",
            "admin": "admins"
        }

        table = profile_tables.get(role)

        if not table:
            flash("Account role is not configured.")
            return redirect(url_for("login"))

        profile = fetch_one(
            f"SELECT id FROM {table} WHERE user_id = %s",
            (user["id"],)
        )

        if not profile:
            flash("Your account profile is incomplete. Contact the administrator.")
            return redirect(url_for("login"))

        session.clear()
        session["user_id"] = user["id"]
        session["name"] = user["name"]
        session["role"] = role

        return role_dashboard(role)

    return render_template("LOGIN.HTML")


@app.route("/dashboard")
@login_required()
def dashboard():
    return role_dashboard(session["role"])


@app.route("/student/dashboard")
@login_required("student")
def student_dashboard():
    student = fetch_one(
        """
        SELECT s.id, s.roll_no, s.department, s.semester, u.name, u.email
        FROM students s
        JOIN users u ON s.user_id = u.id
        WHERE s.user_id = %s
        """,
        (session["user_id"],)
    )

    records = fetch_all(
        """
        SELECT c.course_name, c.course_code, c.credits, m.marks
        FROM marks m
        JOIN courses c ON m.course_id = c.id
        WHERE m.student_id = %s
        ORDER BY c.course_code
        """,
        (student["id"],)
    )

    total_marks = sum(float(row["marks"]) for row in records)
    count = len(records)

    percentage = round(total_marks / (count * 100) * 100, 2) if count else 0

    grade_points = {
        90: 10, 80: 9, 70: 8, 60: 7, 50: 6, 40: 5
    }

    weighted_points = 0
    total_credits = 0

    for row in records:
        mark = float(row["marks"])
        point = 0

        for threshold, value in grade_points.items():
            if mark >= threshold:
                point = value
                break

        credits = int(row["credits"])
        weighted_points += point * credits
        total_credits += credits

    sgpa = round(weighted_points / total_credits, 2) if total_credits else 0

    return render_template(
        "STUDENTDASHBOARD.HTML",
        student=student,
        records=records,
        percentage=percentage,
        sgpa=sgpa
    )


@app.route("/teacher/dashboard")
@login_required("teacher")
def teacher_dashboard():
    teacher = fetch_one(
        """
        SELECT t.employee_id, t.department, t.designation, u.name, u.email
        FROM teachers t
        JOIN users u ON t.user_id = u.id
        WHERE t.user_id = %s
        """,
        (session["user_id"],)
    )

    courses = fetch_all("SELECT * FROM courses ORDER BY course_code")

    selected_course = request.args.get("course_id", type=int)
    records = []
    average = None

    if selected_course:
        records = fetch_all(
            """
            SELECT s.roll_no, u.name, c.course_name, c.course_code,
                   m.marks
            FROM marks m
            JOIN students s ON m.student_id = s.id
            JOIN users u ON s.user_id = u.id
            JOIN courses c ON m.course_id = c.id
            WHERE c.id = %s
            ORDER BY s.roll_no
            """,
            (selected_course,)
        )

        if records:
            average = round(
                sum(float(row["marks"]) for row in records) / len(records),
                2
            )

    return render_template(
        "TEACHERDASHBOARD.HTML",
        teacher=teacher,
        courses=courses,
        records=records,
        average=average,
        selected_course=selected_course
    )


@app.route("/admin/dashboard", methods=["GET", "POST"])
@login_required("admin")
def admin_dashboard():

    if request.method == "POST":
        action = request.form.get("action")

        connection = get_db_connection()
        cursor = connection.cursor()

        try:
            if action == "add_course":
                course_name = request.form.get("course_name", "").strip()
                course_code = request.form.get("course_code", "").strip().upper()
                credits = request.form.get("credits", type=int)

                if not course_name or not course_code or not credits or credits < 1:
                    flash("Enter valid course details.")
                else:
                    cursor.execute(
                        """
                        INSERT INTO courses (course_name, course_code, credits)
                        VALUES (%s, %s, %s)
                        """,
                        (course_name, course_code, credits)
                    )
                    connection.commit()
                    flash("Course added.")

            elif action == "add_teacher":
                name = request.form.get("name", "").strip()
                email = request.form.get("email", "").strip().lower()
                password = request.form.get("password", "")
                employee_id = request.form.get("employee_id", "").strip()
                department = request.form.get("department", "").strip()
                designation = request.form.get("designation", "").strip()

                if not all([name, email, password, employee_id, department, designation]):
                    flash("Complete all teacher fields.")
                else:
                    cursor.execute(
                        "SELECT id FROM users WHERE email = %s",
                        (email,)
                    )
                    if cursor.fetchone():
                        flash("Email is already in use.")
                    else:
                        cursor.execute(
                            "SELECT id FROM teachers WHERE employee_id = %s",
                            (employee_id,)
                        )
                        if cursor.fetchone():
                            flash("Employee ID is already in use.")
                        else:
                            cursor.execute(
                                """
                                INSERT INTO users (name, email, password, role)
                                VALUES (%s, %s, %s, 'teacher')
                                """,
                                (name, email, generate_password_hash(password))
                            )

                            teacher_user_id = cursor.lastrowid

                            cursor.execute(
                                """
                                INSERT INTO teachers
                                (user_id, employee_id, department, designation)
                                VALUES (%s, %s, %s, %s)
                                """,
                                (teacher_user_id, employee_id, department, designation)
                            )

                            connection.commit()
                            flash("Teacher account created successfully.")

            elif action == "add_marks":
                roll_no = request.form.get("roll_no", "").strip()
                course_id = request.form.get("course_id", type=int)
                marks = request.form.get("marks", type=float)

                if not roll_no or not course_id or marks is None or not 0 <= marks <= 100:
                    flash("Enter valid roll number, course, and marks.")
                else:
                    cursor.execute(
                        "SELECT id FROM students WHERE roll_no = %s",
                        (roll_no,)
                    )
                    student = cursor.fetchone()

                    if not student:
                        flash("Student roll number not found.")
                    else:
                        cursor.execute(
                            """
                            INSERT INTO marks (student_id, course_id, marks)
                            VALUES (%s, %s, %s)
                            ON DUPLICATE KEY UPDATE marks = VALUES(marks)
                            """,
                            (student[0], course_id, marks)
                        )
                        connection.commit()
                        flash("Marks saved.")

            elif action == "delete_course":
                course_id = request.form.get("course_id", type=int)
                cursor.execute("DELETE FROM courses WHERE id = %s", (course_id,))
                connection.commit()
                flash("Course deleted.")

            elif action == "delete_student":
                student_id = request.form.get("student_id", type=int)

                cursor.execute(
                    "SELECT user_id FROM students WHERE id = %s",
                    (student_id,)
                )
                student = cursor.fetchone()

                if student:
                    cursor.execute("DELETE FROM users WHERE id = %s", (student[0],))
                    connection.commit()
                    flash("Student account deleted.")

        except Exception:
            connection.rollback()
            flash("Action failed. Check for duplicate values or invalid details.")
        finally:
            cursor.close()
            connection.close()

        return redirect(url_for("admin_dashboard"))

    students = fetch_all(
        """
        SELECT s.id, s.roll_no, s.department, s.semester, u.name, u.email
        FROM students s JOIN users u ON s.user_id = u.id
        ORDER BY s.roll_no
        """
    )

    teachers = fetch_all(
        """
        SELECT t.id, t.employee_id, t.department, t.designation,
               u.name, u.email
        FROM teachers t JOIN users u ON t.user_id = u.id
        ORDER BY u.name
        """
    )

    courses = fetch_all("SELECT * FROM courses ORDER BY course_code")

    marks_records = fetch_all(
        """
        SELECT m.id, u.name, s.roll_no, c.course_name,
               c.course_code, m.marks
        FROM marks m
        JOIN students s ON m.student_id = s.id
        JOIN users u ON s.user_id = u.id
        JOIN courses c ON m.course_id = c.id
        ORDER BY s.roll_no, c.course_code
        """
    )

    return render_template(
        "ADMINDASHBOARD.HTML",
        students=students,
        teachers=teachers,
        courses=courses,
        marks_records=marks_records
    )


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.")
    return redirect(url_for("login"))


if __name__ == "__main__":
    app.run(debug=True)
