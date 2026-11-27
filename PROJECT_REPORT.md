# Student Performance Analytics System

**Final-year (B.Tech, 4th year) project report**
Goel Institute

---

## 1. Abstract

Colleges still record marks in spreadsheets and attendance on paper, so students
see their results late, teachers cannot spot struggling students early, and
heads of department have no consolidated view of performance.

**Student Performance Analytics** is a web application that brings marks,
attendance, result approval and analytics into one secure portal. Teachers enter
marks per assessment and take attendance; the Head of Department approves the
marks; the examination cell publishes results; and students instantly see their
grades, SGPA, CGPA and personal analytics. An early-warning score combines
attendance and internal marks to flag students at risk before the final exam.

## 2. Problem statement

1. Results are calculated manually in spreadsheets — slow and error-prone.
2. No transparent workflow: marks can change after publication without a trace.
3. Students do not know where they stand until results are out.
4. Teachers and HODs have no data to identify weak subjects or at-risk students.
5. Attendance shortage is discovered too late.

## 3. Objectives

- One portal with separate, secure access for **students, teachers, HODs and the exam cell**.
- Assessment-wise marks entry with configurable weightages and an approval workflow.
- Automatic grade, SGPA, CGPA and backlog calculation from a configurable grading scheme.
- Daily attendance with automatic low-attendance alerts.
- Interactive analytics dashboards for every role.
- Complete audit trail of every change to marks and results.

## 4. Scope

| In scope | Out of scope (future work) |
|---|---|
| Marks, attendance, results, analytics, reports | Fee management, hostel, library |
| Excel import/export, PDF grade cards | SMS / WhatsApp alerts |
| Web (desktop + mobile browser) | Native mobile app (a JSON API is ready) |

## 5. Technology stack

| Layer | Technology | Why |
|---|---|---|
| Language | Python 3.9+ | Readable, widely taught |
| Web framework | Flask 3 | Small, explainable, no magic |
| Database | MySQL 8 (SQLite for development) | Standard relational database |
| ORM / migrations | SQLAlchemy 2, Alembic | Safe queries, versioned schema |
| Security | Werkzeug PBKDF2, Flask-Login, Flask-WTF (CSRF), Flask-Limiter | Industry practice |
| Documents | ReportLab (PDF), openpyxl (Excel) | Grade cards, bulk import/export |
| Frontend | Jinja2 templates, hand-written CSS and JavaScript | No heavy framework; charts drawn with SVG |
| Server | Waitress | One command, works on Windows and Linux |
| Testing | pytest | 45 automated tests |

## 6. System architecture

```mermaid
flowchart LR
    B[Browser<br/>HTML · CSS · JS charts] -->|HTTPS| W[Waitress server]
    W --> F[Flask app]
    subgraph F[Flask application]
        R[routes/<br/>auth · student · teacher · hod · admin · analytics · api]
        S[services/<br/>academics · analytics · documents · accounts · activity]
        M[models.py<br/>SQLAlchemy models]
        R --> S --> M
        R --> M
    end
    M --> D[(MySQL database)]
    S --> P[PDF / Excel files]
```

**Three layers, easy to explain:**

1. **Routes** (`app/routes/`) — one file per area of the site. They read the request,
   check permissions and render a page.
2. **Services** (`app/services/`) — the business logic:
   - `academics.py` — grading, SGPA/CGPA, backlogs, attendance %
   - `analytics.py` — statistics, distributions, risk score, dashboards' data
   - `documents.py` — PDF grade cards, Excel import/export
   - `accounts.py` — account creation, password-reset tokens, two-factor codes, email
   - `activity.py` — audit log, notifications, backups
3. **Models** (`app/models.py`) — the database tables.

## 7. Modules

| Module | Users | Key functions |
|---|---|---|
| Authentication | All | Login with lockout, optional 2-factor (TOTP), forgot/reset password, forced change of temporary passwords |
| Student | Student | Dashboard, results by term, marks breakdown, attendance, PDF grade card & transcript, re-evaluation request, course feedback |
| Teacher | Teacher | Assessment plan, marks grid + Excel upload, submit for approval, attendance register, class announcements, at-risk list |
| HOD | Head of department | Approve / return marks, assign teachers, department analytics |
| Exam cell | Admin | Departments, batches, terms, courses, offerings, bulk import, publish results, promote batches, grading scheme, audit log, backups |
| Analytics | All (by role) | Student, course, department and institution dashboards with export |

## 8. Database design (ER diagram)

```mermaid
erDiagram
    USERS ||--o| STUDENTS : "is a"
    USERS ||--o| TEACHERS : "is a"
    USERS ||--o| ADMINS : "is a"
    DEPARTMENTS ||--o{ BATCHES : has
    DEPARTMENTS ||--o{ COURSES : offers
    DEPARTMENTS |o--o| TEACHERS : "headed by (HOD)"
    BATCHES ||--o{ STUDENTS : contains
    COURSES ||--o{ COURSE_OFFERINGS : "taught as"
    ACADEMIC_TERMS ||--o{ COURSE_OFFERINGS : in
    BATCHES ||--o{ COURSE_OFFERINGS : for
    TEACHERS ||--o{ COURSE_OFFERINGS : teaches
    COURSE_OFFERINGS ||--o{ ASSESSMENT_COMPONENTS : "assessed by"
    COURSE_OFFERINGS ||--o{ ENROLLMENTS : has
    STUDENTS ||--o{ ENROLLMENTS : takes
    ENROLLMENTS ||--o{ COMPONENT_MARKS : scores
    ASSESSMENT_COMPONENTS ||--o{ COMPONENT_MARKS : for
    COURSE_OFFERINGS ||--o{ CLASS_SESSIONS : holds
    CLASS_SESSIONS ||--o{ ATTENDANCE_RECORDS : records
    ENROLLMENTS ||--o{ ATTENDANCE_RECORDS : "attendance of"
    ENROLLMENTS ||--o{ REEVALUATION_REQUESTS : raises
    USERS ||--o{ NOTIFICATIONS : receives
    USERS ||--o{ AUDIT_LOGS : performs
```

20 tables in total (also `grade_boundaries`, `announcements`, `course_feedback`).

## 9. Result workflow

```mermaid
stateDiagram-v2
    [*] --> Draft: offering created
    Draft --> Submitted: teacher submits (marks complete, weightage = 100%)
    Submitted --> Draft: HOD returns with a note
    Submitted --> Approved: HOD approves (grades calculated & stored)
    Approved --> Published: exam cell publishes (students notified)
    Approved --> Draft: unlocked for correction
    Published --> Draft: reopened after re-evaluation
```

Marks are **locked** outside Draft, and every transition is written to the audit log.

## 10. Algorithms

**Final percentage of a course** — each assessment component *c* has maximum
marks *Mc*, weightage *Wc* and obtained marks *mc* (absent = 0):

```
final % = Σ (mc / Mc × Wc) / Σ Wc × 100
```

**Grade** — highest grade whose minimum the final % meets (default:
O ≥ 90 → 10, A+ ≥ 80 → 9, A ≥ 70 → 8, B+ ≥ 60 → 7, B ≥ 50 → 6, C ≥ 40 → 5, F → 0).
The exam cell can change the scheme.

**SGPA / CGPA** — credit-weighted average of grade points:

```
SGPA = Σ (grade point × credits) / Σ credits          (one term)
CGPA = same, over the latest attempt of every course  (cleared backlogs replace failures)
```

**Attendance %** = (present + late) / (classes held − excused) × 100

**Early-warning (risk) score, 0–100** — explainable, rule-based:

```
attendance part = 45 × min(1, 2.5 × (75 − attendance) / 75)   if attendance < 75
marks part      = 55 × min(1, 1.6 × (50 − internal %) / 50)   if internal % < 50
risk = attendance part + marks part   →  High ≥ 50, Watch ≥ 25, else On track
```

**What-if calculator** — for each grade, the average % a student needs in the
remaining (not yet marked) components to reach it.

## 11. Security

| Threat | Protection |
|---|---|
| Password theft | PBKDF2-SHA256 hashing, strength policy, temporary passwords must be changed |
| Brute force | Rate limit (10/min per IP) + account lockout after 5 failures |
| Stolen password | Optional two-factor authentication (authenticator app) |
| Cross-site request forgery | CSRF token on every form, POST-only logout |
| XSS / clickjacking | Auto-escaping templates, strict Content-Security-Policy, X-Frame-Options |
| Unauthorised access | Role checks + per-course and per-department permission checks |
| Privacy | Students only ever see their own marks plus anonymous class averages |
| Tampering | Audit log of every change with user, time, IP, old and new values |

## 12. User interface

- Modern dashboard layout with sidebar navigation, light and dark themes, mobile menu.
- Animated "aurora" background, glass-effect cards, cursor spotlight and 3D tilt.
- **Command palette** (Ctrl/⌘ + K) to jump to any page from the keyboard.
- Numbers count up, progress rings and charts animate in; toast notifications.
- Charts drawn in SVG with tooltips, data-table view and a colour-blind-safe palette.
- Respects the operating system's "reduce motion" accessibility setting.

## 13. Testing

45 automated tests (`python -m pytest`):

| Area | Example test cases | Result |
|---|---|---|
| Grading | Grade boundaries, weighted %, absent = 0, credit-weighted GPA | Pass |
| Security | Lockout after 5 failures, CSRF enforced, rate limit returns 429, TOTP matches RFC 6238 vector | Pass |
| Workflow | Draft → submit → approve → publish; locked marks can't be edited; HOD return needs a note | Pass |
| Excel | Upload with "AB" for absent; a bad row rejects the whole file | Pass |
| Access control | Student cannot open admin/teacher pages or another student's course | Pass |
| Pages | Every page loads for every role with realistic demo data | Pass |
| Database | Migration builds exactly the schema the models describe | Pass |

## 14. How to run

```bash
python -m venv .venv
.venv\Scripts\activate          # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env          # Linux/macOS: cp .env.example .env
flask db upgrade
flask seed-demo                 # demo data: 54 students incl. Sagar, 7 teachers, 3 terms
flask run
```

Demo logins: `admin@demo.test`, `hod.cse@demo.test`, `teacher@demo.test`,
`student@demo.test`, `sagar@demo.test` (password chosen during `seed-demo`).

## 15. Future scope

- SMS / WhatsApp alerts to parents for low attendance.
- Machine-learning prediction of final grades from internal marks and attendance.
- Timetable and leave management.
- Native Android app using the existing JSON API.
- Single sign-on with the college's Google Workspace accounts.

## 16. Conclusion

The system replaces manual spreadsheets with a transparent, secure and
data-driven process. Students get immediate, understandable feedback; teachers
spot struggling students weeks earlier; and the institution gains a complete,
auditable record of academic performance — all in an application small enough
to understand end-to-end.
