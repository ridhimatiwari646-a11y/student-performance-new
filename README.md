# Student Performance Analytics

A web portal for a college to record marks and attendance, publish results,
and analyse academic performance — for **students, teachers, heads of
department (HOD) and the examination cell (admin)**.

Built with Flask, SQLAlchemy and MySQL (SQLite for quick local testing).
Runs on Windows or Linux with a single command — no Docker needed.

## What it does

| Role | Features |
|---|---|
| **Student** | Dashboard (CGPA, SGPA, attendance, backlogs), results for every term, marks breakdown per assessment, attendance log with low-attendance warnings, PDF grade cards and transcript, re-evaluation requests, anonymous course feedback, personal analytics (SGPA trend, you vs class, rank/percentile, what-if calculator) |
| **Teacher** | Only their assigned courses; assessment plan (mid-term, quizzes, end-term… with weightages); marks entry grid or Excel upload; draft → submit workflow; daily attendance register; class announcements; early-warning list of at-risk students; course analytics |
| **HOD** | Approve or return submitted marks, assign teachers to courses, department analytics (subject difficulty, faculty pass rates, batch CGPA, attendance heatmap, term trends) |
| **Admin / exam cell** | Departments, programs, batches, terms, courses, offerings; bulk import of students and teachers from Excel; publish results; promote batches; grading scheme; re-evaluations; announcements; audit log; backups; full Excel export; institution analytics |
| **Everyone** | Forgot/reset password by email, change password, optional two-factor authentication (authenticator app), notifications, light/dark theme, mobile-friendly pages |

### How results flow

```
Teacher enters marks (draft) ──submit──▶ HOD reviews ──approve──▶ Exam cell publishes ──▶ Students see results
                    ▲                         │
                    └──────── return ─────────┘   (every step is in the audit log)
```

Final % = weighted sum of the assessment components. The grade comes from the
admin-configurable grading scheme (default O / A+ / A / B+ / B / C / F, with 40% to pass).
SGPA and CGPA are credit-weighted; CGPA uses the latest attempt of each course,
so cleared backlogs replace failed attempts.

## Quick start (on your computer)

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows   (Linux/macOS: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env            # Linux/macOS: cp .env.example .env  — then edit it
flask db upgrade                  # create / update the database tables
flask seed-demo                   # OPTIONAL: realistic demo data (empty database only)
flask run
```

Open http://127.0.0.1:5000. With demo data, sign in as `admin@demo.test`,
`hod.cse@demo.test`, `teacher@demo.test` or `student@demo.test` using the password you
gave `seed-demo`.

For a real setup, skip `seed-demo` and run `flask create-admin` instead.
Then follow [ADMIN_GUIDE.md](ADMIN_GUIDE.md) to set up departments, batches and courses.

To put it on the college server, see **[DEPLOYMENT.md](DEPLOYMENT.md)**.

## Command reference

| Command | What it does |
|---|---|
| `flask db upgrade` | Create or update database tables (safe to run any time) |
| `flask create-admin` | Create the first administrator |
| `flask seed-demo` | Fill an empty development database with demo data |
| `flask backup` | Back up the database to `instance/backups/` |
| `flask set-current-term "2026-27 Odd"` | Change the current term |
| `python serve.py` | Run in production (Waitress) |
| `python -m pytest` | Run the automated tests |

## Upgrading an existing database

If your database was created by the very first version (`DATABASE/DATABASE.SQL`):

```bash
flask backup                      # or take a mysqldump first
flask db stamp 0001_baseline
flask db upgrade
```

Your departments become proper department records, and old marks are kept as a
published "Legacy (imported)" term.

## Project layout

```
app/
  __init__.py          app factory, security headers, guards, template helpers
  models.py            all database tables
  decorators.py        role checks and per-object permissions
  auth/ account/       login, 2FA, password reset, registration, notifications
  student/ teacher/ hod/ admin/    role areas
  analytics/           dashboards + Excel exports
  api/                 read-only JSON API (/api/v1/...)
  services/            grading, results, attendance, analytics, PDF, Excel,
                       email, audit, notifications, backup, TOTP
  templates/ static/   pages, CSS (light + dark), charts.js
migrations/            database migrations (Alembic)
tests/                 pytest suite
serve.py               production server (Waitress)
config.py              settings (all read from .env)
```

## Security

Passwords hashed with PBKDF2-SHA256 · CSRF protection on every form · login rate
limiting and account lockout · optional TOTP two-factor login (can be required
for admins) · temporary passwords must be changed on first login · 30-minute
idle timeout · strict Content-Security-Policy and security headers · per-role
and per-course permission checks · students never see other students' marks ·
audit log of every change to marks, results, users and settings · secrets only
in `.env`.

## API

Read-only JSON, using the same login session: `/api/v1/health`, `/api/v1/me`,
`/api/v1/me/results`, `/api/v1/me/attendance`, `/api/v1/offerings/<id>/stats`,
`/api/v1/departments/<id>/stats`.
