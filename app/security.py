"""Security: password policy and hashing, role decorators and per-object permissions."""
import re

from functools import wraps

from flask import abort
from flask_login import current_user, login_required
from werkzeug.security import check_password_hash, generate_password_hash

MIN_PASSWORD_LENGTH = 8

# PBKDF2 works on every Python build (scrypt is missing on some macOS builds).
PASSWORD_HASH_METHOD = "pbkdf2:sha256:600000"


def hash_password(password):
    return generate_password_hash(password, method=PASSWORD_HASH_METHOD)

# Used to spend the same time hashing when an email does not exist, so
# response timing does not reveal which emails are registered.
_DUMMY_HASH = hash_password("timing-equaliser-not-a-real-password")


def password_problems(password, email="", name=""):
    """Return a list of human-readable reasons the password is too weak."""
    problems = []
    if len(password) < MIN_PASSWORD_LENGTH:
        problems.append(f"be at least {MIN_PASSWORD_LENGTH} characters long")
    if len(password) > 128:
        problems.append("be at most 128 characters long")
    if not re.search(r"[A-Za-z]", password):
        problems.append("contain at least one letter")
    if not re.search(r"\d", password):
        problems.append("contain at least one number")

    lowered = password.lower()
    local_part = email.split("@")[0].lower() if email else ""
    if local_part and len(local_part) >= 4 and local_part in lowered:
        problems.append("not contain your email address")
    if name and len(name) >= 4 and name.lower().replace(" ", "") in lowered:
        problems.append("not contain your name")
    return problems


def password_error_message(password, email="", name=""):
    problems = password_problems(password, email, name)
    if not problems:
        return None
    return "Password must " + ", ".join(problems) + "."


def burn_password_check(password):
    check_password_hash(_DUMMY_HASH, password)


# ==========================================================================
# Roles and permissions
# ==========================================================================

def role_required(*roles):
    """Allow only logged-in users whose role is in `roles`; otherwise 403."""
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapper(*args, **kwargs):
            if current_user.role not in roles:
                abort(403)
            return view(*args, **kwargs)
        return wrapper
    return decorator


def hod_required(view):
    """Teachers who head at least one department (admins are allowed too)."""
    @wraps(view)
    @login_required
    def wrapper(*args, **kwargs):
        if not (current_user.is_admin or current_user.is_hod):
            abort(403)
        return view(*args, **kwargs)
    return wrapper


# --- object-level permissions ---------------------------------------------

def is_hod_of(user, department):
    return (department is not None and user.role == "teacher" and user.teacher
            and department.hod_id == user.teacher.id)


def can_view_offering(user, offering):
    if user.is_admin:
        return True
    if user.role == "teacher" and user.teacher:
        if offering.teacher_id == user.teacher.id:
            return True
        return is_hod_of(user, offering.department)
    return False


def can_edit_marks(user, offering):
    """Teachers edit only their own offerings, and only while in draft."""
    if offering.marks_status != "draft":
        return False
    if user.is_admin:
        return True
    return user.role == "teacher" and user.teacher and offering.teacher_id == user.teacher.id


def can_review_offering(user, offering):
    """HOD of the offering's department, or admin."""
    return user.is_admin or is_hod_of(user, offering.department)


def can_view_department(user, department):
    return user.is_admin or is_hod_of(user, department)


def get_offering_or_404(offering_id, check=can_view_offering):
    from .extensions import db
    from .models import CourseOffering

    offering = db.session.get(CourseOffering, offering_id) or abort(404)
    if not check(current_user, offering):
        abort(403)
    return offering


def get_department_or_404(department_id):
    from .extensions import db
    from .models import Department

    department = db.session.get(Department, department_id) or abort(404)
    if not can_view_department(current_user, department):
        abort(403)
    return department
