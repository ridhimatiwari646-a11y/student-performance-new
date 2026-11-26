# Student Performance Analytics

A Flask web app for students, teachers and administrators to record and review
academic performance.

## Project layout

```
app/
  __init__.py        create_app() factory, security headers, logging
  extensions.py      db, migrate, csrf, login_manager, limiter
  models.py          User, Student, Teacher, Admin, Course, Mark
  security.py        password policy and hashing
  decorators.py      @role_required(...)
  errors.py          403 / 404 / 429 / 500 / CSRF handlers
  cli.py             flask create-admin, flask seed-demo
  services/grading.py   percentage, SGPA, pass/fail (pure functions)
  auth/ main/ student/ teacher/ admin/   blueprints (routes)
  templates/         base.html + one folder per blueprint
  static/            css/style.css, js/script.js
migrations/          Alembic database migrations
tests/               pytest test suite
config.py            Development / Testing / Production settings
wsgi.py              entry point
```

## First-time setup (development)

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # then edit .env
```

In `.env`, set `SECRET_KEY` and choose a database:

* **MySQL**: fill in the `DB_*` values (create a dedicated MySQL user;
  do not use root).
* **SQLite (quick local testing)**: `DATABASE_URL=sqlite:///dev.db`

Create the tables and the first admin:

```bash
flask db upgrade
flask create-admin
flask run
```

Optional demo data for an empty development database:

```bash
flask seed-demo
```

## Upgrading an existing database (created from the old DATABASE.SQL)

The first migration (`0001_baseline`) is the old schema, so tell Alembic it is
already there, then apply the newer migrations:

```bash
flask db stamp 0001_baseline
flask db upgrade
```

## Changing the database schema

1. Edit `app/models.py`.
2. `flask db migrate -m "describe the change"`, then review the generated file in `migrations/versions/`.
3. `flask db upgrade`

## Tests

```bash
python -m pytest
```

## Security features

| Feature | Where |
|---|---|
| Secrets only from environment / `.env` | `config.py` |
| CSRF token on every POST form | `CSRFProtect` in `extensions.py`, `csrf_token()` in templates |
| Login rate limit (10/min, 50/hour per IP) | `auth/routes.py` |
| Account lockout after 5 failed logins (15 min) | `User.register_failed_login` |
| Password policy (8+ chars, letter + number, not name/email) | `security.py` |
| PBKDF2-SHA256 password hashing | `security.py` |
| HttpOnly / SameSite / Secure cookies, 30-min inactivity timeout | `config.py` |
| Logout is POST-only | `auth/routes.py` |
| Security headers (CSP, X-Frame-Options, HSTS in production) | `app/__init__.py` |
| Role checks return 403 | `decorators.py` |
| Admin changes logged with admin id, old and new values | `admin/routes.py`, `logs/app.log` |

## Production

```bash
export FLASK_ENV=production    # plus SECRET_KEY (32+ chars) and DB settings
flask db upgrade
gunicorn -w 4 -b 127.0.0.1:8000 wsgi:app
```

Run it behind Nginx with HTTPS. With more than one worker, set
`RATELIMIT_STORAGE_URI=redis://localhost:6379` so rate limits are shared.
Production startup refuses to run without a strong `SECRET_KEY`.
