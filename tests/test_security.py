import pytest

from app import create_app
from app.models import User
from app.security import password_error_message
from app.services import accounts
from config import ProductionConfig
from .conftest import PASSWORD, login


def test_password_policy():
    assert password_error_message("short1") is not None
    assert password_error_message("onlyletters") is not None
    assert password_error_message("12345678") is not None
    assert password_error_message("rahul2024x", email="rahul2024@x.test") is not None
    assert password_error_message("Goodpass123") is None


def test_passwords_are_hashed(student):
    assert student.password_hash != PASSWORD
    assert student.password_hash.startswith("pbkdf2:sha256")
    assert student.check_password(PASSWORD)


def test_unsupported_hash_does_not_crash(student, db):
    student.password_hash = "scrypt:32768:8:1$abc$def"
    db.session.commit()
    assert student.check_password("anything") in (True, False)


def test_lockout_after_repeated_failures(client, app, student, db):
    for _ in range(app.config["MAX_FAILED_LOGINS"]):
        login(client, student.email, "wrong-password1")
    assert db.session.get(User, student.id).is_locked()
    response = login(client, student.email)
    assert response.headers["Location"].endswith("/login")


def test_security_headers(client):
    response = client.get("/login")
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "default-src 'self'" in response.headers["Content-Security-Policy"]


def test_session_cookie_flags(client, student):
    cookie = login(client, student.email).headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie and "Expires=" in cookie


def test_csrf_is_enforced_when_enabled(app, student):
    app.config["WTF_CSRF_ENABLED"] = True
    client = app.test_client()
    client.post("/login", data={"email": student.email, "password": PASSWORD})
    with client.session_transaction() as sess:
        assert "_user_id" not in sess


def test_production_requires_secret_key(monkeypatch):
    monkeypatch.setattr(ProductionConfig, "SECRET_KEY", None)
    with pytest.raises(RuntimeError):
        create_app("production")


def test_rate_limit_on_login(monkeypatch):
    from config import TestingConfig
    from app.extensions import db

    monkeypatch.setattr(TestingConfig, "RATELIMIT_ENABLED", True)
    app = create_app("testing")
    client = app.test_client()
    with app.app_context():
        db.create_all()
        codes = [client.post("/login", data={"email": "x@y.test", "password": "nope12345"})
                 .status_code for _ in range(11)]
        db.drop_all()
    assert codes[:10] == [302] * 10 and codes[10] == 429


def test_totp_roundtrip():
    secret = accounts.generate_totp_secret()
    assert accounts.verify_totp(secret, accounts.totp_now(secret))
    assert not accounts.verify_totp(secret, "000000") or accounts.totp_now(secret) == "000000"
    # RFC 6238 test vector (SHA1, T=59s): 94287082 -> last 6 digits 287082
    rfc_secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    assert accounts.totp_now(rfc_secret, at=59) == "287082"


def test_proxy_support_uses_real_visitor_ip(monkeypatch):
    from flask import request
    from config import TestingConfig

    monkeypatch.setattr(TestingConfig, "BEHIND_PROXY", True, raising=False)
    app = create_app("testing")

    @app.route("/_ip")
    def _ip():
        return {"ip": request.remote_addr, "scheme": request.scheme}

    data = app.test_client().get("/_ip", headers={"X-Forwarded-For": "203.0.113.7",
                                                  "X-Forwarded-Proto": "https"}).get_json()
    assert data == {"ip": "203.0.113.7", "scheme": "https"}
