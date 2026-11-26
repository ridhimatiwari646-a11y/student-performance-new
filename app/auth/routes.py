from flask import current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_user, logout_user
from sqlalchemy.exc import IntegrityError

from ..extensions import db, limiter
from ..main.routes import dashboard_url_for
from ..models import Student, User
from ..security import burn_password_check, password_error_message
from . import bp

MAX_SEMESTER = 8


@bp.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute; 50 per hour", methods=["POST"])
def login():
    if current_user.is_authenticated:
        return redirect(dashboard_url_for(current_user))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        log = current_app.logger

        user = User.query.filter_by(email=email).first()

        if user is None:
            burn_password_check(password)
            log.info("Failed login for unknown email from %s", request.remote_addr)
            flash("Invalid email or password.", "error")
            return redirect(url_for("auth.login"))

        if user.is_locked():
            log.warning("Login attempt on locked account user_id=%s", user.id)
            flash(
                "Too many failed attempts. This account is temporarily locked. "
                "Try again later.", "error",
            )
            return redirect(url_for("auth.login"))

        if not user.check_password(password):
            user.register_failed_login(
                current_app.config["MAX_FAILED_LOGINS"],
                current_app.config["LOCKOUT_MINUTES"],
            )
            db.session.commit()
            if user.is_locked():
                log.warning("Account locked after failed logins user_id=%s", user.id)
            else:
                log.info("Failed login user_id=%s", user.id)
            flash("Invalid email or password.", "error")
            return redirect(url_for("auth.login"))

        if not user.is_active:
            flash("This account has been deactivated. Contact the administrator.",
                  "error")
            return redirect(url_for("auth.login"))

        if user.profile is None:
            flash("Your account profile is incomplete. Contact the administrator.",
                  "error")
            return redirect(url_for("auth.login"))

        user.register_successful_login()
        db.session.commit()

        login_user(user)
        log.info("Login user_id=%s role=%s", user.id, user.role)
        return redirect(dashboard_url_for(user))

    return render_template("auth/login.html")


@bp.route("/register", methods=["GET", "POST"])
@limiter.limit("5 per minute; 20 per hour", methods=["POST"])
def register():
    if current_user.is_authenticated:
        return redirect(dashboard_url_for(current_user))

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        roll_no = request.form.get("roll_no", "").strip()
        department = request.form.get("department", "").strip()
        semester = request.form.get("semester", type=int)

        form = dict(name=name, email=email, roll_no=roll_no,
                    department=department, semester=semester)

        def fail(message):
            flash(message, "error")
            return render_template("auth/register.html", form=form), 400

        if not all([name, email, password, roll_no, department, semester]):
            return fail("Please complete all fields.")
        if len(name) > 100 or len(email) > 100 or len(roll_no) > 30 \
                or len(department) > 50:
            return fail("One of the fields is too long.")
        if "@" not in email:
            return fail("Enter a valid email address.")
        if not 1 <= semester <= MAX_SEMESTER:
            return fail("Enter a valid semester.")

        password_error = password_error_message(password, email, name)
        if password_error:
            return fail(password_error)

        if User.query.filter_by(email=email).first():
            return fail("This email is already registered.")
        if Student.query.filter_by(roll_no=roll_no).first():
            return fail("This roll number is already registered.")

        user = User(name=name, email=email, role="student")
        user.set_password(password)
        user.student = Student(roll_no=roll_no, department=department,
                               semester=semester)
        db.session.add(user)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return fail("This email or roll number is already registered.")

        current_app.logger.info("Student registered user_id=%s", user.id)
        flash("Student account created. Please log in.", "success")
        return redirect(url_for("auth.login"))

    return render_template("auth/register.html", form={})


@bp.route("/logout", methods=["POST"])
def logout():
    if current_user.is_authenticated:
        current_app.logger.info("Logout user_id=%s", current_user.id)
    logout_user()
    flash("You have been logged out.", "success")
    return redirect(url_for("auth.login"))
