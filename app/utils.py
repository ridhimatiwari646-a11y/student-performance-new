"""Small shared helpers."""
from datetime import date, datetime
from decimal import Decimal, InvalidOperation


def parse_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    value = str(value or "").strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None


def parse_decimal(value, low=None, high=None):
    """Decimal from user input, or None if invalid / out of range."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        value = str(value)
    value = str(value).strip()
    if value == "":
        return None
    try:
        number = Decimal(value)
    except InvalidOperation:
        return None
    if not number.is_finite():
        return None
    if low is not None and number < low:
        return None
    if high is not None and number > high:
        return None
    return number.quantize(Decimal("0.01"))


def parse_int(value, low=None, high=None):
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    if low is not None and number < low:
        return None
    if high is not None and number > high:
        return None
    return number


def is_valid_email(email):
    email = (email or "").strip()
    if len(email) > 100 or email.count("@") != 1:
        return False
    local, domain = email.split("@")
    return bool(local) and "." in domain and not domain.startswith(".") \
        and not domain.endswith(".") and " " not in email
