import pytest

from app import create_app
from app.models import User
from app.security import password_error_message
from config import ProductionConfig
from .conftest import PASSWORD, login, make_user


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


def test_lockout_after_repeated_failures(client, app, student, db):
    limit = app.config["MAX_FAILED_LOGINS"]
    for _ in range(limit):
        login(client, student.email, "wrong-password1")

    user = db.session.get(User, student.id)
    assert user.is_locked()

    # Even the correct password is refused while locked.
    response = login(client, student.email)
    assert response.headers["Location"].endswith("/login")
    with client.session_transaction() as sess:
        assert "_user_id" not in sess


def test_successful_login_resets_failed_attempts(client, student, db):
    login(client, student.email, "wrong-password1")
    assert db.session.get(User, student.id).failed_login_attempts == 1
    login(client, student.email)
    assert db.session.get(User, student.id).failed_login_attempts == 0


def test_deactivated_user_cannot_log_in(client, student, db):
    student.is_active = False
    db.session.commit()
    response = login(client, student.email)
    assert response.headers["Location"].endswith("/login")


def test_security_headers(client):
    response = client.get("/login")
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert "default-src 'self'" in response.headers["Content-Security-Policy"]


def test_session_cookie_flags(client, student):
    response = login(client, student.email)
    cookie = response.headers["Set-Cookie"]
    assert "HttpOnly" in cookie
    assert "SameSite=Lax" in cookie
    assert "Expires=" in cookie  # permanent session => inactivity timeout


def test_csrf_is_enforced_when_enabled(app, student):
    app.config["WTF_CSRF_ENABLED"] = True
    client = app.test_client()
    response = client.post("/login", data={"email": student.email,
                                           "password": PASSWORD})
    with client.session_transaction() as sess:
        assert "_user_id" not in sess
    assert response.status_code == 302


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
        codes = [
            client.post("/login", data={"email": "x@y.test",
                                        "password": "nope12345"}).status_code
            for _ in range(11)
        ]
        db.drop_all()
    assert codes[:10] == [302] * 10
    assert codes[10] == 429
