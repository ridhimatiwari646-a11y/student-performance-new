"""User accounts: creation, password-reset tokens, two-factor (TOTP) codes and email.
"""
from datetime import datetime
from email.message import EmailMessage
from urllib.parse import quote
import base64
import hashlib
import hmac
import os
import secrets
import smtplib
import string
import struct
import time

from flask import current_app, url_for
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from ..extensions import db
from ..models import Batch, Department, Student, Teacher, User
from ..security import password_error_message
from ..utils import is_valid_email, parse_int


# ==========================================================================
# accounts: Creating and updating user accounts (shared by forms and bulk import).
# ==========================================================================

def temporary_password():
    """Readable random password that satisfies the password policy."""
    alphabet = "".join(c for c in string.ascii_letters + string.digits if c not in "O0Il1")
    while True:
        password = "".join(secrets.choice(alphabet) for _ in range(10))
        if any(c.isdigit() for c in password) and any(c.isalpha() for c in password):
            return password


def find_department(value):
    value = str(value or "").strip()
    if not value:
        return None
    return (Department.query.filter(db.func.lower(Department.code) == value.lower()).first()
            or Department.query.filter(db.func.lower(Department.name) == value.lower()).first())


def find_batch(value):
    value = str(value or "").strip()
    if not value:
        return None
    return Batch.query.filter(db.func.lower(Batch.name) == value.lower()).first()


def _base_checks(name, email, password):
    errors = []
    if not name or len(name) > 100:
        errors.append("name is required (max 100 characters)")
    if not is_valid_email(email):
        errors.append("a valid email is required")
    elif User.query.filter_by(email=email).first():
        errors.append(f"email {email} is already registered")
    if password:
        problem = password_error_message(password, email, name)
        if problem:
            errors.append(problem.rstrip("."))
    return errors


def create_student(name, email, roll_no, semester=None, department=None, batch=None,
                   password=None, phone=None, admission_year=None, must_change=True):
    """Returns (user, temp_password, errors). Nothing is committed."""
    name, email, roll_no = (name or "").strip(), (email or "").strip().lower(), \
        str(roll_no or "").strip()
    errors = _base_checks(name, email, password)
    if not roll_no or len(roll_no) > 30:
        errors.append("roll number is required (max 30 characters)")
    elif Student.query.filter(db.func.lower(Student.roll_no) == roll_no.lower()).first():
        errors.append(f"roll number {roll_no} already exists")
    if batch is not None and department is None:
        department = batch.department
    semester = parse_int(semester, 1, 12) if semester not in (None, "") else \
        (batch.current_semester if batch else None)
    if semester is None:
        errors.append("semester must be between 1 and 12")
    if errors:
        return None, None, errors

    temp = None
    if not password:
        temp = password = temporary_password()
    user = User(name=name, email=email, role="student",
                must_change_password=must_change and temp is not None)
    user.set_password(password)
    user.student = Student(roll_no=roll_no, semester=semester,
                           department_id=department.id if department else None,
                           batch_id=batch.id if batch else None,
                           phone=(str(phone).strip()[:20] if phone else None),
                           admission_year=parse_int(admission_year, 1990, 2100)
                           if admission_year else (batch.admission_year if batch else None))
    db.session.add(user)
    return user, temp, []


def create_teacher(name, email, employee_id, designation, department=None, password=None,
                   phone=None):
    name, email = (name or "").strip(), (email or "").strip().lower()
    employee_id = str(employee_id or "").strip()
    designation = (designation or "").strip() or "Assistant Professor"
    errors = _base_checks(name, email, password)
    if not employee_id or len(employee_id) > 30:
        errors.append("employee ID is required (max 30 characters)")
    elif Teacher.query.filter_by(employee_id=employee_id).first():
        errors.append(f"employee ID {employee_id} already exists")
    if errors:
        return None, None, errors

    temp = None
    if not password:
        temp = password = temporary_password()
    user = User(name=name, email=email, role="teacher",
                must_change_password=temp is not None)
    user.set_password(password)
    user.teacher = Teacher(employee_id=employee_id, designation=designation[:60],
                           department_id=department.id if department else None,
                           phone=(str(phone).strip()[:20] if phone else None))
    db.session.add(user)
    return user, temp, []


# ==========================================================================
# tokens: Signed, expiring tokens for password reset and email verification.
# ==========================================================================

def _serializer(purpose):
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt=purpose)


def _fingerprint(user):
    return hashlib.sha256(user.password_hash.encode()).hexdigest()[:16]


def make_reset_token(user):
    return _serializer("password-reset").dumps({"uid": user.id, "fp": _fingerprint(user)})


def read_reset_token(token):
    max_age = current_app.config["PASSWORD_RESET_HOURS"] * 3600
    try:
        data = _serializer("password-reset").loads(token, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None
    user = db.session.get(User, data.get("uid"))
    if user is None or data.get("fp") != _fingerprint(user):
        return None
    return user


# ==========================================================================
# totp: Time-based one-time passwords (RFC 6238), compatible with Google
# ==========================================================================

def generate_totp_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _code(secret, counter, digits=6):
    padded = secret + "=" * (-len(secret) % 8)
    key = base64.b32decode(padded.upper())
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(value % 10 ** digits).zfill(digits)


def totp_now(secret, at=None, step=30):
    return _code(secret, int((at or time.time()) // step))


def verify_totp(secret, code, at=None, step=30, window=1):
    code = (code or "").strip().replace(" ", "")
    if not secret or not code.isdigit() or len(code) != 6:
        return False
    counter = int((at or time.time()) // step)
    return any(hmac.compare_digest(_code(secret, counter + d), code)
               for d in range(-window, window + 1))


def totp_uri(secret, account, issuer):
    return (f"otpauth://totp/{quote(issuer)}:{quote(account)}"
            f"?secret={secret}&issuer={quote(issuer)}&digits=6&period=30")


def format_totp_secret(secret):
    return " ".join(secret[i:i + 4] for i in range(0, len(secret), 4))


# ==========================================================================
# mail: Sending email.
# ==========================================================================

def external_url(endpoint, **values):
    base = current_app.config.get("APP_BASE_URL")
    if base:
        return base.rstrip("/") + url_for(endpoint, **values)
    return url_for(endpoint, _external=True, **values)


def send_email(to, subject, body):
    config = current_app.config
    message = EmailMessage()
    message["From"] = config["MAIL_FROM"]
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)

    if not config.get("MAIL_SERVER"):
        outbox = os.path.join(current_app.instance_path, "mail_outbox")
        os.makedirs(outbox, exist_ok=True)
        stamp = datetime.utcnow().strftime("%Y%m%d-%H%M%S-%f")
        path = os.path.join(outbox, f"{stamp}.txt")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(message.as_string())
        current_app.logger.info("Email to %s written to %s", to, path)
        if current_app.testing:
            current_app.extensions.setdefault("sent_mail", []).append(message)
        return True

    try:
        with smtplib.SMTP(config["MAIL_SERVER"], config["MAIL_PORT"], timeout=15) as smtp:
            if config.get("MAIL_USE_TLS"):
                smtp.starttls()
            if config.get("MAIL_USERNAME"):
                smtp.login(config["MAIL_USERNAME"], config["MAIL_PASSWORD"])
            smtp.send_message(message)
        return True
    except (OSError, smtplib.SMTPException):
        current_app.logger.exception("Failed to send email to %s", to)
        return False
