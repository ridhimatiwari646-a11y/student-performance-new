# Deploying on the college server (simple setup)

No Docker, no Nginx required. You need **Python 3.9+** and **MySQL 8**
(or MariaDB). The app runs with Waitress, a production web server written in
Python that works on both Windows and Linux.

---

## 1. Create the database

In MySQL (Workbench or the `mysql` command):

```sql
CREATE DATABASE student_performance CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'spa_app'@'localhost' IDENTIFIED BY 'choose-a-strong-password';
GRANT ALL PRIVILEGES ON student_performance.* TO 'spa_app'@'localhost';
FLUSH PRIVILEGES;
```

Use this dedicated user — never `root`.

## 2. Copy the project and install

```bash
cd C:\spa                                  # or /opt/spa on Linux
python -m venv .venv
.venv\Scripts\activate                     # Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env                     # Linux: cp .env.example .env
```

## 3. Edit `.env`

The important lines:

```ini
FLASK_ENV=production
SECRET_KEY=<paste the output of: python -c "import secrets; print(secrets.token_hex(32))">

DB_HOST=localhost
DB_USER=spa_app
DB_PASSWORD=choose-a-strong-password
DB_NAME=student_performance

INSTITUTION_NAME=Your College Name
APP_BASE_URL=https://results.yourcollege.edu    # the address people will type
PORT=8000

# If you will NOT use HTTPS (only inside the campus LAN), also set:
# SESSION_COOKIE_SECURE=false
```

For password-reset emails, fill in `MAIL_SERVER`, `MAIL_USERNAME`,
`MAIL_PASSWORD` (for Gmail/Google Workspace use an app password, server
`smtp.gmail.com`, port 587). Without it, emails are saved as files in
`instance/mail_outbox/`.

## 4. Create the tables and the first admin

```bash
flask db upgrade
flask create-admin
```

## 5. Start the server

**Windows:** double-click `start-server.bat`
**Linux:** `./start-server.sh`

Both run any pending database upgrades and then start the server on the port in
`.env`. Visit `http://<server-ip>:8000`.

### Start automatically when the server boots

**Windows (Task Scheduler)**
1. Task Scheduler → *Create Task*.
2. General: "Run whether user is logged on or not".
3. Trigger: *At startup*.
4. Action: *Start a program* → `C:\spa\start-server.bat`, "Start in": `C:\spa`.

**Linux (systemd)** — create `/etc/systemd/system/spa.service`:

```ini
[Unit]
Description=Student Performance Analytics
After=network.target mysql.service

[Service]
WorkingDirectory=/opt/spa
ExecStart=/opt/spa/start-server.sh
Restart=always
User=www-data

[Install]
WantedBy=multi-user.target
```

then `sudo systemctl enable --now spa`.

## 6. HTTPS (strongly recommended)

Passwords and marks must not travel unencrypted outside the campus network.
Ask your IT team to put the app behind the college's existing web server or
reverse proxy (IIS with URL Rewrite, Nginx, Apache or Caddy), forwarding to
`http://127.0.0.1:8000`. Then set in `.env`:

```ini
HOST=127.0.0.1
TRUSTED_PROXY=127.0.0.1
SESSION_COOKIE_SECURE=true
```

## 7. Daily backups

`flask backup` writes a full database dump to `instance/backups/` and keeps the
newest 14. MySQL backups need the `mysqldump` tool (installed with MySQL).

- **Windows:** Task Scheduler → daily trigger → run `C:\spa\backup.bat`.
- **Linux:** `crontab -e` and add
  `30 2 * * * cd /opt/spa && .venv/bin/flask backup`

Copy the backup folder to another machine or cloud drive regularly. Admins can
also create and download backups from **Backup & export** in the app.

## 8. Updating to a new version

```bash
flask backup
git pull                     # or copy the new files over
pip install -r requirements.txt
flask db upgrade
```

Then restart the server (close and re-run `start-server`, or
`sudo systemctl restart spa`).

## Notes

- **Logs:** `logs/app.log` (rotated automatically).
- **Rate limiting:** limits are kept in memory per server process. That's fine
  for this setup (one `serve.py` process). If you ever run several processes,
  set `RATELIMIT_STORAGE_URI=redis://localhost:6379`.
- **Privacy:** the database holds personal data of students. Restrict who can
  log in to the server, keep backups secure, and follow your college's data
  policy and India's DPDP Act.
