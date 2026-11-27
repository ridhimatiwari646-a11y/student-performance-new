from flask import Blueprint, redirect, url_for
from flask_login import current_user, login_required

bp = Blueprint("main", __name__)


DASHBOARDS = {
    "student": "student.dashboard",
    "teacher": "teacher.dashboard",
    "admin": "admin.dashboard",
}


def dashboard_url_for(user):
    return url_for(DASHBOARDS.get(user.role, "auth.login"))


@bp.route("/")
def home():
    if current_user.is_authenticated:
        return redirect(dashboard_url_for(current_user))
    return redirect(url_for("auth.login"))


@bp.route("/dashboard")
@login_required
def dashboard():
    return redirect(dashboard_url_for(current_user))


@bp.route("/healthz")
def healthz():
    return {"status": "ok"}
