"""Sending email.

If MAIL_SERVER is not configured, messages are written as text files to
instance/mail_outbox/ so password-reset and verification links can still be
used during development.
"""
import os
import smtplib
from datetime import datetime
from email.message import EmailMessage

from flask import current_app, url_for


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
