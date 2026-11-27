"""Everyone: own account, password, two-factor auth, notifications."""
from flask import (
    Blueprint, abort, current_app, flash, redirect, render_template, request, session, url_for,
)
from flask_login import current_user, login_required

from ..extensions import db
from ..models import Announcement, Notification
from ..security import password_error_message
from ..services import accounts, activity

bp = Blueprint("account", __name__)

SETUP_KEY = "totp_setup_secret"


@bp.route("/")
@login_required
def overview():
    return render_template("account/overview.html")


@bp.route("/password", methods=["GET", "POST"])
@login_required
def change_password():
    if request.method == "POST":
        current = request.form.get("current", "")
        new = request.form.get("password", "")
        if not current_user.check_password(current):
            flash("Your current password is incorrect.", "error")
        elif new != request.form.get("confirm", ""):
            flash("The new passwords do not match.", "error")
        elif new == current:
            flash("Choose a password different from the current one.", "error")
        else:
            problem = password_error_message(new, current_user.email, current_user.name)
            if problem:
                flash(problem, "error")
            else:
                current_user.set_password(new)
                current_user.must_change_password = False
                activity.record("account.password_changed", current_user._get_current_object())
                db.session.commit()
                flash("Password changed.", "success")
                return redirect(url_for("main.dashboard"))
    return render_template("account/password.html")


@bp.route("/2fa", methods=["GET", "POST"])
@login_required
def two_factor():
    user = current_user._get_current_object()
    if request.method == "POST":
        action = request.form.get("action")
        if action == "start":
            session[SETUP_KEY] = accounts.generate_totp_secret()
        elif action == "confirm":
            secret = session.get(SETUP_KEY)
            if secret and accounts.verify_totp(secret, request.form.get("code")):
                user.totp_secret = secret
                user.totp_enabled = True
                session.pop(SETUP_KEY, None)
                activity.record("account.2fa_enabled", user)
                db.session.commit()
                flash("Two-factor authentication is on.", "success")
                return redirect(url_for("account.two_factor"))
            flash("That code is not valid. Check the time on your phone and try again.",
                  "error")
        elif action == "disable":
            if current_app.config["REQUIRE_2FA_FOR_ADMINS"] and user.is_admin:
                flash("Two-factor authentication is required for administrators.", "error")
            elif not user.check_password(request.form.get("password", "")):
                flash("Password is incorrect.", "error")
            else:
                user.totp_enabled = False
                user.totp_secret = None
                activity.record("account.2fa_disabled", user)
                db.session.commit()
                flash("Two-factor authentication is off.", "success")
                return redirect(url_for("account.two_factor"))
    secret = session.get(SETUP_KEY)
    return render_template(
        "account/two_factor.html", secret=secret,
        pretty_secret=accounts.format_totp_secret(secret) if secret else None,
        uri=accounts.totp_uri(secret, user.email,
                                  current_app.config["INSTITUTION_NAME"]) if secret else None)


@bp.route("/notifications")
@login_required
def notifications():
    items = (current_user.notifications.order_by(Notification.created_at.desc())
             .limit(100).all())
    return render_template("account/notifications.html", items=items)


@bp.route("/notifications/<int:notification_id>")
@login_required
def open_notification(notification_id):
    n = db.session.get(Notification, notification_id) or abort(404)
    if n.user_id != current_user.id:
        abort(404)
    n.is_read = True
    db.session.commit()
    if n.link and n.link.startswith("/"):
        return redirect(n.link)
    return redirect(url_for("account.notifications"))


@bp.route("/notifications/read-all", methods=["POST"])
@login_required
def read_all():
    Notification.query.filter_by(user_id=current_user.id, is_read=False) \
        .update({"is_read": True})
    db.session.commit()
    return redirect(url_for("account.notifications"))


@bp.route("/announcements")
@login_required
def announcements():
    q = Announcement.query.filter(Announcement.offering_id.is_(None))
    if current_user.role == "student":
        q = q.filter(Announcement.audience.in_(("all", "students")))
        dept_id = current_user.student.department_id if current_user.student else None
    elif current_user.role == "teacher":
        q = q.filter(Announcement.audience.in_(("all", "teachers")))
        dept_id = current_user.teacher.department_id if current_user.teacher else None
    else:
        dept_id = None
    if not current_user.is_admin:
        q = q.filter(db.or_(Announcement.department_id.is_(None),
                            Announcement.department_id == dept_id))
    return render_template("account/announcements.html",
                           items=q.order_by(Announcement.created_at.desc()).limit(50).all())
