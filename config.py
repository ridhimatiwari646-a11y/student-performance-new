"""Application configuration.

All secrets and environment-specific values come from environment variables
(loaded from a local `.env` file in development). Nothing sensitive is
hard-coded here.
"""
import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.engine import URL

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _bool(name, default=False):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _database_uri():
    """DATABASE_URL wins; otherwise build a MySQL URL from DB_* parts.

    Building with URL.create() means passwords containing special
    characters (@, !, /, ...) do not need manual URL-escaping.
    """
    url = os.environ.get("DATABASE_URL")
    if url:
        return url

    if os.environ.get("DB_NAME"):
        return URL.create(
            "mysql+mysqlconnector",
            username=os.environ.get("DB_USER", "root"),
            password=os.environ.get("DB_PASSWORD", ""),
            host=os.environ.get("DB_HOST", "localhost"),
            port=int(os.environ.get("DB_PORT", "3306")),
            database=os.environ["DB_NAME"],
        ).render_as_string(hide_password=False)

    return None


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY")

    SQLALCHEMY_DATABASE_URI = _database_uri()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True, "pool_recycle": 280}

    # Sessions: cookie hardening + 30-minute sliding inactivity timeout.
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _bool("SESSION_COOKIE_SECURE", False)
    PERMANENT_SESSION_LIFETIME = timedelta(
        minutes=int(os.environ.get("SESSION_TIMEOUT_MINUTES", "30"))
    )
    SESSION_REFRESH_EACH_REQUEST = True
    REMEMBER_COOKIE_HTTPONLY = True

    # CSRF tokens live as long as the session.
    WTF_CSRF_TIME_LIMIT = None

    # Rate limiting. Use a shared store (e.g. redis://) when running
    # several worker processes in production.
    RATELIMIT_STORAGE_URI = os.environ.get("RATELIMIT_STORAGE_URI", "memory://")
    RATELIMIT_HEADERS_ENABLED = True

    # Account lockout after repeated failed logins.
    MAX_FAILED_LOGINS = int(os.environ.get("MAX_FAILED_LOGINS", "5"))
    LOCKOUT_MINUTES = int(os.environ.get("LOCKOUT_MINUTES", "15"))

    LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO")
    LOG_DIR = os.environ.get("LOG_DIR", str(BASE_DIR / "logs"))

    # Institution / features
    INSTITUTION_NAME = os.environ.get("INSTITUTION_NAME", "Student Performance Analytics")
    APP_BASE_URL = os.environ.get("APP_BASE_URL", "")  # used in email links
    ALLOW_SELF_REGISTRATION = _bool("ALLOW_SELF_REGISTRATION", True)
    REQUIRE_EMAIL_VERIFICATION = _bool("REQUIRE_EMAIL_VERIFICATION", False)
    REQUIRE_2FA_FOR_ADMINS = _bool("REQUIRE_2FA_FOR_ADMINS", False)
    ATTENDANCE_THRESHOLD = int(os.environ.get("ATTENDANCE_THRESHOLD", "75"))
    REEVALUATION_WINDOW_DAYS = int(os.environ.get("REEVALUATION_WINDOW_DAYS", "15"))
    PASSWORD_RESET_HOURS = int(os.environ.get("PASSWORD_RESET_HOURS", "2"))
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # uploads (Excel/CSV) up to 5 MB

    # Email. Without MAIL_SERVER, emails are written to instance/mail_outbox/.
    MAIL_SERVER = os.environ.get("MAIL_SERVER", "")
    MAIL_PORT = int(os.environ.get("MAIL_PORT", "587"))
    MAIL_USE_TLS = _bool("MAIL_USE_TLS", True)
    MAIL_USERNAME = os.environ.get("MAIL_USERNAME", "")
    MAIL_PASSWORD = os.environ.get("MAIL_PASSWORD", "")
    MAIL_FROM = os.environ.get("MAIL_FROM", "no-reply@example.edu")


class DevelopmentConfig(Config):
    DEBUG = True
    SECRET_KEY = Config.SECRET_KEY or "dev-only-insecure-key"
    SQLALCHEMY_DATABASE_URI = (
        Config.SQLALCHEMY_DATABASE_URI
        or f"sqlite:///{BASE_DIR / 'instance' / 'dev.db'}"
    )


class TestingConfig(Config):
    TESTING = True
    SECRET_KEY = "testing-key"
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    SQLALCHEMY_ENGINE_OPTIONS = {}
    WTF_CSRF_ENABLED = False
    RATELIMIT_ENABLED = False


class ProductionConfig(Config):
    DEBUG = False
    SESSION_COOKIE_SECURE = _bool("SESSION_COOKIE_SECURE", True)
    REMEMBER_COOKIE_SECURE = True

    @classmethod
    def validate(cls):
        missing = [
            name for name, value in (
                ("SECRET_KEY", cls.SECRET_KEY),
                ("DATABASE_URL or DB_NAME", cls.SQLALCHEMY_DATABASE_URI),
            ) if not value
        ]
        if missing:
            raise RuntimeError(
                "Missing required production settings: " + ", ".join(missing)
            )
        if len(cls.SECRET_KEY) < 32:
            raise RuntimeError("SECRET_KEY must be at least 32 characters.")


CONFIGS = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}
