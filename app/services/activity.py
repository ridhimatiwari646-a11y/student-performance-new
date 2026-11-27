"""Activity: audit trail, in-app notifications and database backups.
"""
from datetime import datetime
import glob
import json
import os
import shutil
import sqlite3
import subprocess

from flask import current_app, has_request_context, request
from flask_login import current_user

from ..extensions import db
from ..models import AuditLog, Notification


# ==========================================================================
# audit: Audit trail: who changed what, and when. Stored in the audit_logs table.
# ==========================================================================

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


# ==========================================================================
# notify: In-app notifications.
# ==========================================================================

def notify(users, message, link=None):
    """Queue a notification for each user (caller commits)."""
    seen = set()
    for user in users:
        user_id = getattr(user, "id", user)
        if user_id is None or user_id in seen:
            continue
        seen.add(user_id)
        db.session.add(Notification(user_id=user_id, message=message[:255],
                                    link=link))


def notify_once(user, message, link=None):
    """Notify unless an identical unread notification already exists."""
    exists = Notification.query.filter_by(user_id=user.id, message=message[:255],
                                          is_read=False).first()
    if not exists:
        notify([user], message, link)


# ==========================================================================
# backup: Database backups.
# ==========================================================================

class BackupError(RuntimeError):
    pass


def backup_dir():
    path = os.path.join(current_app.instance_path, "backups")
    os.makedirs(path, exist_ok=True)
    return path


def create_backup(keep=14):
    url = db.engine.url
    stamp = datetime.utcnow().strftime("%Y%m%d-%H%M%S")
    folder = backup_dir()

    if url.get_backend_name() == "sqlite":
        source_path = url.database
        if not source_path or not os.path.exists(source_path):
            raise BackupError("SQLite database file not found.")
        target = os.path.join(folder, f"spa-{stamp}.db")
        source = sqlite3.connect(source_path)
        dest = sqlite3.connect(target)
        try:
            source.backup(dest)
        finally:
            dest.close()
            source.close()
    elif url.get_backend_name() == "mysql":
        if not shutil.which("mysqldump"):
            raise BackupError("mysqldump is not installed on this server.")
        target = os.path.join(folder, f"spa-{stamp}.sql")
        env = dict(os.environ, MYSQL_PWD=url.password or "")
        cmd = ["mysqldump", "--single-transaction", "--routines",
               "-h", url.host or "localhost", "-P", str(url.port or 3306),
               "-u", url.username or "root", url.database]
        with open(target, "wb") as out:
            proc = subprocess.run(cmd, stdout=out, stderr=subprocess.PIPE, env=env,
                                  timeout=600)
        if proc.returncode != 0:
            os.remove(target)
            raise BackupError(proc.stderr.decode(errors="replace")[:500])
    else:
        raise BackupError(f"Backups are not supported for {url.get_backend_name()}.")

    files = sorted(glob.glob(os.path.join(folder, "spa-*")))
    for old in files[:-keep] if keep else []:
        os.remove(old)
    return target


def list_backups():
    folder = backup_dir()
    items = []
    for path in sorted(glob.glob(os.path.join(folder, "spa-*")), reverse=True):
        stat = os.stat(path)
        items.append({"name": os.path.basename(path), "size": stat.st_size,
                      "modified": datetime.utcfromtimestamp(stat.st_mtime)})
    return items
