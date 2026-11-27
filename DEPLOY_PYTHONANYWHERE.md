# Put it online with PythonAnywhere (free)

Result: a public website at **`https://YOUR_USERNAME.pythonanywhere.com`** that
anyone can open on a phone or laptop. Takes about 20 minutes. No Docker, no
server to manage.

Why PythonAnywhere: it runs Flask apps directly, includes a **MySQL database
that keeps your data permanently**, gives you HTTPS automatically, and has a
free plan.

> Throughout this guide, replace `YOUR_USERNAME` with your PythonAnywhere
> username.

---

## 0. Before you start

Your latest code must be on GitHub:

```bash
git push origin main
```

## 1. Create the account

Sign up at <https://www.pythonanywhere.com> → **Pricing & signup** →
*Create a Beginner account* (free). Your username becomes part of the web
address, so pick a good one (e.g. `goelperformance`).

## 2. Download the code

Open **Consoles → Bash** and run:

```bash
git clone https://github.com/ridhimatiwari646-a11y/student-performance-new.git
cd student-performance-new
mkvirtualenv --python=python3.11 spa
pip install -r requirements.txt
```

(If the repository is private, use a GitHub personal access token as the password
when `git clone` asks.)

## 3. Create the MySQL database

1. Open the **Databases** tab.
2. Set a MySQL password (write it down).
3. Under *Create a database*, type `student_performance` → **Create**.
   Its full name becomes `YOUR_USERNAME$student_performance`.

## 4. Create the settings file (`.env`)

Back in the Bash console (inside `student-performance-new`):

```bash
python -c "import secrets; print(secrets.token_hex(32))"     # copy the output
nano .env
```

Paste this, filling in your values:

```ini
FLASK_ENV=production
FLASK_APP=wsgi.py
SECRET_KEY=paste-the-long-random-value-here

DB_HOST=YOUR_USERNAME.mysql.pythonanywhere-services.com
DB_USER=YOUR_USERNAME
DB_PASSWORD=the-mysql-password-from-step-3
DB_NAME=YOUR_USERNAME$student_performance

INSTITUTION_NAME=Goel Institute
APP_BASE_URL=https://YOUR_USERNAME.pythonanywhere.com
BEHIND_PROXY=true
SESSION_COOKIE_SECURE=true
```

Save with **Ctrl+O, Enter**, exit with **Ctrl+X**.

## 5. Create the tables and the first data

```bash
flask db upgrade
```

Then **either** load the demo data (best for the project presentation):

```bash
flask seed-demo          # asks for one password for all demo accounts
```

**or** start empty for real use:

```bash
flask create-admin
```

## 6. Create the web app

1. Open the **Web** tab → **Add a new web app** → *Next* →
   **Manual configuration** (not "Flask") → **Python 3.11** → *Next*.
2. On the app's page, set:
   - **Source code:** `/home/YOUR_USERNAME/student-performance-new`
   - **Working directory:** `/home/YOUR_USERNAME/student-performance-new`
   - **Virtualenv:** `/home/YOUR_USERNAME/.virtualenvs/spa`
3. Click the **WSGI configuration file** link, delete everything in it, and paste
   the contents of [`pythonanywhere_wsgi.py`](pythonanywhere_wsgi.py) — change
   `YOUR_USERNAME` in `PROJECT_DIR`. Save.
4. **Static files** section → add:
   - URL: `/static/`
   - Directory: `/home/YOUR_USERNAME/student-performance-new/app/static`
5. **Security** section → turn **Force HTTPS** on.
6. Press the big green **Reload** button.

Open `https://YOUR_USERNAME.pythonanywhere.com` — the login page should appear. 🎉

If you see an error, open the **error log** link on the Web tab; the last lines
say what's wrong (usually a typo in `.env` or the WSGI file).

## 7. Daily backup (optional but recommended)

**Tasks** tab → add a daily scheduled task:

```bash
cd ~/student-performance-new && ~/.virtualenvs/spa/bin/flask backup
```

Backups appear in `instance/backups/` (download them from the **Files** tab).

---

## After deployment — how it works

**Where the data lives:** in the MySQL database on your PythonAnywhere account
(`YOUR_USERNAME$student_performance`). It is permanent — restarting or
reloading the app does not lose anything. Your laptop's `instance/dev.db` is
separate and is not uploaded.

**Who uses it and how:** nobody installs anything. Share the link:

| Person | What they do |
|---|---|
| You (admin) | Log in, add departments, batches, terms, courses, import teachers and students from Excel |
| Teachers | Open the link, log in with the temporary password you gave them, set their own, enter marks and attendance |
| HOD | Approve submitted marks |
| Students | Log in (or register themselves), see results, attendance and analytics |

Everyone sees the **same live data**, because there is one database on the server.

**Changing the code later:**

```bash
# on your laptop
git push origin main
# in a PythonAnywhere Bash console
cd ~/student-performance-new && git pull
workon spa && pip install -r requirements.txt && flask db upgrade
```

then press **Reload** on the Web tab.

**Looking at the data directly:** Databases tab → *Start a console on
YOUR_USERNAME$student_performance*, then e.g. `SELECT roll_no, semester FROM students;`

## Free-plan limits to know

- Log in to PythonAnywhere at least **once every 3 months** and click
  **"Run until 3 months from today"** on the Web tab, or the site is paused.
- Free accounts can only connect to approved outside websites, so
  **password-reset emails may not send**. Admins can still reset any password
  from *Students/Teachers → Manage → Reset password*.
- One web app, about 512 MB of storage — plenty for a college project.
- For a whole college with heavy use, a paid PythonAnywhere plan or a college
  server (see [DEPLOYMENT.md](DEPLOYMENT.md)) is better.
