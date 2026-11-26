"""Password policy and small security helpers."""
import re

from werkzeug.security import generate_password_hash, check_password_hash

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
