from functools import wraps

from flask import abort
from flask_login import current_user, login_required

from .extensions import db
from .models import CourseOffering, Department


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
    offering = db.session.get(CourseOffering, offering_id) or abort(404)
    if not check(current_user, offering):
        abort(403)
    return offering


def get_department_or_404(department_id):
    department = db.session.get(Department, department_id) or abort(404)
    if not can_view_department(current_user, department):
        abort(403)
    return department
