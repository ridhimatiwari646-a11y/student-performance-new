"""Signed, expiring tokens for password reset and email verification.

The reset token embeds part of the current password hash, so it stops
working as soon as the password changes (single use).
"""
import hashlib

from flask import current_app
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from ..extensions import db
from ..models import User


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


def make_verify_token(user):
    return _serializer("email-verify").dumps({"uid": user.id, "email": user.email})


def read_verify_token(token, max_age=7 * 24 * 3600):
    try:
        data = _serializer("email-verify").loads(token, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None
    user = db.session.get(User, data.get("uid"))
    if user is None or user.email != data.get("email"):
        return None
    return user
