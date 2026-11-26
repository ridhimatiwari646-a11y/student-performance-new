from flask import (
    current_app, flash, redirect, render_template, request, session, url_for,
)
from flask_login import current_user, login_user, logout_user

from ..extensions import db, limiter
from ..main.routes import dashboard_url_for
from ..models import Batch, Department, User
from ..security import burn_password_check, password_error_message
from ..services import accounts, audit, tokens, totp
from ..services.mail import external_url, send_email
from ..utils import is_valid_email
from . import bp

PENDING_2FA_KEY = "pending_2fa_user"


def _finish_login(user):
    user.register_successful_login()
    audit.record("auth.login", user, user=user)
    db.session.commit()
    session.pop(PENDING_2FA_KEY, None)
    login_user(user)
    if user.must_change_password:
        flash("Please set a new password before continuing.", "error")
        return redirect(url_for("account.change_password"))
    return redirect(dashboard_url_for(user))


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
            flash("Too many failed attempts. This account is temporarily locked. "
                  "Try again later.", "error")
            return redirect(url_for("auth.login"))

        if not user.check_password(password):
            user.register_failed_login(current_app.config["MAX_FAILED_LOGINS"],
                                       current_app.config["LOCKOUT_MINUTES"])
            if user.is_locked():
                audit.record("auth.locked", user, user=user)
            db.session.commit()
            flash("Invalid email or password.", "error")
            return redirect(url_for("auth.login"))

        if not user.is_active:
            flash("This account has been deactivated. Contact the administrator.", "error")
            return redirect(url_for("auth.login"))
        if user.profile is None:
            flash("Your account profile is incomplete. Contact the administrator.", "error")
            return redirect(url_for("auth.login"))
        if current_app.config["REQUIRE_EMAIL_VERIFICATION"] and not user.email_verified:
            flash("Please verify your email address first. Check your inbox, or request "
                  "a new link below.", "error")
            return redirect(url_for("auth.resend_verification"))

        if user.totp_enabled:
            session[PENDING_2FA_KEY] = user.id
            return redirect(url_for("auth.login_2fa"))
        return _finish_login(user)

    return render_template("auth/login.html",
                           allow_register=current_app.config["ALLOW_SELF_REGISTRATION"])


@bp.route("/login/2fa", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])
def login_2fa():
    user_id = session.get(PENDING_2FA_KEY)
    user = db.session.get(User, user_id) if user_id else None
    if user is None or not user.totp_enabled:
        return redirect(url_for("auth.login"))
    if request.method == "POST":
        if totp.verify(user.totp_secret, request.form.get("code")):
            return _finish_login(user)
        user.register_failed_login(current_app.config["MAX_FAILED_LOGINS"],
                                   current_app.config["LOCKOUT_MINUTES"])
        db.session.commit()
        if user.is_locked():
            session.pop(PENDING_2FA_KEY, None)
            flash("Too many failed attempts. The account is temporarily locked.", "error")
            return redirect(url_for("auth.login"))
        flash("That code is not valid. Try the latest code from your app.", "error")
    return render_template("auth/login_2fa.html")


@bp.route("/register", methods=["GET", "POST"])
@limiter.limit("5 per minute; 20 per hour", methods=["POST"])
def register():
    if not current_app.config["ALLOW_SELF_REGISTRATION"]:
        flash("Self-registration is disabled. Contact the administrator.", "error")
        return redirect(url_for("auth.login"))
    if current_user.is_authenticated:
        return redirect(dashboard_url_for(current_user))

    batches = Batch.query.filter_by(is_active=True).order_by(Batch.name).all()
    departments = Department.query.order_by(Department.name).all()

    if request.method == "POST":
        form = {k: request.form.get(k, "").strip() for k in
                ("name", "email", "roll_no", "batch_id", "department_id", "semester")}
        password = request.form.get("password", "")

        def fail(message):
            flash(message, "error")
            return render_template("auth/register.html", form=form, batches=batches,
                                   departments=departments), 400

        batch = db.session.get(Batch, int(form["batch_id"])) if form["batch_id"].isdigit() \
            else None
        department = db.session.get(Department, int(form["department_id"])) \
            if form["department_id"].isdigit() else None
        if batches and batch is None:
            return fail("Select your batch.")
        if not batches and department is None and departments:
            return fail("Select your department.")
        if not password:
            return fail("Please complete all fields.")
        if not is_valid_email(form["email"]):
            return fail("Enter a valid email address.")
        problem = password_error_message(password, form["email"], form["name"])
        if problem:
            return fail(problem)

        user, _, errors = accounts.create_student(
            form["name"], form["email"], form["roll_no"],
            form["semester"] or None, department=department, batch=batch,
            password=password,
            verified=not current_app.config["REQUIRE_EMAIL_VERIFICATION"],
            must_change=False)
        if errors:
            return fail("Could not register: " + "; ".join(errors) + ".")
        db.session.flush()
        audit.record("auth.registered", user, user=user)
        db.session.commit()
        _send_verification(user)
        if current_app.config["REQUIRE_EMAIL_VERIFICATION"]:
            flash("Account created. Check your email for a verification link before "
                  "logging in.", "success")
        else:
            flash("Student account created. Please log in.", "success")
        return redirect(url_for("auth.login"))

    return render_template("auth/register.html", form={}, batches=batches,
                           departments=departments)


def _send_verification(user):
    link = external_url("auth.verify_email", token=tokens.make_verify_token(user))
    send_email(user.email, "Verify your email address",
               f"Hello {user.name},\n\nPlease confirm your email address by opening this "
               f"link:\n\n{link}\n\nIf you did not create an account, ignore this email.\n")


@bp.route("/verify/<token>")
def verify_email(token):
    user = tokens.read_verify_token(token)
    if user is None:
        flash("This verification link is invalid or has expired.", "error")
        return redirect(url_for("auth.resend_verification"))
    if not user.email_verified:
        user.email_verified = True
        audit.record("auth.email_verified", user, user=user)
        db.session.commit()
    flash("Email verified. You can now log in.", "success")
    return redirect(url_for("auth.login"))


@bp.route("/verify", methods=["GET", "POST"])
@limiter.limit("3 per minute; 10 per hour", methods=["POST"])
def resend_verification():
    if request.method == "POST":
        user = User.query.filter_by(email=request.form.get("email", "").strip().lower()).first()
        if user and not user.email_verified:
            _send_verification(user)
        flash("If that account needs verification, a new link has been sent.", "success")
        return redirect(url_for("auth.login"))
    return render_template("auth/resend_verification.html")


@bp.route("/forgot-password", methods=["GET", "POST"])
@limiter.limit("3 per minute; 10 per hour", methods=["POST"])
def forgot_password():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        user = User.query.filter_by(email=email).first()
        if user and user.is_active:
            link = external_url("auth.reset_password", token=tokens.make_reset_token(user))
            hours = current_app.config["PASSWORD_RESET_HOURS"]
            send_email(user.email, "Reset your password",
                       f"Hello {user.name},\n\nUse this link to choose a new password. It "
                       f"expires in {hours} hour(s) and works only once:\n\n{link}\n\n"
                       "If you did not ask for this, you can ignore this email.\n")
            audit.record("auth.reset_requested", user, user=user)
            db.session.commit()
        # Same message either way so emails cannot be enumerated.
        flash("If that email is registered, a reset link has been sent.", "success")
        return redirect(url_for("auth.login"))
    return render_template("auth/forgot_password.html")


@bp.route("/reset-password/<token>", methods=["GET", "POST"])
@limiter.limit("10 per hour", methods=["POST"])
def reset_password(token):
    user = tokens.read_reset_token(token)
    if user is None:
        flash("This reset link is invalid, expired, or already used.", "error")
        return redirect(url_for("auth.forgot_password"))
    if request.method == "POST":
        password = request.form.get("password", "")
        if password != request.form.get("confirm", ""):
            flash("The passwords do not match.", "error")
        else:
            problem = password_error_message(password, user.email, user.name)
            if problem:
                flash(problem, "error")
            else:
                user.set_password(password)
                user.must_change_password = False
                user.locked_until = None
                user.failed_login_attempts = 0
                user.email_verified = True  # they proved access to the inbox
                audit.record("auth.password_reset", user, user=user)
                db.session.commit()
                flash("Password changed. You can now log in.", "success")
                return redirect(url_for("auth.login"))
    return render_template("auth/reset_password.html")


@bp.route("/logout", methods=["POST"])
def logout():
    if current_user.is_authenticated:
        audit.record("auth.logout", current_user._get_current_object())
        db.session.commit()
    logout_user()
    session.pop(PENDING_2FA_KEY, None)
    flash("You have been logged out.", "success")
    return redirect(url_for("auth.login"))
