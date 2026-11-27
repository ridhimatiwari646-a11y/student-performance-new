"""Application factory."""
import logging
import os
from logging.handlers import RotatingFileHandler

from flask import Flask, session
from sqlalchemy import event
from sqlalchemy.engine import Engine

from config import CONFIGS

from .extensions import csrf, db, limiter, login_manager, migrate


def create_app(config_name=None):
    config_name = config_name or os.environ.get("FLASK_ENV", "development")
    config_class = CONFIGS.get(config_name)
    if config_class is None:
        raise RuntimeError(f"Unknown FLASK_ENV '{config_name}'.")
    if hasattr(config_class, "validate"):
        config_class.validate()

    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_class)
    app.config["ENV_NAME"] = config_name

    if app.config.get("BEHIND_PROXY"):
        # Hosted behind a reverse proxy (PythonAnywhere, Nginx, IIS...): trust its
        # X-Forwarded-For / -Proto headers so rate limits, audit IPs and HTTPS
        # detection see the real visitor instead of the proxy.
        from werkzeug.middleware.proxy_fix import ProxyFix
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    os.makedirs(app.instance_path, exist_ok=True)

    _init_extensions(app)
    _register_blueprints(app)
    _register_guards(app)
    _register_template_helpers(app)
    _configure_logging(app)
    _register_security_headers(app)

    from .errors import register_error_handlers
    register_error_handlers(app)

    from .cli import register_cli
    register_cli(app)

    return app


def _init_extensions(app):
    db.init_app(app)
    migrate.init_app(app, db, render_as_batch=True)
    csrf.init_app(app)
    limiter.init_app(app)

    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please log in first."
    login_manager.login_message_category = "error"
    login_manager.session_protection = "basic"

    from .models import User

    @login_manager.user_loader
    def load_user(user_id):
        user = db.session.get(User, int(user_id))
        # Deactivated or locked accounts are logged out on their next request.
        if user is None or not user.is_active:
            return None
        return user

    @app.before_request
    def make_session_permanent():
        # Enables the sliding PERMANENT_SESSION_LIFETIME inactivity timeout.
        session.permanent = True


@event.listens_for(Engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection, connection_record):
    """SQLite ignores ON DELETE CASCADE unless foreign keys are switched on."""
    if dbapi_connection.__class__.__module__.startswith("sqlite3"):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def _register_blueprints(app):
    from .routes.account import bp as account_bp
    from .routes.admin import bp as admin_bp
    from .routes.analytics import bp as analytics_bp
    from .routes.api import bp as api_bp
    from .routes.auth import bp as auth_bp
    from .routes.hod import bp as hod_bp
    from .routes.main import bp as main_bp
    from .routes.student import bp as student_bp
    from .routes.teacher import bp as teacher_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(account_bp, url_prefix="/account")
    app.register_blueprint(student_bp, url_prefix="/student")
    app.register_blueprint(teacher_bp, url_prefix="/teacher")
    app.register_blueprint(hod_bp, url_prefix="/hod")
    app.register_blueprint(admin_bp, url_prefix="/admin")
    app.register_blueprint(analytics_bp, url_prefix="/analytics")
    app.register_blueprint(api_bp, url_prefix="/api/v1")


ALWAYS_ALLOWED = {"static", "auth.logout", "account.change_password",
                  "account.two_factor", "main.healthz", "api.health"}


def _register_guards(app):
    from flask import flash, redirect, request, url_for
    from flask_login import current_user

    @app.before_request
    def enforce_account_requirements():
        if not current_user.is_authenticated or request.endpoint in ALWAYS_ALLOWED:
            return None
        if current_user.must_change_password:
            flash("Please set a new password before continuing.", "error")
            return redirect(url_for("account.change_password"))
        if (app.config.get("REQUIRE_2FA_FOR_ADMINS") and current_user.is_admin
                and not current_user.totp_enabled):
            flash("Administrators must turn on two-factor authentication.", "error")
            return redirect(url_for("account.two_factor"))
        return None


def _register_template_helpers(app):
    from flask_login import current_user

    from .navigation import nav_for

    @app.context_processor
    def inject_globals():
        from datetime import date

        from .models import AcademicTerm

        nav, unread, term = [], 0, None
        if current_user.is_authenticated:
            nav = nav_for(current_user)
            unread = current_user.unread_notifications
            term = AcademicTerm.current()
        return {"nav": nav, "unread_count": unread, "current_term": term,
                "current_date": date.today(),
                "institution": app.config["INSTITUTION_NAME"]}

    @app.template_filter("initials")
    def initials(name):
        parts = [p for p in (name or "").replace(".", " ").split()
                 if p.lower() not in ("dr", "prof", "mr", "mrs", "ms")]
        return "".join(p[0] for p in parts[:2]).upper() or "?"

    @app.template_filter("dt")
    def format_datetime(value, fmt="%d %b %Y, %H:%M"):
        return value.strftime(fmt) if value else "—"

    @app.template_filter("d")
    def format_date(value, fmt="%d %b %Y"):
        return value.strftime(fmt) if value else "—"

    @app.template_filter("num")
    def format_number(value, digits=2):
        if value is None or value == "":
            return "—"
        try:
            return f"{float(value):.{digits}f}"
        except (TypeError, ValueError):
            return value


def _configure_logging(app):
    level = getattr(logging, app.config["LOG_LEVEL"].upper(), logging.INFO)
    app.logger.setLevel(level)

    if app.config["ENV_NAME"] != "production":
        return

    os.makedirs(app.config["LOG_DIR"], exist_ok=True)
    handler = RotatingFileHandler(
        os.path.join(app.config["LOG_DIR"], "app.log"),
        maxBytes=5 * 1024 * 1024, backupCount=10,
    )
    handler.setFormatter(logging.Formatter(
        "%(asctime)s %(levelname)s [%(name)s] %(message)s"
    ))
    handler.setLevel(level)
    app.logger.addHandler(handler)


def _register_security_headers(app):
    @app.after_request
    def set_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault(
            "Referrer-Policy", "strict-origin-when-cross-origin"
        )
        # Scripts and styles are only loaded from our own /static folder.
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; object-src 'none'; "
            "base-uri 'self'; form-action 'self'; frame-ancestors 'none'",
        )
        if app.config.get("SESSION_COOKIE_SECURE"):
            response.headers.setdefault(
                "Strict-Transport-Security",
                "max-age=31536000; includeSubDomains",
            )
        return response
