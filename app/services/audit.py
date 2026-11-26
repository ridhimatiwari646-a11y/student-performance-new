"""Audit trail: who changed what, and when. Stored in the audit_logs table."""
import json

from flask import current_app, has_request_context, request
from flask_login import current_user

from ..extensions import db
from ..models import AuditLog


def _ip():
    if not has_request_context():
        return None
    return (request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
            or request.remote_addr)


def record(action, entity=None, entity_type=None, entity_id=None, user=None,
           **details):
    """Add an audit entry to the current transaction (caller commits)."""
    if user is None and has_request_context() and current_user.is_authenticated:
        user = current_user
    if entity is not None:
        entity_type = entity_type or type(entity).__name__
        entity_id = entity_id or getattr(entity, "id", None)
    entry = AuditLog(
        user_id=getattr(user, "id", None),
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        details=json.dumps(details, default=str, sort_keys=True) if details else None,
        ip_address=_ip(),
    )
    db.session.add(entry)
    current_app.logger.info("AUDIT %s user=%s %s#%s %s", action,
                            getattr(user, "id", None), entity_type, entity_id,
                            entry.details or "")
    return entry
