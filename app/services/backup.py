"""Database backups.

SQLite: uses SQLite's online backup API (safe while the app is running).
MySQL:  runs `mysqldump` (must be installed on the server).
Backups go to instance/backups/ and only the newest `keep` are kept.
"""
import glob
import os
import shutil
import sqlite3
import subprocess
from datetime import datetime

from flask import current_app

from ..extensions import db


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
