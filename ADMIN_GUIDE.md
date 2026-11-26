# Admin guide (examination cell)

## First-time setup — in this order

1. **Departments** → add each department (code + name). Set the **HOD** later,
   once teachers exist.
2. **Programs** → e.g. `BTCSE — B.Tech Computer Science`, 4 years, 8 semesters.
3. **Batches** → one per program + admission year + section, e.g.
   `BTCSE 2025-29 A`, with its current semester.
4. **Terms** → e.g. `2026-27 Odd` with start/end dates, then **Make current**.
5. **Courses** → code, name, credits, type, **department and semester**.
   (Department + semester let you create a whole batch's offerings in one click.)
6. **Teachers** → import from Excel (download the template on the Teachers page)
   or add one by one. Then go back to **Departments** and choose each HOD.
7. **Students** → import from Excel (template on the Students page). Each account
   gets a temporary password shown once — print it or share it privately.
   Students must set their own password on first login.
8. **Offerings & results** → *Create offerings for a whole batch* (choose batch +
   term). Every course for that batch's semester is created and all students are
   enrolled. Then assign a teacher to each (here, or the HOD can do it).

## Every term

| When | Who | What |
|---|---|---|
| Start | Admin | Create the term, make it current, create offerings, assign teachers |
| Start | Teacher | Set the assessment plan (or *Use standard plan*) |
| Daily | Teacher | Take attendance |
| During term | Teacher | Enter internal marks — students see them immediately |
| End | Teacher | Enter end-term marks, then **Submit** (marks lock) |
| End | HOD | **Approve** or **Return** with a note |
| End | Admin | **Publish** approved results (students are notified) |
| After results | Students | Request re-evaluation within the window (default 15 days) |
| After results | Admin | **Promote** each batch to the next semester |

## Corrections after publishing

1. The teacher/HOD responds to the re-evaluation request (*Approved — marks will be corrected*).
2. Admin opens the offering → **Reopen** with a reason. Results are hidden from students.
3. Teacher corrects marks → Submit → HOD approves → Admin publishes again.

Every step is recorded in the **Audit log** (who, what, old/new values, when, IP).

## Accounts

- **Locked out?** Users → Manage → *Unlock* (accounts lock for 15 minutes after 5 wrong passwords).
- **Forgot password?** Users can use *Forgot password* on the login page if email is
  configured; otherwise *Reset password* on their Manage page gives a temporary one.
- **Leaving students/staff:** *Deactivate* (keeps all records). *Delete* is permanent.
- **Two-factor login:** any user can turn it on under *Account & security*. Set
  `REQUIRE_2FA_FOR_ADMINS=true` in `.env` to make it mandatory for admins.

## Grading scheme

**Grading scheme** page: edit grade letters, minimum %, grade points and which
grades count as a pass. Changes apply to results approved afterwards;
already-approved results keep their grades.

## Backups

**Backup & export** → *Create backup now*, or schedule `flask backup` daily
(see DEPLOYMENT.md). *Download Excel export* gives a full workbook of students,
teachers, courses and results.
