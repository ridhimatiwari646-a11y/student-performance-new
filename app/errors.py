from flask import flash, redirect, render_template, request, url_for
from flask_wtf.csrf import CSRFError

from .extensions import db


def register_error_handlers(app):
    @app.errorhandler(CSRFError)
    def csrf_error(error):
        app.logger.warning("CSRF failure on %s: %s", request.path, error.description)
        flash("Your form expired or was invalid. Please try again.", "error")
        return redirect(request.referrer or url_for("main.home"))

    @app.errorhandler(403)
    def forbidden(error):
        return render_template("errors/error.html", code=403,
                               title="Access denied",
                               message="You are not authorised to view this page."), 403

    @app.errorhandler(404)
    def not_found(error):
        return render_template("errors/error.html", code=404,
                               title="Page not found",
                               message="The page you requested does not exist."), 404

    @app.errorhandler(429)
    def too_many_requests(error):
        return render_template("errors/error.html", code=429,
                               title="Too many requests",
                               message="Please wait a moment before trying again."), 429

    @app.errorhandler(500)
    def server_error(error):
        db.session.rollback()
        app.logger.exception("Unhandled error on %s", request.path)
        return render_template("errors/error.html", code=500,
                               title="Something went wrong",
                               message="An unexpected error occurred. "
                                       "Please try again later."), 500
